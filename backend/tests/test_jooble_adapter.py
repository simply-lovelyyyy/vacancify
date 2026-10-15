import json
from datetime import UTC

import httpx
import pytest

from app.core.http import SourceBlockedError
from app.domain.enums import CityScope, SalaryPeriod, Schedule, WorkFormat
from app.domain.models import SearchCriteria
from app.sources.base import SkipSearch
from app.sources.cities import CityDirectory, CityRef
from app.sources.jooble import JoobleAdapter
from app.sources.text import parse_salary_text
from tests.sources_helpers import fixture, make_adapter, make_settings

KEY = "test-jooble-key"
CITIES = CityDirectory(
    [
        CityRef(None, "kazan", "Казань"),
        CityRef(None, "new-york", "Нью-Йорк", country="US", name_en="New York"),
        CityRef(None, "seattle", "Сиэтл", country="US", name_en="Seattle"),
        CityRef(None, "berlin", "Берлин", country="DE", name_en="Berlin"),
    ]
)
BARISTA = fixture("jooble/barista_new_york.json")["jobs"]
REMOTE = fixture("jooble/python_remote.json")["jobs"]


def adapter(handler=None):  # type: ignore[no-untyped-def]
    return make_adapter(
        JoobleAdapter, handler, cities=CITIES, settings=make_settings(jooble_api_key=KEY)
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("$22 - $24 per hour", (22, 24, "USD", "hour")),
        ("$206.09k - $285.6k", (206090, 285600, "USD", "year")),  # без периода, но суммы годовые
        ("€50,000 a year", (50000, None, "EUR", "year")),
        ("up to $3,000 per month", (None, 3000, "USD", "month")),
        ("от 52 000 до 68 000 ₽", (52000, 68000, "RUB", None)),
        ("", (None, None, None, None)),
    ],
)
def test_parse_salary_text(text: str, expected: tuple[object, ...]) -> None:
    assert parse_salary_text(text) == expected


def test_normalize_live_new_york() -> None:
    a = adapter()
    v = a.normalize(BARISTA[0])
    assert v.title == "Barista" and v.employer == "Aramark"
    assert v.city_slug == "new-york" and v.country == "US"  # «New York, NY» по английскому названию
    assert (v.salary_from, v.salary_to, v.salary_currency, v.salary_period) == (
        22,
        24,
        "USD",
        SalaryPeriod.HOUR,
    )
    assert v.source_url.startswith("https://jooble.org/desc/")
    assert v.published_at.tzinfo == UTC
    assert v.raw["source"] == "successfactors.com"  # исходная площадка сохраняется
    for job in BARISTA:
        a.normalize(job)
    assert a.stats.unknown_values == {}


def test_yearly_salary_and_remote_detection() -> None:
    vacancies = [adapter().normalize(j) for j in REMOTE]
    first = vacancies[0]
    assert first.salary_period == SalaryPeriod.YEAR and first.salary_from == 206090
    assert first.city_slug == "seattle"
    # location «Remote» Jooble не фильтрует: удалёнка — только где об этом сказано в самой вакансии
    flagged = [v for v in vacancies if WorkFormat.REMOTE in v.work_format]
    for v in flagged:
        assert "remote" in " ".join([v.city or "", v.title, v.description or ""]).lower()


def test_type_mapping() -> None:
    v = adapter().normalize({**BARISTA[0], "type": "Full-time, Part-time"})
    assert v.schedule == {Schedule.FULL_DAY, Schedule.PART_TIME}


@pytest.mark.parametrize(
    ("criteria", "body"),
    [
        (
            SearchCriteria(city="new-york", q="barista"),
            {"keywords": "barista", "location": "New York"},
        ),
        (
            SearchCriteria(city=CityScope.COUNTRY, country="US", q="nurse"),
            {"keywords": "nurse", "location": ""},
        ),
        (
            SearchCriteria(city=CityScope.REMOTE, q="python"),
            {"keywords": "python remote", "location": ""},
        ),
    ],
)
def test_build_body(criteria: SearchCriteria, body: dict[str, str]) -> None:
    assert adapter().build_body(criteria) == body


@pytest.mark.parametrize(
    "criteria",
    [
        SearchCriteria(city="kazan"),
        SearchCriteria(city="berlin"),
        SearchCriteria(city=CityScope.COUNTRY),  # Россия — не рынок ключа
        SearchCriteria(city=CityScope.COUNTRY, country="US"),  # без запроса API отвечает 400
    ],
)
def test_outside_key_market_is_skipped(criteria: SearchCriteria) -> None:
    with pytest.raises(SkipSearch):
        adapter().build_body(criteria)


async def test_search_pages_dedupes_and_stops() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        page = int(json.loads(request.content)["page"])
        # страницы «плывут»: на второй часть повторов, третья — только повторы
        ids = {1: range(0, 20), 2: range(10, 30), 3: range(10, 30)}[page]
        return httpx.Response(
            200, json={"totalCount": 100, "jobs": [{**BARISTA[0], "id": str(i)} for i in ids]}
        )

    got = [r async for r in adapter(handler).search(SearchCriteria(city="new-york", q="barista"))]
    assert len(got) == 30 and len({r["id"] for r in got}) == 30
    assert [json.loads(r.content)["page"] for r in requests] == ["1", "2", "3"]
    assert requests[0].method == "POST" and requests[0].url.path == f"/api/{KEY}"


async def test_key_never_leaks_into_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="nope")

    with pytest.raises(SourceBlockedError) as exc:
        [r async for r in adapter(handler).search(SearchCriteria(city="new-york"))]
    assert KEY not in str(exc.value)


def test_not_configured_without_key() -> None:
    from app.sources.registry import build_sources

    status = {a.name: a.status for a in build_sources(make_settings(), CITIES).availability}
    assert status["jooble"] == "not_configured"
