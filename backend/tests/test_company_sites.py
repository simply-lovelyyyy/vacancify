import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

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
from app.sources.cities import CityDirectory, CityRef
from app.sources.company_sites import ats
from app.sources.company_sites.adapter import CompanySitesAdapter, Employer, employers_for
from app.sources.company_sites.jsonld import (
    extract_job_postings,
    parse_job_posting,
    sitemap_urls,
    vacancy_links,
)
from tests.sources_helpers import FIXTURES, fixture, make_adapter

CITIES = CityDirectory(
    [
        CityRef(None, "moscow", "Москва"),
        CityRef(None, "spb", "Санкт-Петербург"),
        CityRef(None, "kazan", "Казань"),
    ]
)
AVITO_HTML = (FIXTURES / "company_sites/avito_vacancy.html").read_text(encoding="utf-8")


def _ld(obj: object) -> str:
    return f'<script type="application/ld+json">{json.dumps(obj, ensure_ascii=False)}</script>'


# --- JSON-LD -------------------------------------------------------------------------------


def test_real_avito_job_posting() -> None:
    [posting] = extract_job_postings(AVITO_HTML)
    p = parse_job_posting(posting)
    assert p is not None
    assert p.title.startswith("Менеджер по работе с ключевыми клиентами")
    assert p.employer == "Авито"
    assert p.city == "Санкт-Петербург, гибрид" and p.country == "RU"
    assert p.schedule == {Schedule.FULL_DAY}
    assert p.published_at is not None and p.description and len(p.description) > 500
    assert "<" not in p.description


def test_graph_itemlist_and_broken_json() -> None:
    graph = {
        "@context": "https://schema.org",
        "@graph": [{"@type": "Organization"}, {"@type": "JobPosting", "title": "A"}],
    }
    item_list = {
        "@type": "ItemList",
        "itemListElement": [{"@type": "ListItem", "item": {"@type": ["JobPosting"], "title": "B"}}],
    }
    html = _ld(graph) + _ld(item_list) + '<script type="application/ld+json">{broken</script>'
    assert [p["title"] for p in extract_job_postings(html)] == ["A", "B"]


def test_salary_experience_remote_and_expiry() -> None:
    p = parse_job_posting(
        {
            "@type": "JobPosting",
            "title": "Бариста",
            "datePosted": "2026-10-01",
            "validThrough": "2020-01-01T00:00:00+03:00",
            "employmentType": ["PART_TIME", "INTERN", "SEASONAL"],
            "jobLocationType": "TELECOMMUTE",
            "baseSalary": {
                "currency": "RUB",
                "value": {"minValue": 300, "maxValue": "400", "unitText": "HOUR"},
            },
            "experienceRequirements": {"monthsOfExperience": 18},
            "jobLocation": {
                "address": {"addressLocality": "Казань", "addressCountry": {"name": "Россия"}}
            },
            "identifier": {"value": "42"},
        }
    )
    assert p is not None
    assert (p.salary_from, p.salary_to, p.salary_currency, p.salary_period) == (
        300,
        400,
        "RUB",
        SalaryPeriod.HOUR,
    )
    assert p.experience == Experience.Y1_3
    assert p.schedule == {Schedule.PART_TIME} and p.employment == {Employment.INTERNSHIP}
    assert p.remote and p.city == "Казань" and p.country == "RU" and p.identifier == "42"
    assert p.unknown == {"employmentType": {"SEASONAL"}}
    assert p.valid_through is not None and p.valid_through < datetime.now(UTC)


def test_vacancy_links_and_sitemap() -> None:
    html = """
      <a href="/vacancies/prodazhi/20732/">x</a> <a href='https://career.avito.com/vacancies/it/1/#apply'>y</a>
      <a href="https://other.example/jobs/1">чужой домен</a> <a href="/about/">не вакансия</a>
      <a href="/vacancies/">сама страница</a> <a href="mailto:hr@example.com">почта</a>"""
    assert vacancy_links(html, "https://career.avito.com/vacancies/") == [
        "https://career.avito.com/vacancies/prodazhi/20732/",
        "https://career.avito.com/vacancies/it/1/",
    ]
    xml = "<urlset><url><loc> https://x.ru/vacancy/1/ </loc></url><url><loc>https://x.ru/about</loc></url></urlset>"
    assert sitemap_urls(xml) == ["https://x.ru/vacancy/1/", "https://x.ru/about"]


@pytest.mark.parametrize(
    ("value", "city", "formats"),
    [
        ("Санкт-Петербург, гибрид", "Санкт-Петербург", {WorkFormat.HYBRID}),
        ("Remote, France", "France", {WorkFormat.REMOTE}),
        ("Hybrid", None, {WorkFormat.HYBRID}),
        ("San Francisco, CA • New York, NY", "San Francisco", set()),
        (None, None, set()),
    ],
)
def test_split_location(value: str | None, city: str | None, formats: set[WorkFormat]) -> None:
    assert ats.split_location(value) == (city, formats)


# --- ATS -----------------------------------------------------------------------------------


def test_greenhouse_real_fixture() -> None:
    job = fixture("company_sites/greenhouse_gitlab.json")["jobs"][0]
    f = ats.greenhouse_fields(job)
    assert f["external_id"] == f"greenhouse:{job['id']}"
    assert f["url"] == job["absolute_url"]
    assert WorkFormat.REMOTE in f["work_format"]
    assert f["published_at"] is not None
    assert f["description"] and "&lt;" not in f["description"] and "<p>" not in f["description"]


def test_lever_real_fixture() -> None:
    posting = fixture("company_sites/lever_palantir.json")[0]
    f = ats.lever_fields(posting)
    assert f["external_id"] == f"lever:{posting['id']}"
    assert f["url"] == posting["hostedUrl"]
    assert f["city"] == "Singapore" and WorkFormat.HYBRID in f["work_format"]
    assert f["schedule"] == {Schedule.FULL_DAY}
    assert f["published_at"] == datetime.fromtimestamp(posting["createdAt"] / 1000, tz=UTC)


def test_lever_salary_range() -> None:
    f = ats.lever_fields(
        {
            "id": "x",
            "text": "Dev",
            "hostedUrl": "https://jobs.lever.co/x/1",
            "categories": {"commitment": "Intern"},
            "salaryRange": {
                "min": 50000,
                "max": 70000,
                "currency": "USD",
                "interval": "per-year-salary",
            },
        }
    )
    assert (f["salary_from"], f["salary_to"], f["salary_currency"], f["salary_period"]) == (
        50000,
        70000,
        "USD",
        SalaryPeriod.YEAR,
    )
    assert f["employment"] == {Employment.INTERNSHIP}


# --- адаптер целиком -------------------------------------------------------------------------

EMPLOYERS = [
    Employer(
        name="Авито",
        strategy="jsonld",
        careers_url="https://career.example.ru/vacancies/",
        sitemap_url="https://career.example.ru/sitemap.xml",
        cities=("spb",),
        max_pages=5,
    ),
    Employer(name="GitLab", strategy="greenhouse", token="gitlab", remote=True),
    Employer(
        name="Закрытый",
        strategy="jsonld",
        careers_url="https://closed.example.ru/jobs/",
        cities=("spb",),
    ),
]


def test_employers_for_criteria() -> None:
    names = lambda c: [e.name for e in employers_for(c, EMPLOYERS)]  # noqa: E731
    assert names(SearchCriteria(city="spb")) == ["Авито", "Закрытый"]
    assert names(SearchCriteria(city=CityScope.REMOTE)) == ["GitLab"]
    assert names(SearchCriteria(city="kazan", work_format=frozenset({WorkFormat.REMOTE}))) == [
        "GitLab"
    ]
    assert names(SearchCriteria(city="kazan")) == []


def _handler(requests: list[str]):  # type: ignore[no-untyped-def]
    listing = '<a href="/vacancies/sales/20732/">Менеджер</a><a href="/vacancies/it/1/">Dev</a>'
    sitemap_index = "<sitemapindex><sitemap><loc>https://career.example.ru/sitemap-vac.xml</loc></sitemap></sitemapindex>"
    sitemap_child = (
        "<urlset><url><loc>https://career.example.ru/vacancies/it/2/</loc></url></urlset>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requests.append(url)
        host = request.url.host
        if request.url.path == "/robots.txt":
            body = (
                "User-agent: *\nDisallow: /jobs/\n"
                if host == "closed.example.ru"
                else "User-agent: *\nAllow: /\n"
            )
            return httpx.Response(200, text=body)
        if url == "https://career.example.ru/vacancies/":
            return httpx.Response(200, text=listing)
        if url == "https://career.example.ru/sitemap.xml":
            return httpx.Response(200, text=sitemap_index)
        if url == "https://career.example.ru/sitemap-vac.xml":
            return httpx.Response(200, text=sitemap_child)
        if url == "https://career.example.ru/vacancies/sales/20732/":
            return httpx.Response(200, text=AVITO_HTML)
        if url.startswith("https://career.example.ru/vacancies/it/"):
            return httpx.Response(200, text="<html>без разметки</html>")
        raise AssertionError(url)

    return handler


async def test_jsonld_crawl_respects_robots_and_uses_sitemap() -> None:
    requests: list[str] = []
    adapter = make_adapter(CompanySitesAdapter, _handler(requests), cities=CITIES)
    adapter.client.policy.respect_robots = True
    adapter.employers = lambda: EMPLOYERS  # type: ignore[method-assign]

    raws = [r async for r in adapter.search(SearchCriteria(city="spb"))]
    assert len(raws) == 1  # JobPosting только на одной странице
    v = adapter.normalize(raws[0])
    assert v.is_company_site and v.source == "company_site"
    assert v.employer == "Авито"  # из нашего конфига — склеится с агрегаторами
    assert v.city_slug == "spb" and v.work_format == {WorkFormat.HYBRID}
    # identifier у Авито — {"name": "Продажи"} без номера, поэтому id — хеш адреса страницы
    assert (
        v.external_id
        == hashlib.sha1(b"https://career.example.ru/vacancies/sales/20732/").hexdigest()
    )
    # sitemap-индекс → дочерний sitemap → новая страница вакансии
    assert "https://career.example.ru/vacancies/it/2/" in requests
    # закрытый robots.txt сайт не трогаем дальше robots.txt и фиксируем это в статистике
    assert not any(u.startswith("https://closed.example.ru/jobs") for u in requests)
    assert adapter.stats.unknown_values == {"employer_error": {"Закрытый: blocked"}}


async def test_greenhouse_strategy_end_to_end() -> None:
    board = fixture("company_sites/greenhouse_gitlab.json")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/boards/gitlab/jobs"
        assert request.url.params["content"] == "true"
        return httpx.Response(200, json=board)

    adapter = make_adapter(CompanySitesAdapter, handler, cities=CITIES)
    adapter.employers = lambda: EMPLOYERS  # type: ignore[method-assign]
    raws = [r async for r in adapter.search(SearchCriteria(city=CityScope.REMOTE))]
    vacancies = [adapter.normalize(r) for r in raws]
    assert len(vacancies) == 3
    assert all(v.employer == "GitLab" and v.is_company_site for v in vacancies)


async def test_no_employers_is_skip() -> None:
    adapter = make_adapter(CompanySitesAdapter, cities=CITIES)
    adapter.employers = lambda: EMPLOYERS  # type: ignore[method-assign]
    with pytest.raises(SkipSearch):
        [r async for r in adapter.search(SearchCriteria(city="kazan"))]


def test_expired_posting_skipped() -> None:
    adapter = make_adapter(CompanySitesAdapter, cities=CITIES)
    raw = {
        "kind": "jsonld",
        "employer": "X",
        "page_url": "https://x.ru/vacancy/1",
        "data": {"@type": "JobPosting", "title": "Old", "validThrough": "2001-01-01"},
    }
    with pytest.raises(SkipRaw):
        adapter.normalize(raw)


def test_seed_config_is_valid() -> None:
    from app.sources.company_sites.adapter import load_employers

    employers = load_employers()
    assert {e.strategy for e in employers} <= {"greenhouse", "lever", "jsonld"}
    for e in employers:
        assert e.token if e.strategy in ("greenhouse", "lever") else e.careers_url
    assert Path(__file__).exists()
