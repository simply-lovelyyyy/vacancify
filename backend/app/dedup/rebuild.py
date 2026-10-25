"""Пересклеить все объявления заново (после смены порогов или правил нормализации).

Заодно пересчитывает признаки, которые выводятся из текста (релокация, признаки мошенничества),
и заполняет адрес из сохранённых сырых данных у объявлений, собранных до появления этого поля.

uv run python -m app.dedup.rebuild
"""

import asyncio
from typing import Any

from sqlalchemy import delete, select, update

from app.db.models import MergedVacancy, Vacancy
from app.db.session import dispose_engine, get_sessionmaker
from app.dedup.service import Deduplicator
from app.quality.scam import detect_risk_flags
from app.sources.hh import _hh_address
from app.sources.text import detect_relocation


def address_from_raw(source: str, raw: dict[str, Any]) -> str | None:
    if source == "trudvsem":
        addresses = (raw.get("addresses") or {}).get("address") or []
        return addresses[0].get("location") if addresses else None
    if source == "superjob" and isinstance(raw.get("address"), str):
        return str(raw["address"])
    if source == "hh":
        return _hh_address(raw.get("address"))
    return None


async def rebuild() -> tuple[int, int]:
    async with get_sessionmaker()() as session:
        await session.execute(update(Vacancy).values(merged_id=None))
        await session.execute(delete(MergedVacancy))
        dedup = Deduplicator(session)
        postings = list(
            await session.scalars(select(Vacancy).order_by(Vacancy.published_at, Vacancy.id))
        )
        for posting in postings:
            # пересчитываем заново, а не «или»: иначе ложная метка старых правил останется
            posting.relocation = detect_relocation(posting.title, posting.description)
            posting.risk_flags = detect_risk_flags(
                posting.title,
                posting.description,
                salary_rub_floor=posting.salary_rub_from or posting.salary_rub_to,
                experience=posting.experience,
            )
            if posting.address is None:
                posting.address = address_from_raw(posting.source, posting.raw or {})
            await dedup.assign(posting)
        await session.commit()
        cards = len(list(await session.scalars(select(MergedVacancy.id))))
    return len(postings), cards


async def _main() -> None:
    postings, cards = await rebuild()
    print(f"объявлений: {postings}, карточек: {cards}")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(_main())
