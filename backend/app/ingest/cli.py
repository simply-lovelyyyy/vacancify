"""Ручной сбор: `uv run python -m app.ingest.cli --city kazan --q python --sources trudvsem`."""

import argparse
import asyncio
import logging
from dataclasses import replace

from app.core.config import get_settings
from app.db.session import dispose_engine, get_sessionmaker
from app.domain.models import SearchCriteria
from app.ingest.service import ingest
from app.sources.cities import load_city_directory
from app.sources.registry import build_sources


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--city", required=True, help="slug, all или remote")
    parser.add_argument("--q", default=None)
    parser.add_argument("--sources", default=None, help="через запятую; по умолчанию все активные")
    parser.add_argument("--max", type=int, default=None, help="предел вакансий на источник")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    settings = get_settings()
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        cities = await load_city_directory(session)
    only = set(args.sources.split(",")) if args.sources else None
    sources = build_sources(settings, cities, only=only)
    for a in sources.availability:
        if a.status != "active":
            print(f"· {a.name}: {a.status}{f' ({a.detail})' if a.detail else ''}")
    if args.max:
        for adapter in sources.adapters:
            adapter.config = replace(adapter.config, max_results=args.max)

    criteria = SearchCriteria(city=args.city, q=args.q)
    try:
        results = await ingest(sessionmaker, sources, cities, criteria)
    finally:
        await sources.aclose()
        await dispose_engine()
    for r in results:
        print(
            f"{r.source:10} {r.status:8} fetched={r.fetched} saved={r.saved} "
            f"skipped={r.skipped_raw} {r.latency_ms}ms {r.error or ''}"
        )
        for field, values in r.unknown_values.items():
            print(f"  unknown {field}: {sorted(values)}")


if __name__ == "__main__":
    asyncio.run(main())
