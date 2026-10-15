"""Очередь фоновых задач: arq + Redis в продакшене, задачи в процессе API — без Redis.

Ядро знает только JobQueue: заменить arq (он сейчас в режиме «только поддержка»,
https://github.com/python-arq/arq/issues/510) на Celery или taskiq — правка этого файла
и app/jobs/worker.py.
"""

import asyncio
import logging
from typing import Protocol

from arq import ArqRedis, create_pool
from arq.connections import RedisSettings

from app.core.config import get_settings
from app.domain.models import SearchCriteria
from app.jobs.refresh import run_refresh

log = logging.getLogger(__name__)

REFRESH_JOB = "refresh_search"


class JobQueue(Protocol):
    async def enqueue_refresh(self, criteria: SearchCriteria, key: str) -> bool: ...
    async def close(self) -> None: ...


class InlineQueue:
    """Без Redis: задача выполняется в фоне того же процесса, повторная по тому же ключу — нет."""

    def __init__(self) -> None:
        self._running: dict[str, asyncio.Task[object]] = {}

    async def enqueue_refresh(self, criteria: SearchCriteria, key: str) -> bool:
        if key in self._running:
            return False
        task: asyncio.Task[object] = asyncio.create_task(run_refresh(criteria))
        self._running[key] = task
        task.add_done_callback(lambda t: self._done(key, t))
        return True

    def _done(self, key: str, task: asyncio.Task[object]) -> None:
        self._running.pop(key, None)
        if not task.cancelled() and (exc := task.exception()):
            log.error("inline refresh failed: %s", exc, exc_info=exc)

    async def wait_idle(self) -> None:
        """Для тестов и CLI: дождаться завершения всех запущенных задач."""
        while self._running:
            await asyncio.gather(*self._running.values(), return_exceptions=True)

    async def close(self) -> None:
        for task in self._running.values():
            task.cancel()
        await asyncio.gather(*self._running.values(), return_exceptions=True)
        self._running.clear()


class ArqQueue:
    def __init__(self, redis_url: str, pool: ArqRedis | None = None) -> None:
        self._redis_url = redis_url
        self._pool = pool

    async def _get_pool(self) -> ArqRedis:
        if self._pool is None:
            self._pool = await create_pool(RedisSettings.from_dsn(self._redis_url))
        return self._pool

    async def enqueue_refresh(self, criteria: SearchCriteria, key: str) -> bool:
        pool = await self._get_pool()
        # _job_id — уникальность: пока такая задача в очереди или выполняется, вторую не ставим
        job = await pool.enqueue_job(
            REFRESH_JOB, criteria.model_dump(mode="json"), _job_id=f"refresh:{key}"
        )
        return job is not None

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.aclose()
            self._pool = None


_queue: JobQueue | None = None


def get_queue() -> JobQueue:
    global _queue
    if _queue is None:
        redis_url = get_settings().redis_url
        _queue = ArqQueue(redis_url) if redis_url else InlineQueue()
    return _queue


def set_queue(queue: JobQueue | None) -> None:
    global _queue
    _queue = queue


async def close_queue() -> None:
    global _queue
    if _queue is not None:
        await _queue.close()
    _queue = None
