"""Справочник городов для адаптеров: наш slug ↔ коды источников ↔ названия."""

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import City


@dataclass(frozen=True)
class CityRef:
    id: int | None
    slug: str
    name: str
    region: str | None = None
    country: str = "RU"
    name_en: str | None = None
    external_ids: dict[str, str] = field(default_factory=dict)


def normalize_city_name(name: str) -> str:
    name = name.lower().replace("ё", "е").strip()
    name = re.sub(r"^(г\.?|город)\s+", "", name)
    return re.sub(r"\s+", " ", name)


class CityDirectory:
    def __init__(self, cities: list[CityRef]) -> None:
        self._by_slug = {c.slug: c for c in cities}
        # Иностранные источники пишут города по-английски («New York, NY») — ищем и так
        self._by_name = {
            normalize_city_name(n): c for c in cities for n in (c.name_en, c.name) if n
        }
        self._by_ext: dict[tuple[str, str], CityRef] = {
            (source, code): c for c in cities for source, code in c.external_ids.items()
        }

    def get(self, slug: str) -> CityRef | None:
        return self._by_slug.get(slug)

    def by_external(self, source: str, code: str | int | None) -> CityRef | None:
        return self._by_ext.get((source, str(code))) if code is not None else None

    def by_name(self, name: str | None) -> CityRef | None:
        return self._by_name.get(normalize_city_name(name)) if name else None

    def find_in_text(self, text: str | None) -> CityRef | None:
        """Город из адреса вида «Татарстан республика, г Казань, ул Щапова, 26».

        Ищем только явные маркеры «г », «г.», «город», чтобы «Казанская улица» в Москве
        не превратилась в Казань.
        """
        if not text:
            return None
        normalized = text.lower().replace("ё", "е")
        pattern = (
            r"(?:^|[\s,.])(?:город\s+|г\.\s*|г\s+)([а-я][а-я\- ]+?)(?=[,;]|$|\s+(?:ул|пр|д)\b)"
        )
        for match in re.finditer(pattern, normalized):
            if city := self._by_name.get(match.group(1).strip()):
                return city
        return None


async def load_city_directory(session: AsyncSession) -> CityDirectory:
    rows = await session.scalars(select(City))
    return CityDirectory(
        [
            CityRef(
                id=c.id,
                slug=c.slug,
                name=c.name,
                region=c.region,
                country=c.country,
                name_en=c.name_en,
                external_ids=dict(c.external_ids or {}),
            )
            for c in rows
        ]
    )
