"""Воркер arq: `arq app.jobs.worker.WorkerSettings` (в docker-compose — сервис worker).

- refresh_search — досбор под критерии поиска пользователя (ставит API);
- refresh_popular — каждые 30 минут: популярные города и частые поиски;
- deactivate_stale — каждую ночь: скрыть объявления, которых давно нет в источниках;
- notify_subscribers — каждый час: новые вакансии подписчикам в Telegram.
"""

from typing import Any, ClassVar

from arq import cron
from arq.connections import RedisSettings
from arq.worker import func

from app.bot.notify import notify_subscribers as notify
from app.core.config import get_settings
from app.core.http import configure_shared_cache
from app.core.logging import configure_logging
from app.db.session import dispose_engine
from app.domain.models import SearchCriteria
from app.jobs import refresh
from app.jobs.queue import REFRESH_JOB


async def refresh_search(ctx: dict[str, Any], criteria: dict[str, Any]) -> dict[str, str]:
    results = await refresh.run_refresh(SearchCriteria(**criteria))
    return {r.source: r.status for r in results}


async def refresh_popular(ctx: dict[str, Any]) -> int:
    return await refresh.refresh_popular()


async def deactivate_stale(ctx: dict[str, Any]) -> int:
    return await refresh.deactivate_stale()


async def notify_subscribers(ctx: dict[str, Any]) -> int:
    return await notify()


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    configure_shared_cache(settings.redis_url)


async def shutdown(ctx: dict[str, Any]) -> None:
    await dispose_engine()


class WorkerSettings:
    functions: ClassVar[list[Any]] = [
        # keep_result=0: после завершения задачу с тем же _job_id можно поставить снова
        func(refresh_search, name=REFRESH_JOB, keep_result=0, timeout=15 * 60),
    ]
    cron_jobs: ClassVar[list[Any]] = [
        cron(refresh_popular, minute={0, 30}, timeout=25 * 60, unique=True),
        cron(deactivate_stale, hour={3}, minute={30}, unique=True),
        # в :15 — после сбора популярного в :00, но до следующего в :30
        cron(notify_subscribers, minute={15}, timeout=15 * 60, unique=True),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url or "redis://localhost:6379")
    health_check_interval = 60  # для healthcheck в docker compose: `arq --check`
    max_jobs = 4  # источники медленные и с лимитами — много параллельных сборов не нужно
