"""Фоновые задачи: досбор по требованию, периодический сбор, деактивация, метрики, кэш."""

import asyncio
from datetime import UTC, datetime, timedelta

import fakeredis
import httpx
import pytest
from arq import ArqRedis
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.http import MemoryCache, RedisCache
from app.db.models import MergedVacancy, SearchRefresh, SourceRun, Vacancy
from app.domain.enums import Schedule, Sort
from app.domain.models import SearchCriteria
from app.jobs import refresh
from app.jobs.queue import ArqQueue, InlineQueue, set_queue
from app.jobs.worker import WorkerSettings
from tests.conftest import RecordingQueue
from tests.factories import add_city, add_merged
from tests.sources_helpers import fixture, make_settings


def test_refresh_key_ignores_sort_and_page() -> None:
    a = SearchCriteria(
        city="kazan", q="  Курьер ", schedule=frozenset({Schedule.SHIFT, Schedule.ROTATION})
    )
    b = SearchCriteria(
        city="kazan",
        q="курьер",
        schedule=frozenset({Schedule.ROTATION, Schedule.SHIFT}),
        sort=Sort.SALARY,
        page=3,
        per_page=50,
    )
    assert refresh.refresh_key(a) == refresh.refresh_key(b)
    assert refresh.refresh_key(a) != refresh.refresh_key(SearchCriteria(city="moscow", q="курьер"))


async def _age(
    session: AsyncSession, minutes_refreshed: int | None, minutes_requested: int | None
) -> None:
    now = datetime.now(UTC)
    await session.execute(
        update(SearchRefresh).values(
            refreshed_at=now - timedelta(minutes=minutes_refreshed)
            if minutes_refreshed is not None
            else None,
            requested_at=now - timedelta(minutes=minutes_requested)
            if minutes_requested is not None
            else None,
        )
    )
    await session.commit()


async def test_search_answers_from_db_and_requests_refresh_once(
    client: AsyncClient, session: AsyncSession, queue: RecordingQueue
) -> None:
    kazan = await add_city(session, "kazan", "Казань")
    await add_merged(session, "Бариста", city=kazan)
    await session.commit()

    r = await client.get("/api/vacancies", params={"city": "kazan", "q": "бариста"})
    assert r.json()["total"] == 1 and r.json()["refreshing"] is True
    assert len(queue.enqueued) == 1
    assert queue.enqueued[0][1]["q"] == "бариста" and queue.enqueued[0][1]["city"] == "kazan"

    # Тот же поиск, пока досбор идёт: ждём его, вторую задачу не ставим
    r = await client.get(
        "/api/vacancies", params={"city": "kazan", "q": "бариста", "sort": "salary"}
    )
    assert r.json()["refreshing"] is True and len(queue.enqueued) == 1
    # Догрузка страниц досбор не запускает
    r = await client.get("/api/vacancies", params={"city": "kazan", "page": "2"})
    assert r.json()["refreshing"] is False and len(queue.enqueued) == 1

    # Досбор завершился недавно — данные свежие
    await _age(session, minutes_refreshed=1, minutes_requested=2)
    r = await client.get("/api/vacancies", params={"city": "kazan", "q": "бариста"})
    assert r.json()["refreshing"] is False

    # Прошло больше refresh_ttl — пора обновить снова
    await _age(session, minutes_refreshed=31, minutes_requested=32)
    queue.enqueued.clear()
    r = await client.get("/api/vacancies", params={"city": "kazan", "q": "бариста"})
    assert r.json()["refreshing"] is True and len(queue.enqueued) == 1

    row = await session.scalar(
        select(SearchRefresh).where(SearchRefresh.key == queue.enqueued[0][0])
    )
    assert row is not None and row.hits == 4


async def test_stuck_refresh_is_requested_again(
    client: AsyncClient, session: AsyncSession, queue: RecordingQueue
) -> None:
    await add_city(session, "kazan", "Казань")
    await session.commit()
    await client.get("/api/vacancies", params={"city": "kazan"})
    await _age(session, minutes_refreshed=None, minutes_requested=10)  # досбор так и не отчитался
    queue.enqueued.clear()
    r = await client.get("/api/vacancies", params={"city": "kazan"})
    assert r.json()["refreshing"] is True and len(queue.enqueued) == 1


async def test_queue_failure_never_breaks_search(
    client: AsyncClient, session: AsyncSession
) -> None:
    class Broken(RecordingQueue):
        async def enqueue_refresh(self, criteria: object, key: str) -> bool:
            raise ConnectionError("redis is down")

    set_queue(Broken())
    await add_city(session, "kazan", "Казань")
    await session.commit()
    r = await client.get("/api/vacancies", params={"city": "kazan"})
    assert r.status_code == 200 and r.json()["refreshing"] is False


async def test_run_refresh_ingests_and_marks_done(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.sources import registry

    kazan = await add_city(session, "kazan", "Казань")
    kazan.external_ids = {"trudvsem": "1600000000000"}
    await session.commit()
    trud = fixture("trudvsem/region_search.json")

    def build(settings, cities, **kwargs):  # type: ignore[no-untyped-def]
        transport = httpx.MockTransport(lambda r: httpx.Response(200, json=trud))
        sources = registry.build_sources(
            make_settings(), cities, only={"trudvsem"}, transport=transport
        )
        for a in sources.adapters:
            a.client.policy.min_interval_s = 0
        return sources

    monkeypatch.setattr(refresh, "build_sources", build)
    criteria = SearchCriteria(city="kazan")
    key, needed = await refresh.mark_requested(session, criteria)
    assert needed and await refresh.is_refreshing(session, key)

    [result] = await refresh.run_refresh(criteria)
    assert (result.source, result.status, result.saved) == ("trudvsem", "ok", 7)
    assert not await refresh.is_refreshing(session, key)
    run = await session.scalar(select(SourceRun))
    assert run is not None and run.trigger == "on_demand"


async def test_inline_queue_dedupes_and_survives_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[str] = []
    gate = asyncio.Event()

    async def fake_refresh(criteria: SearchCriteria, trigger: str = "on_demand") -> list[object]:
        started.append(criteria.city)
        await gate.wait()
        if criteria.city == "boom":
            raise RuntimeError("source exploded")
        return []

    monkeypatch.setattr("app.jobs.queue.run_refresh", fake_refresh)
    q = InlineQueue()
    assert await q.enqueue_refresh(SearchCriteria(city="kazan"), "k1") is True
    assert await q.enqueue_refresh(SearchCriteria(city="kazan"), "k1") is False  # уже идёт
    assert await q.enqueue_refresh(SearchCriteria(city="boom"), "k2") is True
    await asyncio.sleep(0)
    gate.set()
    await q.wait_idle()
    assert sorted(started) == ["boom", "kazan"]
    assert (
        await q.enqueue_refresh(SearchCriteria(city="kazan"), "k1") is True
    )  # после завершения — можно
    await q.close()


async def test_arq_queue_enqueues_unique_jobs() -> None:
    fake = fakeredis.FakeAsyncRedis()
    pool = ArqRedis(connection_pool=fake.connection_pool)
    q = ArqQueue("redis://unused", pool=pool)
    criteria = SearchCriteria(city="kazan", q="курьер")
    assert await q.enqueue_refresh(criteria, "abc") is True
    assert await q.enqueue_refresh(criteria, "abc") is False  # та же задача уже в очереди
    assert await q.enqueue_refresh(criteria, "other") is True
    assert await pool.zcard("arq:queue") == 2
    await q.close()


def test_worker_settings() -> None:
    names = {f.name for f in WorkerSettings.functions} | {c.name for c in WorkerSettings.cron_jobs}
    assert names == {
        "refresh_search",
        "cron:refresh_popular",
        "cron:deactivate_stale",
        "cron:notify_subscribers",
    }


async def test_deactivate_stale(session: AsyncSession) -> None:
    kazan = await add_city(session, "kazan", "Казань")
    old = await add_merged(session, "Старая", city=kazan)
    fresh = await add_merged(session, "Свежая", city=kazan, sources=["hh", "trudvsem"])
    await session.execute(
        update(Vacancy)
        .where(Vacancy.merged_id == old.id)
        .values(fetched_at=datetime.now(UTC) - timedelta(days=20))
    )
    # у свежей карточки одно объявление устарело, другое живое — карточка остаётся
    stale_one = await session.scalar(
        select(Vacancy.id).where(Vacancy.merged_id == fresh.id).limit(1)
    )
    await session.execute(
        update(Vacancy)
        .where(Vacancy.id == stale_one)
        .values(fetched_at=datetime.now(UTC) - timedelta(days=20))
    )
    await session.commit()

    assert await refresh.deactivate_stale() == 2
    session.expire_all()
    active = {m.title: m.is_active for m in await session.scalars(select(MergedVacancy))}
    assert active == {"Старая": False, "Свежая": True}


async def test_popular_criteria(session: AsyncSession) -> None:
    now = datetime.now(UTC)
    rows = [
        (SearchCriteria(city="kazan", q="бариста"), 50, now),
        (SearchCriteria(city="moscow"), 40, now),  # совпадает с популярным городом — не дублируем
        (SearchCriteria(city="spb", q="старый"), 99, now - timedelta(days=3)),  # давно не искали
    ]
    for criteria, hits, last_hit in rows:
        session.add(
            SearchRefresh(
                key=refresh.refresh_key(criteria),
                criteria=criteria.model_dump(mode="json"),
                hits=hits,
                last_hit_at=last_hit,
            )
        )
    await session.commit()
    picked = await refresh.popular_criteria(session)
    assert [(c.city, c.q) for c in picked] == [
        ("moscow", None),
        ("spb", None),
        ("kazan", None),
        ("ekaterinburg", None),
        ("novosibirsk", None),
        ("kazan", "бариста"),
    ]


async def test_sources_endpoint_metrics(client: AsyncClient, session: AsyncSession) -> None:
    now = datetime.now(UTC)
    for status, latency, fetched in [
        ("ok", 100, 50),
        ("ok", 300, 30),
        ("timeout", 900, 0),
        ("skipped", 1, 0),
    ]:
        session.add(
            SourceRun(
                source="trudvsem",
                trigger="periodic",
                started_at=now - timedelta(minutes=latency),
                status=status,
                fetched_count=fetched,
                latency_ms=latency,
                criteria={},
            )
        )
    session.add(
        SourceRun(
            source="remoteok",
            trigger="periodic",
            started_at=now - timedelta(days=3),
            status="error",
            error="boom",
            criteria={},
        )
    )
    await session.commit()

    r = await client.get("/api/sources")
    by = {s["source"]: s for s in r.json()}
    trud = by["trudvsem"]
    assert trud["status"] == "active" and trud["last_status"] == "ok"
    assert trud["last_24h"]["runs"] == 3  # skipped не считаем
    assert trud["last_24h"]["error_rate"] == round(1 / 3, 3)
    assert trud["last_24h"]["fetched"] == 80
    assert trud["last_24h"]["avg_latency_ms"] == 433 and trud["last_24h"]["p95_latency_ms"] == 840
    assert by["remoteok"]["last_24h"]["runs"] == 0 and by["remoteok"]["last_error"] == "boom"
    assert by["hh"]["status"] == "disabled" and by["glassdoor"]["detail"]


async def test_redis_cache_roundtrip_and_outage() -> None:
    cache = RedisCache("redis://localhost:6379")
    cache._redis = fakeredis.FakeAsyncRedis()  # type: ignore[assignment]
    await cache.set("k", {"items": [1, "два"]}, ttl_s=60)
    assert await cache.get("k") == {"items": [1, "два"]}
    assert await cache.get("missing") is None

    down = RedisCache("redis://127.0.0.1:1/0")  # порт закрыт: кэш молча не работает, сбор идёт
    await down.set("k", 1, ttl_s=60)
    assert await down.get("k") is None
    assert isinstance(MemoryCache(), MemoryCache)


async def test_refresh_status_endpoint_does_not_count_hits(
    client: AsyncClient, session: AsyncSession, queue: RecordingQueue
) -> None:
    await add_city(session, "kazan", "Казань")
    await session.commit()
    params = {"city": "kazan", "q": "курьер"}
    assert (await client.get("/api/vacancies/refresh-status", params=params)).json() == {
        "refreshing": False
    }
    await client.get("/api/vacancies", params=params)
    for _ in range(3):
        assert (await client.get("/api/vacancies/refresh-status", params=params)).json() == {
            "refreshing": True
        }
    row = await session.scalar(select(SearchRefresh))
    assert row is not None and row.hits == 1 and len(queue.enqueued) == 1
    await _age(session, minutes_refreshed=0, minutes_requested=1)
    assert (await client.get("/api/vacancies/refresh-status", params=params)).json() == {
        "refreshing": False
    }


async def test_robots_runs_are_not_outages(client: AsyncClient, session: AsyncSession) -> None:
    await add_city(session, "kazan", "Казань")
    session.add(
        SourceRun(
            source="superjob",
            trigger="on_demand",
            started_at=datetime.now(UTC),
            status="robots",
            error="robots.txt запрещает api.superjob.ru",
            criteria={},
        )
    )
    await session.commit()
    r = await client.get("/api/vacancies", params={"city": "kazan"})
    assert r.json()["degraded_sources"] == []
    by = {s["source"]: s for s in (await client.get("/api/sources")).json()}
    assert by["superjob"]["last_status"] == "robots" and by["superjob"]["last_24h"]["runs"] == 0
