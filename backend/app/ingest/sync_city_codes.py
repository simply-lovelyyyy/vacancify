"""Коды городов у источников.

    uv run python -m app.ingest.sync_city_codes                    # hh.ru: area id из /areas/113
    uv run python -m app.ingest.sync_city_codes --verify-trudvsem  # сверить коды регионов с API

hh: дерево /areas публичное, токен не нужен. Сопоставляем по названию города внутри
нужного региона (в России есть одноимённые города).
"""

import argparse
import asyncio
from collections.abc import Iterator
from typing import Any

from sqlalchemy import select

from app.core.config import get_settings
from app.core.http import HttpPolicy, PoliteClient
from app.db.models import City
from app.db.session import dispose_engine, get_sessionmaker
from app.sources.cities import normalize_city_name
from app.sources.hh import API as HH_API
from app.sources.hh import RUSSIA_AREA_ID
from app.sources.trudvsem import API as TRUDVSEM_API


def _walk(
    node: dict[str, Any], parents: tuple[str, ...] = ()
) -> Iterator[tuple[dict[str, Any], tuple[str, ...]]]:
    yield node, parents
    for child in node.get("areas") or []:
        yield from _walk(child, (*parents, node["name"]))


def _region_key(region: str | None) -> str:
    """«Республика Татарстан» / «Татарстан республика» → «татарстан»."""
    words = normalize_city_name(region or "").replace("(", " ").replace(")", " ").split()
    noise = {"республика", "область", "край", "автономный", "округ", "ао", "—", "-", "югра"}
    return " ".join(sorted({w for w in words if w not in noise}))


def match_hh_areas(tree: dict[str, Any], cities: list[City]) -> dict[str, str]:
    by_name: dict[str, list[tuple[dict[str, Any], tuple[str, ...]]]] = {}
    for node, parents in _walk(tree):
        by_name.setdefault(normalize_city_name(node["name"]), []).append((node, parents))
    result = {}
    for city in cities:
        candidates = by_name.get(normalize_city_name(city.name), [])
        if len(candidates) > 1:
            key = _region_key(city.region)
            candidates = [
                c for c in candidates if any(_region_key(p) == key for p in c[1])
            ] or candidates[:1]
        if candidates:
            result[city.slug] = str(candidates[0][0]["id"])
    return result


async def sync_hh(client: PoliteClient) -> None:
    tree = await client.get_json(f"{HH_API}/areas/{RUSSIA_AREA_ID}")
    async with get_sessionmaker()() as session:
        cities = list(await session.scalars(select(City).where(City.country == "RU")))
        codes = match_hh_areas(tree, cities)
        for city in cities:
            if code := codes.get(city.slug):
                city.external_ids = {**city.external_ids, "hh": code}
            print(f"hh  {city.slug:18} {codes.get(city.slug, '— не найден')}")
        await session.commit()


async def verify_trudvsem(client: PoliteClient) -> None:
    async with get_sessionmaker()() as session:
        cities = list(await session.scalars(select(City).order_by(City.slug)))
    checked: dict[str, str] = {}
    for city in cities:
        code = city.external_ids.get("trudvsem")
        if not code:
            print(f"trudvsem {city.slug:18} нет кода")
            continue
        if code not in checked:
            data = await client.get_json(f"{TRUDVSEM_API}/region/{code}", {"offset": 0, "limit": 1})
            items = (data.get("results") or {}).get("vacancies") or []
            checked[code] = items[0]["vacancy"]["region"]["name"] if items else "— пусто"
        ok = _region_key(checked[code]) == _region_key(city.region)
        print(f"trudvsem {city.slug:18} {code} → {checked[code]} {'OK' if ok else 'ПРОВЕРЬ'}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-trudvsem", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    if args.verify_trudvsem:
        # Только документированный метод открытого API (см. sources.yaml → robots_note)
        policy = HttpPolicy(timeout_s=60, min_interval_s=2.0, respect_robots=False)
        client = PoliteClient(settings.user_agent, policy)
        await verify_trudvsem(client)
    else:
        client = PoliteClient(settings.user_agent, HttpPolicy(timeout_s=60))
        await sync_hh(client)
    await client.aclose()
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
