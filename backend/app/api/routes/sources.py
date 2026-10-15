from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_session
from app.sources.catalog import source_label
from app.sources.cities import CityDirectory
from app.sources.health import source_stats
from app.sources.registry import build_sources

router = APIRouter(prefix="/api", tags=["sources"])

Session = Annotated[AsyncSession, Depends(get_session)]


class SourceStatsOut(BaseModel):
    runs: int
    error_rate: float
    fetched: int
    avg_latency_ms: int | None
    p95_latency_ms: int | None


class SourceOut(BaseModel):
    source: str
    label: str
    status: str  # active | disabled | not_configured | not_implemented
    detail: str | None
    last_status: str | None  # ok | error | timeout | blocked | auth | skipped
    last_run_at: datetime | None
    last_error: str | None
    last_24h: SourceStatsOut


@router.get("/sources", response_model=list[SourceOut])
async def sources(session: Session) -> list[SourceOut]:
    """Состояние и метрики источников за сутки: сколько собрано, доля ошибок, время ответа."""
    configured = build_sources(get_settings(), CityDirectory([]))
    await configured.aclose()  # нужны только статусы, HTTP-клиенты не используем
    stats = await source_stats(session, datetime.now(UTC) - timedelta(days=1))
    out = []
    for item in configured.availability:
        s = stats.get(item.name)
        out.append(
            SourceOut(
                source=item.name,
                label=source_label(item.name),
                status=item.status,
                detail=item.detail,
                last_status=s.last_status if s else None,
                last_run_at=s.last_run_at if s else None,
                last_error=s.last_error if s else None,
                last_24h=SourceStatsOut(
                    runs=s.runs if s else 0,
                    error_rate=s.error_rate if s else 0.0,
                    fetched=s.fetched if s else 0,
                    avg_latency_ms=s.avg_latency_ms if s else None,
                    p95_latency_ms=s.p95_latency_ms if s else None,
                ),
            )
        )
    return out
