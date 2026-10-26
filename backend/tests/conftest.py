"""Тесты идут на настоящем PostgreSQL.

Берётся TEST_DATABASE_URL, а если его нет — embedded pgserver (scripts/devdb.py).
"""

import os
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

BACKEND = Path(__file__).resolve().parent.parent
TEST_DB = "vacancy_hub_test"


def _database_url() -> str:
    if url := os.environ.get("TEST_DATABASE_URL"):
        return url
    sys.path.insert(0, str(BACKEND / "scripts"))
    import devdb

    server = devdb.pgserver.get_server(devdb.DATA_DIR, cleanup_mode=None)
    server.psql(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE);")
    server.psql(f"CREATE DATABASE {TEST_DB};")
    return devdb.asyncpg_url(server, TEST_DB)


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    os.environ["DATABASE_URL"] = _database_url()
    from alembic import command
    from alembic.config import Config

    from app.core.config import get_settings

    get_settings.cache_clear()
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limits() -> None:
    from app.api.ratelimit import reset

    reset()


@pytest.fixture(autouse=True)
def _reset_http_state() -> None:
    from app.core.http import reset_shared_state

    reset_shared_state()


class RecordingQueue:
    """Очередь-заглушка: запоминает задачи и ничего не запускает (никакой сети в тестах)."""

    def __init__(self) -> None:
        self.enqueued: list[tuple[str, dict[str, object]]] = []

    async def enqueue_refresh(self, criteria: Any, key: str) -> bool:
        if any(k == key for k, _ in self.enqueued):
            return False
        self.enqueued.append((key, criteria.model_dump(mode="json")))
        return True

    async def close(self) -> None:
        return None


@pytest.fixture(autouse=True)
def queue() -> Iterator[RecordingQueue]:
    from app.jobs.queue import set_queue

    q = RecordingQueue()
    set_queue(q)
    yield q
    set_queue(None)


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    from app.db.session import get_sessionmaker

    async with get_sessionmaker()() as s:
        yield s
        await s.rollback()
        await s.execute(
            text(
                "TRUNCATE vacancy, merged_vacancy, employer, city, source_run, search_refresh, "
                "saved_search, tg_subscription, vacancy_translation "
                "RESTART IDENTITY CASCADE"
            )
        )
        await s.commit()


@pytest.fixture
async def client(session: AsyncSession) -> AsyncIterator[AsyncClient]:
    from app.main import create_app

    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
