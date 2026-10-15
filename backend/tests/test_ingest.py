"""Сбор → БД → API: источники на моках, БД настоящая."""

import httpx
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Employer, MergedVacancy, SourceRun, Vacancy
from app.db.session import get_sessionmaker
from app.domain.models import SearchCriteria
from app.ingest.service import ingest
from app.sources.cities import load_city_directory
from app.sources.registry import build_sources
from tests.factories import add_city
from tests.sources_helpers import fixture, make_settings

HH = fixture("hh/search_page.json")
TRUD = fixture("trudvsem/region_search.json")


def handler_factory(*, hh_status: int = 200, trud_timeout: bool = False):  # type: ignore[no-untyped-def]
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.hh.ru":
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            if hh_status != 200:
                return httpx.Response(hh_status, json={"errors": [{"type": "captcha_required"}]})
            return httpx.Response(200, json=HH)
        if request.url.host == "opendata.trudvsem.ru":
            if trud_timeout:
                raise httpx.ReadTimeout("slow", request=request)
            return httpx.Response(200, json=TRUD)
        raise AssertionError(request.url)

    return handler


async def _setup(session: AsyncSession) -> None:
    kazan = await add_city(session, "kazan", "Казань")
    moscow = await add_city(session, "moscow", "Москва")
    kazan.external_ids = {"hh": "88", "trudvsem": "1600000000000"}
    moscow.external_ids = {"hh": "1", "trudvsem": "7700000000000"}
    await session.commit()


async def _run(**handler_kwargs: object) -> list:  # type: ignore[type-arg]
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as s:
        cities = await load_city_directory(s)
    sources = build_sources(
        make_settings(),
        cities,
        only={"hh", "trudvsem"},
        transport=httpx.MockTransport(handler_factory(**handler_kwargs)),  # type: ignore[arg-type]
    )
    for a in sources.adapters:
        a.client.policy.min_interval_s = 0
        a.client.policy.max_retries = 0
    try:
        return await ingest(sessionmaker, sources, cities, SearchCriteria(city="kazan"))
    finally:
        await sources.aclose()


async def test_ingest_saves_and_serves(session: AsyncSession, client: AsyncClient) -> None:
    await _setup(session)
    results = {r.source: r for r in await _run()}
    assert results["hh"].status == "ok" and results["hh"].saved == 5  # архивная пропущена
    assert results["hh"].skipped_raw == 1
    assert results["trudvsem"].status == "ok" and results["trudvsem"].saved == 7

    assert await session.scalar(select(func.count()).select_from(Vacancy)) == 12
    assert await session.scalar(select(func.count()).select_from(MergedVacancy)) == 12
    runs = (await session.scalars(select(SourceRun))).all()
    assert {(r.source, r.status, r.fetched_count) for r in runs} == {
        ("hh", "ok", 6),
        ("trudvsem", "ok", 7),
    }

    # данные видны через API с фильтрами
    r = await client.get("/api/vacancies", params={"city": "kazan", "q": "python"})
    titles = [i["title"] for i in r.json()["items"]]
    assert titles == ["Python-разработчик (Middle)"]
    card = r.json()["items"][0]
    assert card["sources"] == [
        {
            "source": "hh",
            "label": "hh.ru",
            "url": "https://hh.ru/vacancy/100000001",
            "published_at": "2026-10-14T07:00:00Z",
            "is_company_site": False,
        }
    ]
    r = await client.get("/api/vacancies", params={"city": "kazan", "work_format": "remote"})
    assert {i["title"] for i in r.json()["items"]} >= {
        "Python-разработчик (Middle)",
        "Младший программист",
    }

    # вакансия из Чистополя (нет в справочнике) видна в «вся страна», но не в Казани
    r = await client.get("/api/vacancies", params={"city": "all", "q": "уборщик"})
    assert r.json()["total"] == 1
    r = await client.get("/api/vacancies", params={"city": "kazan", "q": "уборщик"})
    assert r.json()["total"] == 0

    # почасовая ставка бариста не участвует в «зарплате от», но и не пропадает
    r = await client.get(
        "/api/vacancies", params={"city": "kazan", "q": "бариста", "salary_from": "50000"}
    )
    assert [i["salary"] for i in r.json()["items"]] == [
        {"from": 300, "to": 400, "currency": "RUB", "gross": False, "period": "hour"}
    ]
    r = await client.get(
        "/api/vacancies",
        params={
            "city": "kazan",
            "q": "бариста",
            "salary_from": "50000",
            "with_unknown_salary": "false",
        },
    )
    assert r.json()["total"] == 0


async def test_reingest_is_idempotent(session: AsyncSession) -> None:
    await _setup(session)
    await _run()
    second = {r.source: r for r in await _run()}
    assert second["trudvsem"].saved == 7
    assert await session.scalar(select(func.count()).select_from(Vacancy)) == 12
    assert await session.scalar(select(func.count()).select_from(MergedVacancy)) == 12
    # «Пятёрочка» встречается несколько раз — работодатель один, найден по ИНН
    assert (
        await session.scalar(
            select(func.count()).select_from(Employer).where(Employer.inn == "7702319337")
        )
        == 1
    )


async def test_failing_source_does_not_break_others(
    session: AsyncSession, client: AsyncClient
) -> None:
    await _setup(session)
    results = {r.source: r for r in await _run(hh_status=403, trud_timeout=True)}
    assert results["hh"].status == "blocked"
    assert results["trudvsem"].status == "timeout"
    r = await client.get("/api/vacancies", params={"city": "kazan"})
    assert r.status_code == 200
    assert {d["source"] for d in r.json()["degraded_sources"]} == {"hh", "trudvsem"}

    # источник ожил — плашка пропадает
    await _run()
    r = await client.get("/api/vacancies", params={"city": "kazan"})
    assert r.json()["degraded_sources"] == []
