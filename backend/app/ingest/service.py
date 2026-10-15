"""Сбор вакансий из источников в БД.

Каждый источник работает независимо: ошибка или таймаут одного не мешает остальным,
а результат каждого запуска пишется в source_run (метрики, «hh.ru сейчас не отвечает»).
"""

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.http import SourceError
from app.db.models import SourceRun
from app.domain.models import SearchCriteria, Vacancy
from app.ingest.store import VacancyStore
from app.sources.base import SkipRaw, SkipSearch, SourceAdapter
from app.sources.cities import CityDirectory
from app.sources.registry import SourceSet

log = logging.getLogger(__name__)

# Предел на весь сбор по одному источнику (поверх таймаутов отдельных запросов)
RUN_TIMEOUT_FACTOR = 10


@dataclass
class RunResult:
    source: str
    status: str  # ok | error | timeout | blocked | auth | skipped
    fetched: int = 0
    saved: int = 0
    skipped_raw: int = 0
    latency_ms: int | None = None
    error: str | None = None
    unknown_values: dict[str, set[str]] = field(default_factory=dict)


async def collect(
    adapter: SourceAdapter, criteria: SearchCriteria
) -> tuple[list[Vacancy], RunResult]:
    result = RunResult(source=adapter.name, status="ok")
    vacancies: list[Vacancy] = []
    started = time.monotonic()
    try:
        async with asyncio.timeout(adapter.config.timeout_s * RUN_TIMEOUT_FACTOR):
            async for raw in adapter.search(criteria):
                result.fetched += 1
                try:
                    vacancies.append(adapter.normalize(raw))
                except SkipRaw:
                    result.skipped_raw += 1
                except Exception:  # кривая запись не должна ронять весь сбор
                    result.skipped_raw += 1
                    log.exception("%s: normalize failed for %s", adapter.name, raw.get("id"))
    except SkipSearch as exc:
        result.status, result.error = "skipped", str(exc)
    except TimeoutError:
        result.status, result.error = "timeout", "сбор не уложился в отведённое время"
    except SourceError as exc:
        result.status, result.error = exc.kind, str(exc)
    except Exception as exc:
        log.exception("%s: search failed", adapter.name)
        result.status, result.error = "error", f"{exc.__class__.__name__}: {exc}"
    result.latency_ms = int((time.monotonic() - started) * 1000)
    result.unknown_values = adapter.stats.unknown_values
    return vacancies, result


async def run_source(
    sessionmaker: async_sessionmaker[AsyncSession],
    adapter: SourceAdapter,
    cities: CityDirectory,
    criteria: SearchCriteria,
    trigger: str,
) -> RunResult:
    started_at = datetime.now(UTC)
    vacancies, result = await collect(adapter, criteria)

    async with sessionmaker() as session:
        if vacancies:  # частичный результат при ошибке тоже сохраняем
            try:
                saved = await VacancyStore(session, cities).save(vacancies)
                result.saved = saved.inserted + saved.updated
            except Exception as exc:
                await session.rollback()
                log.exception("%s: save failed", adapter.name)
                result.status, result.error = "error", f"save: {exc.__class__.__name__}: {exc}"
        session.add(
            SourceRun(
                source=adapter.name,
                trigger=trigger,
                started_at=started_at,
                finished_at=datetime.now(UTC),
                status=result.status,
                fetched_count=result.fetched,
                error=result.error,
                latency_ms=result.latency_ms,
                criteria=criteria.model_dump(mode="json"),
            )
        )
        await session.commit()
    log.info(
        "%s: %s fetched=%d saved=%d skipped=%d %sms",
        adapter.name,
        result.status,
        result.fetched,
        result.saved,
        result.skipped_raw,
        result.latency_ms,
    )
    return result


async def ingest(
    sessionmaker: async_sessionmaker[AsyncSession],
    sources: SourceSet,
    cities: CityDirectory,
    criteria: SearchCriteria,
    trigger: str = "manual",
) -> list[RunResult]:
    return list(
        await asyncio.gather(
            *(run_source(sessionmaker, a, cities, criteria, trigger) for a in sources.adapters)
        )
    )
