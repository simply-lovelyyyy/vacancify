from datetime import UTC, datetime

import httpx
import pytest

from app.domain.enums import CityScope, Experience, SalaryPeriod, Schedule, WorkFormat
from app.domain.models import SearchCriteria
from app.sources.base import SkipRaw
from app.sources.superjob import SuperJobAdapter
from tests.sources_helpers import fixture, make_adapter, make_settings

RESP = fixture("superjob/vacancies.json")
ITEMS = {o["id"]: o for o in RESP["objects"]}
SETTINGS = make_settings(superjob_app_key="test-sj-key")


def adapter(handler=None):  # type: ignore[no-untyped-def]
    return make_adapter(SuperJobAdapter, handler, settings=SETTINGS)


def test_official_example() -> None:
    v = adapter().normalize(ITEMS[25746005])
    assert v.title == "Специалист по согласованиям"
    assert v.employer == "Комплекс Галерная 5"
    assert v.source_url.startswith("https://www.superjob.ru/vakansii/")
    assert v.salary_from is None and v.salary_currency is None  # «по договорённости»
    assert v.experience == Experience.Y3_6
    assert v.schedule == {Schedule.FULL_DAY} and v.work_format == {WorkFormat.OFFICE}
    assert v.city == "Санкт-Петербург" and v.city_slug is None  # СПб нет в тестовом справочнике
    assert v.published_at == datetime.fromtimestamp(1371554266, tz=UTC)


def test_rotation_salary_and_no_contacts() -> None:
    v = adapter().normalize(ITEMS[90000001])
    assert v.city_slug == "kazan"
    assert (v.salary_from, v.salary_to, v.salary_currency, v.salary_period) == (
        90000,
        120000,
        "RUB",
        SalaryPeriod.MONTH,
    )
    assert v.schedule == {Schedule.ROTATION} and v.work_format == {WorkFormat.ROTATION}
    assert v.experience == Experience.NONE
    assert v.description == "Доставка заказов\n\nОтветственность\n\nПроживание за счёт компании"
    for key in ("contact", "phone", "email"):
        assert key not in v.raw


def test_remote_part_time() -> None:
    v = adapter().normalize(ITEMS[90000002])
    assert v.work_format == {WorkFormat.REMOTE}
    assert v.schedule == {Schedule.PART_TIME}
    assert (v.salary_from, v.salary_to) == (45000, None)


def test_archived_skipped() -> None:
    with pytest.raises(SkipRaw):
        adapter().normalize(ITEMS[90000003])


@pytest.mark.parametrize(
    ("criteria", "expected"),
    [
        (SearchCriteria(city="kazan", q="курьер"), {"town": "Казань", "keyword": "курьер"}),
        (SearchCriteria(city=CityScope.REMOTE), {"place_of_work": 2}),
        (
            SearchCriteria(
                city="kazan",
                experience=frozenset({Experience.NONE}),
                schedule=frozenset({Schedule.ROTATION}),
                published_within_days=2,
            ),
            {"town": "Казань", "experience": 1, "type_of_work": 9, "period": 3},
        ),
        # несколько значений в группе — API не умеет OR, ничего не передаём
        (
            SearchCriteria(
                city="kazan",
                schedule=frozenset({Schedule.SHIFT, Schedule.SIDE_JOB}),
                experience=frozenset({Experience.NONE, Experience.Y1_3}),
            ),
            {"town": "Казань"},
        ),
    ],
)
def test_build_params(criteria: SearchCriteria, expected: dict[str, object]) -> None:
    params = {k: v for k, v in adapter().build_params(criteria).items() if v is not None}
    assert params == {"order_field": "date", "count": 100, **expected}


async def test_search_sends_key_and_follows_more() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        page = int(request.url.params["page"])
        return httpx.Response(
            200, json={"objects": [RESP["objects"][1]] * 100, "more": page < 1, "total": 200}
        )

    got = [r async for r in adapter(handler).search(SearchCriteria(city="kazan"))]
    assert len(got) == 200
    assert [r.url.params["page"] for r in seen] == ["0", "1"]
    assert seen[0].headers["X-Api-App-Id"] == "test-sj-key"
    assert seen[0].url.path == "/2.0/vacancies/"


def test_not_configured_without_key() -> None:
    from app.sources.registry import build_sources
    from tests.sources_helpers import CITIES

    status = {a.name: a.status for a in build_sources(make_settings(), CITIES).availability}
    assert status["superjob"] == "not_configured"


def test_live_fixture() -> None:
    """Настоящий ответ API: всё нормализуется, текст берётся из vacancyRichText, контактов нет."""
    a = adapter()
    live = fixture("superjob/kazan_live.json")["objects"]
    vacancies = [a.normalize(o) for o in live]
    assert a.stats.unknown_values == {}
    assert all(v.city_slug == "kazan" for v in vacancies)
    cashier = next(v for v in vacancies if v.title == "Продавец-кассир")
    assert cashier.employer == "Пятёрочка"
    assert (cashier.salary_from, cashier.salary_to) == (52000, 68000)
    assert cashier.description and cashier.description.startswith("«Пятерочка» приглашает")
    assert cashier.experience is None  # {id: 0, «Не имеет значения»}
    for v in vacancies:
        assert not {"phones", "phone", "faxes", "vacancyRichText"} & v.raw.keys()
        assert set(v.raw["client"]) <= {"id", "title", "link", "url"}
