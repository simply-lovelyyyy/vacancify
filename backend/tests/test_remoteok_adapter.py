from datetime import UTC, datetime

import httpx
import pytest

from app.domain.enums import CityScope, SalaryPeriod, WorkFormat
from app.domain.models import SearchCriteria
from app.sources.base import SkipSearch
from app.sources.remoteok import RemoteOkAdapter
from app.sources.text import fix_mojibake
from tests.sources_helpers import fixture, make_adapter

API = fixture("remoteok/api.json")
JOBS = {j["id"]: j for j in API[1:]}


def test_normalize_with_salary() -> None:
    v = make_adapter(RemoteOkAdapter).normalize(JOBS["1137512"])
    assert v.title == "Customer Support Specialist"
    assert v.source_url.startswith(
        "https://remoteOK.com/remote-jobs/"
    )  # ссылка на Remote OK — условие API
    assert (v.salary_from, v.salary_to, v.salary_currency, v.salary_period) == (
        50000,
        90000,
        "USD",
        SalaryPeriod.YEAR,
    )
    assert v.work_format == {WorkFormat.REMOTE}
    assert v.city is None and v.city_slug is None
    assert v.published_at == datetime(2026, 10, 14, 1, 31, 49, tzinfo=UTC)
    assert v.description and "<" not in v.description
    assert "description" not in v.raw  # полный текст храним уже очищенным, не дублируем


def test_mojibake_is_fixed() -> None:
    v = make_adapter(RemoteOkAdapter).normalize(JOBS["1137482"])
    assert v.city == "Ciudad de México, Mexico"
    assert fix_mojibake("Москва") == "Москва"  # нормальный текст не трогаем
    assert fix_mojibake("Ciudad de MÃ©xico") == "Ciudad de México"


def test_zero_salary_means_unknown() -> None:
    v = make_adapter(RemoteOkAdapter).normalize(JOBS["1137510"])
    assert v.salary_from is None and v.salary_currency is None and v.salary_period is None


async def test_search_only_for_remote_and_skips_legal_notice() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=API)

    adapter = make_adapter(RemoteOkAdapter, handler)
    with pytest.raises(SkipSearch):
        [r async for r in adapter.search(SearchCriteria(city="kazan"))]
    assert calls == []

    got = [r async for r in adapter.search(SearchCriteria(city=CityScope.REMOTE))]
    assert [r["id"] for r in got] == [j["id"] for j in API[1:]]
    remote_chip = SearchCriteria(city="kazan", work_format=frozenset({WorkFormat.REMOTE}))
    assert len([r async for r in adapter.search(remote_chip)]) == 4
