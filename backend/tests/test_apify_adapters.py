import json
from urllib.parse import parse_qs

import httpx
import pytest

from app.domain.enums import CityScope, SalaryPeriod, WorkFormat
from app.domain.models import SearchCriteria
from app.sources.apify import REMOTE_SEARCH, IndeedAdapter, LinkedInAdapter
from app.sources.base import SkipSearch
from app.sources.cities import CityDirectory, CityRef
from tests.sources_helpers import fixture, make_adapter, make_settings

TOKEN = "test-apify-token"
CITIES = CityDirectory(
    [
        CityRef(None, "kazan", "Казань"),
        CityRef(None, "new-york", "Нью-Йорк", country="US", name_en="New York"),
        CityRef(None, "berlin", "Берлин", country="DE", name_en="Berlin"),
    ]
)
# Живые ответы акторов 2026-10-25 (без имён рекрутеров и данных о CEO)
INDEED_NY = fixture("apify/indeed_new_york.json")
INDEED_REMOTE = fixture("apify/indeed_remote.json")
LINKEDIN_REMOTE = fixture("apify/linkedin_remote.json")
LINKEDIN_BERLIN = fixture("apify/linkedin_berlin.json")


def adapter[A: IndeedAdapter | LinkedInAdapter](cls: type[A], handler=None) -> A:  # type: ignore[no-untyped-def]
    return make_adapter(cls, handler, cities=CITIES, settings=make_settings(apify_token=TOKEN))


def test_not_configured_without_token() -> None:
    assert not make_adapter(IndeedAdapter, settings=make_settings(apify_token="")).is_configured()
    assert adapter(LinkedInAdapter).is_configured()


@pytest.mark.parametrize("cls", [IndeedAdapter, LinkedInAdapter])
async def test_russia_is_skipped(cls: type[IndeedAdapter | LinkedInAdapter]) -> None:
    # без запроса к Apify: запуски платные, а Россию покрывают российские источники
    for criteria in (
        SearchCriteria(city="kazan"),
        SearchCriteria(city=CityScope.COUNTRY, country="RU"),
    ):
        with pytest.raises(SkipSearch):
            [r async for r in adapter(cls).search(criteria)]


def test_indeed_input_new_york_and_remote() -> None:
    a = adapter(IndeedAdapter)
    ny = a.build_input(SearchCriteria(city="new-york", q="barista", published_within_days=2))
    # «New York» без штата Indeed понимает как штат — уточняем
    assert ny == {
        "country": "us",
        "title": "barista",
        "location": "New York, NY",
        "limit": 50,
        "datePosted": "3",
    }
    remote = a.build_input(SearchCriteria(city=CityScope.REMOTE, q="python"))
    assert (remote["country"], remote["location"]) == ("us", "remote")


def test_linkedin_input_uses_remote_filter() -> None:
    a = adapter(LinkedInAdapter)
    remote = a.build_input(SearchCriteria(city=CityScope.REMOTE, q="python developer"))
    assert remote["keywords"] == "python developer"
    assert remote["urlParam"] == [{"key": "f_WT", "value": "2"}]
    berlin = a.build_input(SearchCriteria(city="berlin", q="barista"))
    assert berlin["location"] == "Berlin" and "urlParam" not in berlin


async def test_search_caps_cost_and_marks_remote_results() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=LINKEDIN_REMOTE)

    a = adapter(LinkedInAdapter, handler)
    got = [r async for r in a.search(SearchCriteria(city=CityScope.REMOTE, q="python"))]

    assert len(got) == 3 and all(r[REMOTE_SEARCH] for r in got)
    request = seen[0]
    assert request.url.path == "/v2/acts/valig~linkedin-jobs-scraper/run-sync-get-dataset-items"
    assert request.headers["Authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in str(request.url)  # токен не в URL — он попал бы в логи и ошибки
    query = parse_qs(request.url.query.decode())
    # pay-per-event: потолок расходов = старт + 50 вакансий по $0.0004
    assert float(query["maxTotalChargeUsd"][0]) == pytest.approx(0.021, abs=0.0002)
    assert query["limit"] == ["50"] and query["memory"] == ["1024"]
    assert json.loads(request.content)["urlParam"] == [{"key": "f_WT", "value": "2"}]


def test_indeed_normalize_new_york() -> None:
    v = adapter(IndeedAdapter).normalize(INDEED_NY[0])
    assert v.title == "Morning Opening Barista"
    assert v.employer == "Carnegie Hill Ice Cream Donuts & Coffee"
    assert (v.city_slug, v.country) == ("new-york", "US")
    assert v.address == "1460 Lexington Avenue"
    assert (v.salary_from, v.salary_to, v.salary_currency, v.salary_period) == (
        20,
        24,
        "USD",
        SalaryPeriod.HOUR,
    )
    assert v.source_url.startswith("https://") and v.description and "<" not in v.description
    assert "employer" not in v.raw  # карточку компании (с именем CEO) не храним


def test_indeed_remote_search_marks_remote() -> None:
    a = adapter(IndeedAdapter)
    v = a.normalize({**INDEED_REMOTE[0], REMOTE_SEARCH: True})
    assert WorkFormat.REMOTE in v.work_format and v.country == "US"


def test_linkedin_normalize() -> None:
    a = adapter(LinkedInAdapter)
    berlin = a.normalize(LINKEDIN_BERLIN[0])
    assert berlin.title == "Barista & Barkraft (w/m/d)"
    assert (berlin.city_slug, berlin.country) == ("berlin", "DE")
    assert WorkFormat.REMOTE not in berlin.work_format
    assert not {"recruiterName", "recruiterUrl"} & set(berlin.raw)

    remote = a.normalize({**LINKEDIN_REMOTE[0], REMOTE_SEARCH: True})
    assert remote.work_format == {WorkFormat.REMOTE}
    assert remote.published_at.year == 2025
