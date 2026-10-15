from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SourceRun

# Источник считается «не отвечает», если его последний запуск за это окно неуспешен
DEGRADED_WINDOW = timedelta(minutes=30)


async def degraded_sources(session: AsyncSession) -> list[str]:
    since = datetime.now(UTC) - DEGRADED_WINDOW
    latest = (
        select(SourceRun.source, SourceRun.status)
        .where(SourceRun.started_at >= since, SourceRun.status != "skipped")
        .ext(distinct_on(SourceRun.source))
        .order_by(SourceRun.source, SourceRun.started_at.desc())
    )
    rows = await session.execute(latest)
    return [source for source, status in rows if status != "ok"]
