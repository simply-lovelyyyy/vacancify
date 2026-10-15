"""Пересклеить все объявления заново (после смены порогов или правил нормализации).

Заодно пересчитывает признаки, которые выводятся из текста (релокация).

uv run python -m app.dedup.rebuild
"""

import asyncio

from sqlalchemy import delete, select, update

from app.db.models import MergedVacancy, Vacancy
from app.db.session import dispose_engine, get_sessionmaker
from app.dedup.service import Deduplicator
from app.sources.text import detect_relocation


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
