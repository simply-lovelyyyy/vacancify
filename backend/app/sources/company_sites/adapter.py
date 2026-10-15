"""Вакансии с сайтов компаний: «разведчик» по списку работодателей + ATS API + JSON-LD.

Список работодателей — company_sites.yaml (seed). Автоматический поиск работодателей города
через 2ГИС / Яндекс Карты требует платных ключей — TODO, интерфейс тот же (Employer).

Стратегии:
- greenhouse / lever — публичные API систем найма (app/sources/company_sites/ats.py);
- jsonld — страница вакансий компании → ссылки на вакансии (+ sitemap) → schema.org JobPosting.
Каждый запрос — через PoliteClient: robots.txt соблюдается, капчи и защиту не обходим.
"""

import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

import yaml

from app.core.config import BACKEND_DIR
from app.core.http import SourceError
from app.domain.enums import CityScope, WorkFormat
from app.domain.models import SearchCriteria, Vacancy
from app.sources.base import (
    RawVacancy,
    SkipRaw,
    SkipSearch,
    SourceAdapter,
    SourceHealth,
    SourceMode,
)
from app.sources.catalog import COMPANY_SITE
from app.sources.company_sites import ats
from app.sources.company_sites.jsonld import (
    VACANCY_URL,
    extract_job_postings,
    is_expired,
    parse_job_posting,
    sitemap_urls,
    vacancy_links,
)

COMPANY_SITES_CONFIG = BACKEND_DIR / "company_sites.yaml"


@dataclass(frozen=True)
class Employer:
    name: str
    strategy: str  # greenhouse | lever | jsonld
    token: str | None = None  # для ATS
    careers_url: str | None = None  # для jsonld
    sitemap_url: str | None = None
    cities: tuple[str, ...] = ()  # где у компании вакансии (slug); пусто — только «вся страна»
    remote: bool = False  # есть удалённые вакансии — участвует в поиске «удалёнка»
    country: str | None = "RU"  # для поиска «вся страна»; None — компания без страны (all-remote)
    inn: str | None = None
    max_pages: int = 30
    extra: dict[str, Any] = field(default_factory=dict)


def load_employers(path: Path = COMPANY_SITES_CONFIG) -> list[Employer]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [
        Employer(
            name=e["name"],
            strategy=e["strategy"],
            token=e.get("token"),
            careers_url=e.get("careers_url"),
            sitemap_url=e.get("sitemap_url"),
            cities=tuple(e.get("cities") or ()),
            remote=bool(e.get("remote")),
            country=e.get("country", "RU"),
            inn=e.get("inn"),
            max_pages=int(e.get("max_pages", 30)),
        )
        for e in data.get("employers") or []
    ]


def employers_for(criteria: SearchCriteria, employers: list[Employer]) -> list[Employer]:
    remote_wanted = criteria.city == CityScope.REMOTE or WorkFormat.REMOTE in criteria.work_format
    picked = []
    for e in employers:
        in_country = criteria.city == CityScope.COUNTRY and e.country == criteria.country
        if in_country or (remote_wanted and e.remote) or criteria.city in e.cities:
            picked.append(e)
    return picked


class CompanySitesAdapter(SourceAdapter):
    name: ClassVar[str] = COMPANY_SITE
    label: ClassVar[str] = "Сайт компании"
    mode: ClassVar[SourceMode] = SourceMode.HTML
    employers_path: ClassVar[Path] = COMPANY_SITES_CONFIG

    def employers(self) -> list[Employer]:
        return load_employers(self.employers_path)

    async def search(self, criteria: SearchCriteria) -> AsyncIterator[RawVacancy]:
        employers = employers_for(criteria, self.employers())
        if not employers:
            raise SkipSearch("company_site: нет известных работодателей под эти критерии")
        budget = self.config.max_results
        for employer in employers:
            try:
                async for raw in self._employer_jobs(employer):
                    yield raw
                    budget -= 1
                    if budget <= 0:
                        return
            except SourceError as exc:
                # один сайт недоступен или закрыт robots.txt — остальные собираем дальше
                self.stats.unknown("employer_error", f"{employer.name}: {exc.kind}")

    async def _employer_jobs(self, e: Employer) -> AsyncIterator[RawVacancy]:
        if e.strategy == "greenhouse" and e.token:
            for job in await ats.fetch_greenhouse(self.client, e.token):
                yield {"kind": "greenhouse", "employer": e.name, "inn": e.inn, "data": job}
        elif e.strategy == "lever" and e.token:
            for posting in await ats.fetch_lever(self.client, e.token, self.config.max_results):
                yield {"kind": "lever", "employer": e.name, "inn": e.inn, "data": posting}
        elif e.strategy == "jsonld" and e.careers_url:
            for url in await self._vacancy_pages(e):
                html = await self.client.get_text(url)
                for posting in extract_job_postings(html):
                    yield {
                        "kind": "jsonld",
                        "employer": e.name,
                        "inn": e.inn,
                        "page_url": url,
                        "data": posting,
                    }

    async def _vacancy_pages(self, e: Employer) -> list[str]:
        assert e.careers_url
        html = await self.client.get_text(e.careers_url)
        pages = vacancy_links(html, e.careers_url, limit=e.max_pages)
        if len(pages) < e.max_pages and e.sitemap_url:
            pages += [u for u in await self._sitemap(e.sitemap_url) if u not in pages]
        # сама страница списка тоже может содержать JobPosting (ItemList)
        return [e.careers_url, *pages][: e.max_pages + 1]

    async def _sitemap(self, url: str, depth: int = 0) -> list[str]:
        urls = sitemap_urls(await self.client.get_text(url))
        found = [u for u in urls if not u.endswith(".xml") and VACANCY_URL.search(u)]
        if depth == 0:  # индекс sitemap — заходим на один уровень
            for child in [u for u in urls if u.endswith(".xml")][:5]:
                found += await self._sitemap(child, depth + 1)
        return found

    def normalize(self, raw: RawVacancy) -> Vacancy:
        kind, data = raw.get("kind"), raw.get("data") or {}
        if kind == "greenhouse":
            fields = ats.greenhouse_fields(data)
        elif kind == "lever":
            fields = ats.lever_fields(data)
        elif kind == "jsonld":
            fields = self._jsonld_fields(data, raw.get("page_url"))
        else:
            raise SkipRaw(f"unknown kind {kind}")

        title = (fields.get("title") or "").strip()
        url = fields.get("url")
        if not title or not url:
            raise SkipRaw("no title or url")
        city_name = fields.get("city")
        city = self.cities.by_name(city_name)
        published = fields.get("published_at") or datetime.now(
            UTC
        )  # нет даты — считаем «впервые увидели»
        external_id = fields.get("external_id")
        if kind == "jsonld" and external_id:
            external_id = (
                f"{external_id}@{raw.get('employer')}"  # id из разметки уникален лишь внутри сайта
            )
        return Vacancy(
            source=self.name,
            external_id=(external_id or hashlib.sha1(url.encode()).hexdigest())[:128],
            source_url=url,
            title=title[:512],
            # Название из нашего конфига, а не юрлицо из разметки: так работодатель склеивается
            # с тем же работодателем на агрегаторах
            employer=raw.get("employer") or fields.get("employer"),
            employer_inn=raw.get("inn"),
            city=city_name,
            city_slug=city.slug if city else None,
            country=city.country if city else fields.get("country"),
            salary_from=fields.get("salary_from"),
            salary_to=fields.get("salary_to"),
            salary_currency=fields.get("salary_currency"),
            salary_period=fields.get("salary_period"),
            experience=fields.get("experience"),
            schedule=frozenset(fields.get("schedule") or ()),
            work_format=frozenset(fields.get("work_format") or ()),
            employment=frozenset(fields.get("employment") or ()),
            description=fields.get("description"),
            published_at=published,
            is_company_site=True,
            raw={"kind": kind, "employer": raw.get("employer"), "url": url},
        )

    def _jsonld_fields(self, data: dict[str, Any], page_url: str | None) -> dict[str, Any]:
        parsed = parse_job_posting(data)
        if parsed is None or is_expired(parsed):
            raise SkipRaw("no title or expired")
        for field_name, values in parsed.unknown.items():
            for value in values:
                self.stats.unknown(field_name, value)
        city, formats = ats.split_location(parsed.city)
        if parsed.remote:
            formats.add(WorkFormat.REMOTE)
        url = parsed.url or page_url
        return {
            "external_id": f"jsonld:{parsed.identifier}" if parsed.identifier else None,
            "url": url,
            "title": parsed.title,
            "employer": parsed.employer,
            "city": city,
            "country": parsed.country,
            "work_format": formats,
            "schedule": parsed.schedule,
            "employment": parsed.employment,
            "experience": parsed.experience,
            "description": parsed.description,
            "published_at": parsed.published_at,
            "salary_from": parsed.salary_from,
            "salary_to": parsed.salary_to,
            "salary_currency": parsed.salary_currency,
            "salary_period": parsed.salary_period,
        }

    async def health(self) -> SourceHealth:
        return SourceHealth(
            self.name, ok=True, status="ok", detail=f"работодателей: {len(self.employers())}"
        )
