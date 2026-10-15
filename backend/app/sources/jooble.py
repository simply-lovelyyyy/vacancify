"""Jooble — API агрегатора вакансий по ключу (POST https://jooble.org/api/{key}).

Официальная документация (jooble.org/api/about) закрыта проверкой Cloudflare, поэтому формат
сверен с живым API по выданному ключу (2026-10-15/16), а не по памяти:
- тело JSON: keywords, location, page («1», «2», …); ответ: totalCount, jobs[] — title, company,
  location, snippet (HTML), salary (текстом), source (исходный сайт), type, link, updated, id;
- по 20 вакансий на страницу; страницы «плывут» (на 2-й до половины повторов) → дедуп по id;
- location «Remote» удалёнку не фильтрует → удалёнку определяем по самой вакансии;
- ключ выдан для одной страны (у нас — США, sources.yaml → market); ru.jooble.org/api — 401.
- robots.txt jooble.org /api/ не запрещает;
- пустые keywords и location одновременно → 400: поиск по стране без запроса пропускаем.
TODO: условия использования API Jooble — получить и сверить (на сайте за Cloudflare).
TODO: остальные параметры (radius, salary, datecreatedfrom, ResultOnPage) не проверены — не шлём.
"""

import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import ClassVar

from app.domain.enums import CityScope, Employment, SalaryPeriod, Schedule, WorkFormat
from app.domain.models import SearchCriteria, Vacancy
from app.sources.base import (
    RawVacancy,
    SkipRaw,
    SkipSearch,
    SourceAdapter,
    SourceHealth,
    SourceMode,
)
from app.sources.text import fix_mojibake, html_to_text, parse_salary_text

API = "https://jooble.org/api/{key}"
PAGE_SIZE = 20
_REMOTE = re.compile(r"\bremote\b|work from home|wfh|удал[её]нн", re.I)
_TYPES: list[tuple[str, Schedule | Employment]] = [
    ("full", Schedule.FULL_DAY),
    ("part", Schedule.PART_TIME),
    ("intern", Employment.INTERNSHIP),
    ("contract", Employment.GPH),
    ("temporary", Schedule.SIDE_JOB),
]
_PERIODS = {"hour": SalaryPeriod.HOUR, "month": SalaryPeriod.MONTH, "year": SalaryPeriod.YEAR}


def _utc(value: object) -> datetime | None:
    """Jooble отдаёт время без пояса («2026-10-10T00:00:00.0000000») — считаем его UTC."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class JoobleAdapter(SourceAdapter):
    name: ClassVar[str] = "jooble"
    label: ClassVar[str] = "Jooble"
    mode: ClassVar[SourceMode] = SourceMode.API

    @property
    def market(self) -> str:
        return self.config.market or "US"

    def is_configured(self) -> bool:
        return bool(self.settings.jooble_api_key)

    def build_body(self, c: SearchCriteria) -> dict[str, str]:
        keywords = (c.q or "").strip()
        if c.city == CityScope.REMOTE:
            # «Remote» в location не работает — добавляем в ключевые слова и фильтруем у себя
            return {"keywords": f"{keywords} remote".strip(), "location": ""}
        if c.city == CityScope.COUNTRY:
            if c.country != self.market:
                raise SkipSearch(f"jooble: ключ выдан для {self.market}, а не {c.country}")
            if not keywords:
                # пустые keywords и location API отклоняет (400, проверено 2026-10-16)
                raise SkipSearch("jooble: для поиска по всей стране нужен запрос")
            return {"keywords": keywords, "location": ""}
        city = self.cities.get(c.city)
        if city is None or city.country != self.market:
            raise SkipSearch(f"jooble: город {c.city} вне рынка ключа ({self.market})")
        return {"keywords": keywords, "location": city.name_en or city.name}

    async def search(self, criteria: SearchCriteria) -> AsyncIterator[RawVacancy]:
        body = self.build_body(criteria)
        url = API.format(key=self.settings.jooble_api_key)
        seen: set[str] = set()
        page = 1
        while len(seen) < self.config.max_results:
            data = await self.client.post_json(
                url, {**body, "page": str(page)}, cache_key_url="jooble:search"
            )
            jobs = data.get("jobs") or []
            fresh = [j for j in jobs if str(j.get("id")) not in seen]
            for job in fresh:
                seen.add(str(job.get("id")))
                yield job
                if len(seen) >= self.config.max_results:
                    return
            total = int(data.get("totalCount") or 0)
            if not jobs or not fresh or page * PAGE_SIZE >= total:
                return
            page += 1

    def normalize(self, raw: RawVacancy) -> Vacancy:
        if not raw.get("id") or not raw.get("title") or not raw.get("link"):
            raise SkipRaw("empty")
        title = html_to_text(fix_mojibake(str(raw["title"]))) or ""
        location = (fix_mojibake(raw.get("location")) or "").strip()
        snippet = html_to_text(fix_mojibake(raw.get("snippet")))
        city_name = location.split(",")[0].strip() or None
        city = self.cities.by_name(city_name)

        work_format: set[WorkFormat] = set()
        if _REMOTE.search(" ".join(filter(None, (location, title, snippet)))):
            work_format.add(WorkFormat.REMOTE)

        schedule: set[Schedule] = set()
        employment: set[Employment] = set()
        kind = str(raw.get("type") or "").lower()
        for keyword, mapped in _TYPES:
            if keyword in kind:
                (schedule if isinstance(mapped, Schedule) else employment).add(mapped)  # type: ignore[arg-type]

        salary_from, salary_to, currency, period = parse_salary_text(raw.get("salary"))
        if salary_from is None and salary_to is None:
            currency = period = None
        published = _utc(raw.get("updated"))
        return Vacancy(
            source=self.name,
            external_id=str(raw["id"]),
            source_url=str(raw["link"]),
            title=title,
            employer=fix_mojibake(raw.get("company")) or None,
            city=location or None,
            city_slug=city.slug if city else None,
            country=city.country
            if city
            else self.market
            if location and not _REMOTE.fullmatch(location)
            else None,
            salary_from=salary_from,
            salary_to=salary_to,
            salary_currency=currency,
            salary_period=_PERIODS.get(period) if period else None,
            schedule=frozenset(schedule),
            work_format=frozenset(work_format),
            employment=frozenset(employment),
            description=snippet,
            published_at=published or datetime.now(UTC),
            raw={k: raw.get(k) for k in ("id", "source", "type", "salary", "location", "updated")},
        )

    async def health(self) -> SourceHealth:
        if not self.is_configured():
            return SourceHealth(
                self.name, ok=False, status="not_configured", detail="нет JOOBLE_API_KEY"
            )
        try:
            await self.client.post_json(
                API.format(key=self.settings.jooble_api_key),
                {"keywords": "developer", "location": ""},
                use_cache=False,
            )
        except Exception as exc:
            return SourceHealth(
                self.name, ok=False, status=getattr(exc, "kind", "error"), detail=str(exc)
            )
        return SourceHealth(self.name, ok=True, status="ok", latency_ms=self.client.last_latency_ms)
