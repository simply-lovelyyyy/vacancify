from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SourceRun

# Источник считается «не отвечает», если его последний запуск за это окно неуспешен
DEGRADED_WINDOW = timedelta(minutes=30)
NOT_FAILURES = ("skipped", "robots")


async def degraded_sources(session: AsyncSession) -> list[str]:
    since = datetime.now(UTC) - DEGRADED_WINDOW
    latest = (
        select(SourceRun.source, SourceRun.status)
        # «нечего искать» и запрет robots.txt — не сбой источника, плашку не показываем
        .where(SourceRun.started_at >= since, SourceRun.status.not_in(NOT_FAILURES))
        .ext(distinct_on(SourceRun.source))
        .order_by(SourceRun.source, SourceRun.started_at.desc())
    )
    rows = await session.execute(latest)
    return [source for source, status in rows if status != "ok"]


@dataclass(frozen=True)
class SourceStats:
    runs: int
    failed: int
    fetched: int
    avg_latency_ms: int | None
    p95_latency_ms: int | None
    last_status: str | None
    last_run_at: datetime | None
    last_error: str | None

    @property
    def error_rate(self) -> float:
        return round(self.failed / self.runs, 3) if self.runs else 0.0


async def source_stats(session: AsyncSession, since: datetime) -> dict[str, SourceStats]:
    """Метрики по источникам из журнала source_run (пропуски «нечего искать» не считаем)."""
    counted = and_(SourceRun.started_at >= since, SourceRun.status.not_in(NOT_FAILURES))
    agg = await session.execute(
        select(
            SourceRun.source,
            func.count(),
            func.count().filter(SourceRun.status != "ok"),
            func.coalesce(func.sum(SourceRun.fetched_count), 0),
            func.avg(SourceRun.latency_ms),
            func.percentile_cont(0.95).within_group(SourceRun.latency_ms),
        )
        .where(counted)
        .group_by(SourceRun.source)
    )
    last = {
        row.source: row
        for row in await session.execute(
            select(SourceRun.source, SourceRun.status, SourceRun.started_at, SourceRun.error)
            .where(SourceRun.status != "skipped")
            .ext(distinct_on(SourceRun.source))
            .order_by(SourceRun.source, SourceRun.started_at.desc())
        )
    }
    result: dict[str, SourceStats] = {}
    for source, runs, failed, fetched, avg, p95 in agg:
        latest = last.get(source)
        result[source] = SourceStats(
            runs=runs,
            failed=failed,
            fetched=int(fetched),
            avg_latency_ms=round(avg) if avg is not None else None,
            p95_latency_ms=round(p95) if p95 is not None else None,
            last_status=latest.status if latest else None,
            last_run_at=latest.started_at if latest else None,
            last_error=latest.error if latest else None,
        )
    for (
        source,
        latest,
    ) in last.items():  # источник запускался, но давно — показываем последний запуск
        result.setdefault(
            source,
            SourceStats(0, 0, 0, None, None, latest.status, latest.started_at, latest.error),
        )
    return result
