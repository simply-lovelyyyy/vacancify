import contextlib
import json
from datetime import UTC, datetime

import httpx
import pytest

from app.core.http import SourceBlockedError
from app.domain.enums import (
    CityScope,
    Employment,
    Experience,
    SalaryPeriod,
    Schedule,
    WorkFormat,
)
from app.domain.models import SearchCriteria
from app.sources.base import SkipRaw, SkipSearch
from app.sources.hh import HhAdapter
from tests.sources_helpers import FIXTURES, fixture, make_adapter

PAGE = fixture("hh/search_page.json")
ITEMS = {item["id"]: item for item in PAGE["items"]}


def normalize(item_id: str):  # type: ignore[no-untyped-def]
    return make_adapter(HhAdapter).normalize(ITEMS[item_id])


def test_official_example_uses_legacy_fields() -> None:
    v = normalize("8331228")
    assert v.title == "Секретарь"
    assert v.source_url == "https://hh.ru/vacancy/8331228"
    assert v.city_slug == "moscow"
    assert (v.salary_from, v.salary_to, v.salary_currency, v.salary_gross) == (
        30000,
        None,
        "RUB",
        True,
    )
    assert v.salary_period == SalaryPeriod.MONTH
    assert v.schedule == {Schedule.FULL_DAY}  # из устаревшего schedule, новых полей нет
    assert v.published_at == datetime(2013, 7, 8, 12, 17, 21, tzinfo=UTC)
    assert "contacts" not in v.raw  # телефоны рекрутера не храним


def test_modern_fields() -> None:
    v = normalize("100000001")
    assert v.city_slug == "kazan"
    assert v.employer == "ООО «Тестовая Компания»"
    assert v.experience == Experience.Y1_3
    assert v.work_format == {WorkFormat.REMOTE, WorkFormat.HYBRID}
    assert v.schedule == {Schedule.FULL_DAY}
    assert v.employment == {Employment.LABOR}
    assert v.salary_gross is False
    assert (
        v.description == "Разрабатывать API на FastAPI\n\nОпыт с Python от 2 лет"
    )  # без <highlighttext>


def test_rotation() -> None:
    v = normalize("100000002")
    assert v.schedule == {Schedule.ROTATION}
    assert v.work_format == {WorkFormat.ROTATION}  # FIELD_WORK не превращаем в офис
    assert v.salary_period == SalaryPeriod.ROTATION
    assert v.experience == Experience.NONE


def test_side_job_shift_hourly() -> None:
    v = normalize("100000003")
    assert v.schedule == {Schedule.SIDE_JOB, Schedule.SHIFT}
    assert v.work_format == {WorkFormat.OFFICE}
    assert v.employment == {Employment.GPH}
    assert v.salary_period == SalaryPeriod.HOUR


def test_internship_unknown_city_flexible() -> None:
    v = normalize("100000004")
    assert v.city_slug is None and v.city == "Неизвестноград"
    assert v.employment == {Employment.INTERNSHIP}
    assert v.schedule == {Schedule.PART_TIME, Schedule.FLEXIBLE}
    assert v.salary_from is None and v.salary_currency is None


def test_archived_is_skipped() -> None:
    with pytest.raises(SkipRaw):
        normalize("100000005")


@pytest.mark.parametrize(
    ("criteria", "expected"),
    [
        (SearchCriteria(city="kazan"), {"area": "88", "order_by": "publication_time"}),
        (
            SearchCriteria(city=CityScope.COUNTRY, q="бариста"),
            {"area": "113", "text": "бариста", "order_by": "publication_time"},
        ),
        (
            SearchCriteria(city=CityScope.REMOTE),
            {"work_format": ["REMOTE"], "order_by": "publication_time"},
        ),
        # OR внутри группы, все значения выражаются в hh → передаём
        (
            SearchCriteria(
                city="kazan",
                work_format=frozenset({WorkFormat.REMOTE, WorkFormat.HYBRID}),
                schedule=frozenset({Schedule.ROTATION, Schedule.SIDE_JOB}),
                experience=frozenset({Experience.LT_1, Experience.Y1_3}),
                published_within_days=3,
            ),
            {
                "area": "88",
                "order_by": "publication_time",
                "work_format": ["HYBRID", "REMOTE"],
                "employment_form": ["FLY_IN_FLY_OUT", "SIDE_JOB"],
                "experience": ["between1And3", "noExperience"],
                "period": 3,
            },
        ),
        # «Сменный» в hh одним параметром не выразить → группу не передаём, фильтруем у себя
        (
            SearchCriteria(
                city="kazan",
                schedule=frozenset({Schedule.SHIFT, Schedule.SIDE_JOB}),
                work_format=frozenset({WorkFormat.REMOTE, WorkFormat.ROTATION}),
            ),
            {"area": "88", "order_by": "publication_time"},
        ),
    ],
)
def test_build_params(criteria: SearchCriteria, expected: dict[str, object]) -> None:
    params = make_adapter(HhAdapter).build_params(criteria)
    assert {k: v for k, v in params.items() if v is not None} == expected


def test_unknown_city_is_skipped_not_failed() -> None:
    with pytest.raises(SkipSearch):
        make_adapter(HhAdapter).build_params(SearchCriteria(city="atlantis"))


async def test_search_paginates_with_token_and_respects_limit() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        page = int(request.url.params["page"])
        items = [{**PAGE["items"][1], "id": f"{page}-{i}"} for i in range(100)]
        return httpx.Response(200, json={"items": items, "pages": 5, "found": 500, "page": page})

    adapter = make_adapter(HhAdapter, handler)
    adapter.config = adapter.config.__class__(**{**adapter.config.__dict__, "max_results": 150})
    got = [raw async for raw in adapter.search(SearchCriteria(city="kazan", q="python"))]
    assert len(got) == 150
    assert [r.url.params["page"] for r in requests] == ["0", "1"]
    assert requests[0].headers["Authorization"] == "Bearer test-token"
    assert requests[0].url.params["per_page"] == "100"
    assert requests[0].url.params["text"] == "python"


async def test_captcha_403_surfaces_as_blocked() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, content=json.dumps({"errors": [{"type": "captcha_required"}]}))

    adapter = make_adapter(HhAdapter, handler)
    with pytest.raises(SourceBlockedError):
        [raw async for raw in adapter.search(SearchCriteria(city="kazan"))]
    health = await adapter.health()
    assert (health.ok, health.status) == (False, "blocked")


@pytest.mark.skipif(
    not (FIXTURES / "hh" / "search_live.json").exists(),
    reason="живая фикстура появится после scripts/record_fixtures.py hh",
)
def test_live_fixture_normalizes_without_unknown_values() -> None:
    adapter = make_adapter(HhAdapter)
    for item in fixture("hh/search_live.json")["items"]:
        with contextlib.suppress(SkipRaw):
            adapter.normalize(item)
    assert adapter.stats.unknown_values == {}
