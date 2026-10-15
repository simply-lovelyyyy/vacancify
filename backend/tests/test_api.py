from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SourceRun
from tests.factories import add_city, add_merged


@pytest.fixture
async def data(session: AsyncSession) -> dict[str, int]:
    kazan = await add_city(session, "kazan", "Казань")
    dev = await add_merged(
        session,
        "Python-разработчик",
        city=kazan,
        description="FastAPI",
        salary=(150_000, None),
        schedule=["full_day"],
        work_format=["remote", "hybrid"],
        sources=["hh", "trudvsem", "company_site"],
    )
    barista = await add_merged(session, "Бариста", city=kazan, schedule=["shift"])
    await session.commit()
    return {"dev": dev.id, "barista": barista.id}


async def test_city_is_the_only_required_param(client: AsyncClient, data: dict[str, int]) -> None:
    r = await client.get("/api/vacancies")
    assert r.status_code == 422
    assert r.json()["error"] == {
        "code": "city_required",
        "field": "city",
        "message": "Выбери город — или «вся страна» / «удалённо»",
    }
    r = await client.get("/api/vacancies", params={"city": "kazan"})
    assert r.status_code == 200
    assert r.json()["total"] == 2


async def test_empty_values_are_ignored(client: AsyncClient, data: dict[str, int]) -> None:
    params = (
        "city=kazan&q=&salary_from=&schedule=&work_format[]=&experience=,&sort=&page=&per_page="
    )
    r = await client.get(f"/api/vacancies?{params}")
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 2


@pytest.mark.parametrize(
    "query",
    [
        "schedule=shift&schedule=full_day",
        "schedule[]=shift&schedule[]=full_day",
        "schedule=shift,full_day",
    ],
)
async def test_multi_value_forms(client: AsyncClient, data: dict[str, int], query: str) -> None:
    r = await client.get(f"/api/vacancies?city=kazan&{query}")
    assert r.json()["total"] == 2
    r = await client.get("/api/vacancies?city=kazan&schedule=shift&work_format=remote")
    assert r.json()["total"] == 0  # AND между группами


async def test_invalid_values_get_human_errors(client: AsyncClient, data: dict[str, int]) -> None:
    r = await client.get("/api/vacancies", params={"city": "kazan", "schedule": "nights"})
    assert r.status_code == 422
    assert r.json()["error"]["field"] == "schedule"
    r = await client.get("/api/vacancies", params={"city": "kazan", "salary_from": "много"})
    assert r.json()["error"] == {
        "code": "invalid_param",
        "field": "salary_from",
        "message": "Здесь нужно число",
    }
    r = await client.get("/api/vacancies", params={"city": "atlantis"})
    assert r.json()["error"]["code"] == "unknown_city"


async def test_card_shape(client: AsyncClient, data: dict[str, int]) -> None:
    r = await client.get("/api/vacancies", params={"city": "kazan", "work_format": "remote"})
    [card] = r.json()["items"]
    assert card["salary"] == {
        "from": 150_000,
        "to": None,
        "currency": "RUB",
        "gross": None,
        "period": None,
    }
    assert card["has_company_site"] is True
    assert [s["label"] for s in card["sources"]] == ["hh.ru", "Работа России", "Сайт компании"]
    assert "description" not in card

    r = await client.get("/api/vacancies", params={"city": "kazan", "schedule": "shift"})
    assert r.json()["items"][0]["salary"] is None  # без зарплаты — не прячем, а помечаем


async def test_vacancy_detail(client: AsyncClient, data: dict[str, int]) -> None:
    r = await client.get(f"/api/vacancies/{data['dev']}")
    assert r.status_code == 200
    assert r.json()["description"] == "FastAPI"
    r = await client.get("/api/vacancies/999999")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


async def test_per_page_is_capped(client: AsyncClient, data: dict[str, int]) -> None:
    r = await client.get("/api/vacancies", params={"city": "kazan", "per_page": "100000"})
    assert r.json()["per_page"] == 50


async def test_degraded_sources_reported(
    client: AsyncClient, session: AsyncSession, data: dict[str, int]
) -> None:
    now = datetime.now(UTC)
    session.add_all(
        [
            SourceRun(
                source="hh", trigger="periodic", started_at=now, status="timeout", criteria={}
            ),
            SourceRun(
                source="trudvsem", trigger="periodic", started_at=now, status="ok", criteria={}
            ),
        ]
    )
    await session.commit()
    r = await client.get("/api/vacancies", params={"city": "kazan"})
    assert r.json()["degraded_sources"] == [{"source": "hh", "label": "hh.ru"}]


async def test_cities(client: AsyncClient, data: dict[str, int]) -> None:
    r = await client.get("/api/cities", params={"q": "каз"})
    assert [c["slug"] for c in r.json()] == ["kazan"]
    r = await client.get("/api/cities", params={"q": "%"})
    assert r.json() == []


async def test_suggest(client: AsyncClient, session: AsyncSession) -> None:
    kazan = await add_city(session, "kazan", "Казань")
    for title in [
        "Python-разработчик",
        "Python-разработчик",
        "Разработчик 1С",
        "Бариста",
        "100%_пром",
    ]:
        await add_merged(session, title, city=kazan)
    await session.commit()
    r = await client.get("/api/suggest", params={"q": "разраб"})
    assert r.json() == ["Python-разработчик", "Разработчик 1С"]  # частые выше
    assert (await client.get("/api/suggest", params={"q": "p"})).json() == []  # слишком коротко
    assert (await client.get("/api/suggest", params={"q": "%_"})).json() == []


async def test_relocation_param_and_card_field(
    client: AsyncClient, session: AsyncSession, data: dict[str, int]
) -> None:
    from sqlalchemy import update

    from app.db.models import MergedVacancy

    await session.execute(
        update(MergedVacancy).where(MergedVacancy.id == data["dev"]).values(relocation=True)
    )
    await session.commit()
    r = await client.get("/api/vacancies", params={"city": "kazan", "relocation": "true"})
    assert [i["id"] for i in r.json()["items"]] == [data["dev"]]
    assert r.json()["items"][0]["relocation"] is True
    r = await client.get("/api/vacancies", params={"city": "kazan", "relocation": ""})
    assert r.json()["total"] == 2  # пустое значение — фильтр не задан
