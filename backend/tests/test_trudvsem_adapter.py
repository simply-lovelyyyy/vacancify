from datetime import UTC, datetime

import httpx
import pytest

from app.core.http import SourceUnavailableError
from app.domain.enums import CityScope, Employment, Experience, SalaryPeriod, Schedule, WorkFormat
from app.domain.models import SearchCriteria
from app.sources.trudvsem import TrudvsemAdapter, experience_bucket
from tests.sources_helpers import fixture, make_adapter

RESPONSE = fixture("trudvsem/region_search.json")
RAW = {v["vacancy"]["job-name"]: v["vacancy"] for v in RESPONSE["results"]["vacancies"]}


def normalize(title: str):  # type: ignore[no-untyped-def]
    return make_adapter(TrudvsemAdapter).normalize(RAW[title])


def test_baker_in_kazan() -> None:
    v = normalize("Пекарь")
    assert v.city_slug == "kazan"
    assert v.employer == "Пятёрочка" and v.employer_inn == "7702319337"
    assert (v.salary_from, v.salary_to, v.salary_currency) == (52000, 68000, "RUB")
    assert v.salary_period == SalaryPeriod.MONTH
    assert v.schedule == {Schedule.FLEXIBLE}
    assert v.work_format == {WorkFormat.OFFICE}
    assert v.experience == Experience.NONE
    assert v.published_at == datetime(2026, 6, 10, 9, 0, tzinfo=UTC)  # дата → полдень МСК
    assert v.source_url.startswith("https://trudvsem.ru/vacancy/card/")
    assert "Пекарь" in (v.description or "")


def test_personal_data_is_not_kept() -> None:
    for title in RAW:
        raw = normalize(title).raw
        assert "contact_list" not in raw and "contact_person" not in raw
        assert "email" not in raw["company"]


def test_remote_and_shift_and_part_time() -> None:
    assert normalize("Младший программист").work_format == {WorkFormat.REMOTE}
    assert normalize("Продавец-кассир").schedule == {Schedule.SHIFT}
    assert normalize("Уборщик производственных и служебных помещений").schedule == {
        Schedule.PART_TIME
    }


def test_city_outside_directory_is_kept_raw() -> None:
    title = next(t for t, v in RAW.items() if "Чистополь" in str(v["addresses"]))
    v = normalize(title)
    assert v.city_slug is None and v.country == "RU"
    assert v.city is not None and "Чистополь" in v.city


def test_temporary_work_is_known_but_unmapped() -> None:
    adapter = make_adapter(TrudvsemAdapter)
    v = adapter.normalize(RAW["Электрогазосварщик"])
    assert v.employment == frozenset() and v.schedule == {Schedule.FULL_DAY}
    for raw in RAW.values():
        adapter.normalize(raw)
    assert adapter.stats.unknown_values == {}  # все значения из фикстуры известны


def test_unknown_values_are_reported() -> None:
    adapter = make_adapter(TrudvsemAdapter)
    raw = {**RAW["Пекарь"], "schedule": "Скользящий график", "employment": "Сезонная"}
    adapter.normalize(raw)
    assert adapter.stats.unknown_values == {
        "schedule": {"Скользящий график"},
        "employment": {"Сезонная"},
    }


def test_rotation_keyword() -> None:
    v = make_adapter(TrudvsemAdapter).normalize({**RAW["Пекарь"], "schedule": "Вахтовый метод"})
    assert v.schedule == {Schedule.ROTATION} and v.work_format == {WorkFormat.ROTATION}


@pytest.mark.parametrize(
    ("years", "bucket"),
    [
        (0, Experience.NONE),
        (1, Experience.Y1_3),
        (2, Experience.Y1_3),
        (3, Experience.Y3_6),
        (5, Experience.Y3_6),
        (6, Experience.Y6_PLUS),
    ],
)
def test_experience_buckets(years: int, bucket: Experience) -> None:
    assert experience_bucket(years) == bucket


def test_internship_keyword() -> None:
    v = make_adapter(TrudvsemAdapter).normalize({**RAW["Пекарь"], "employment": "Стажировка"})
    assert v.employment == {Employment.INTERNSHIP}


async def test_search_uses_region_and_page_offset() -> None:
    requests: list[httpx.Request] = []
    vacancy = RESPONSE["results"]["vacancies"][0]

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        page = int(request.url.params["offset"])
        count = 100 if page < 2 else 30
        return httpx.Response(
            200,
            json={
                "status": "200",
                "meta": {"total": 230, "limit": 100},
                "results": {"vacancies": [vacancy] * count},
            },
        )

    adapter = make_adapter(TrudvsemAdapter, handler)
    got = [r async for r in adapter.search(SearchCriteria(city="kazan", q="пекарь"))]
    assert len(got) == 230
    assert requests[0].url.path == "/api/v1/vacancies/region/1600000000000"
    assert [r.url.params["offset"] for r in requests] == ["0", "1", "2"]
    assert requests[0].url.params["text"] == "пекарь"


async def test_country_scope_uses_all_vacancies_endpoint() -> None:
    url, _ = make_adapter(TrudvsemAdapter).build_request(SearchCriteria(city=CityScope.COUNTRY))
    assert url == "https://opendata.trudvsem.ru/api/v1/vacancies"


async def test_api_level_error_is_raised() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "500", "meta": {"error": "oops"}})

    adapter = make_adapter(TrudvsemAdapter, handler)
    health = await adapter.health()
    assert (health.ok, health.status) == (False, "error")
    with pytest.raises(SourceUnavailableError):
        [r async for r in adapter.search(SearchCriteria(city="kazan"))]
