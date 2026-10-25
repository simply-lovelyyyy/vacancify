"""Indeed и LinkedIn через Apify — платформу, где сторонние «акторы» собирают данные с сайтов.

ВАЖНО: это отступление от общего правила проекта. Indeed и LinkedIn не дают публичного API
поиска вакансий и запрещают автоматический сбор в своих условиях; акторы обходят их защиту
от ботов (прокси). Подключено осознанным решением владельца проекта 2026-10-18 — см. README,
раздел «Юридические риски». Выключается одной строкой в sources.yaml (status: disabled).

Сверено 2026-10-18 по API Apify и описаниям акторов (а не по памяти):
- POST https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items — тело = вход актора,
  ответ — массив результатов; токен в заголовке «Authorization: Bearer» (рекомендовано Apify);
  синхронный запуск дольше 300 с → 408; оба актора — pay-per-event, для них потолок расходов
  задаёт maxTotalChargeUsd (maxItems действует только на pay-per-result; проверено 2026-10-25:
  с одним maxItems Apify отвечает 400 max-total-charge-usd-below-minimum);
- valig/indeed-jobs-scraper: вход country (список кодов, России нет; «uk» для Великобритании),
  title, location, limit, datePosted («1», «3», «7», «14»); $0.0001 за вакансию + $0.001 за запуск;
- valig/linkedin-jobs-scraper: вход keywords, location, datePosted («r86400», «r604800»,
  «r2592000»), limit; $0.0004 за вакансию + $0.001 за запуск.
Запуски платные, поэтому: только зарубежье и удалёнка, не больше max_results за запуск,
кэш ответов на cache_ttl_s (sources.yaml).
"""

import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime, time
from typing import Any, ClassVar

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
from app.sources.cities import CityRef
from app.sources.text import fix_mojibake, html_to_text, parse_datetime, parse_salary_text

RUN_SYNC = "https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"
RUN_TIMEOUT_S = 240  # меньше лимита Apify в 300 с: лучше свой понятный таймаут, чем 408
RUN_MEMORY_MB = 1024  # «Actor Start» берётся за каждый ГБ памяти — фиксируем 1 ГБ = 1 событие
REMOTE_SEARCH = "_vh_remote_search"  # метка в сыром объявлении: найдено поиском удалёнки
START_USD = 0.001  # цена «Actor Start» на тарифе FREE (pricingInfos актора, 2026-10-25)
_REMOTE = re.compile(r"\bremote\b|work from home|удал[её]нн", re.I)
_UNITS = {"YEAR": SalaryPeriod.YEAR, "MONTH": SalaryPeriod.MONTH, "HOUR": SalaryPeriod.HOUR}
_TYPES: list[tuple[str, Schedule | Employment]] = [
    ("full", Schedule.FULL_DAY),
    ("part", Schedule.PART_TIME),
    ("intern", Employment.INTERNSHIP),
    ("contract", Employment.GPH),
    ("temporary", Schedule.SIDE_JOB),
]


def _types(values: list[str]) -> tuple[set[Schedule], set[Employment]]:
    schedule: set[Schedule] = set()
    employment: set[Employment] = set()
    for value in values:
        low = value.lower()
        for keyword, mapped in _TYPES:
            if keyword in low:
                if isinstance(mapped, Schedule):
                    schedule.add(mapped)
                else:
                    employment.add(mapped)
    return schedule, employment


class ApifyActorAdapter(SourceAdapter):
    """Общая часть: запуск актора, проверка ключа, выбор рынка по критериям."""

    mode: ClassVar[SourceMode] = (
        SourceMode.HTML
    )  # данные собраны со страниц сайта, не из API площадки
    actor: ClassVar[str]
    item_usd: ClassVar[float]  # цена одной вакансии на тарифе FREE

    def is_configured(self) -> bool:
        return bool(self.settings.apify_token)

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.settings.apify_token}"}

    def _target(self, c: SearchCriteria) -> tuple[str, str | None]:
        """(страна ISO, город на английском или None). Россию пропускаем: Indeed её не покрывает,
        LinkedIn в России заблокирован, а российские площадки у нас и так есть."""
        if c.city == CityScope.REMOTE:
            return "REMOTE", None
        if c.city == CityScope.COUNTRY:
            if c.country == "RU":
                raise SkipSearch(f"{self.name}: Россию покрывают российские источники")
            return c.country, None
        city: CityRef | None = self.cities.get(c.city)
        if city is None or city.country == "RU":
            raise SkipSearch(f"{self.name}: только зарубежные города и удалёнка")
        return city.country, city.name_en or city.name

    def build_input(self, c: SearchCriteria) -> dict[str, Any]:
        raise NotImplementedError

    async def search(self, criteria: SearchCriteria) -> AsyncIterator[RawVacancy]:
        body = self.build_input(criteria)
        url = RUN_SYNC.format(actor=self.actor)
        # потолок расходов на запуск: старт + max_results вакансий (с запасом на округление)
        max_charge = f"{START_USD + self.item_usd * self.config.max_results + 0.0001:.4f}"
        query = (
            f"?timeout={RUN_TIMEOUT_S}&memory={RUN_MEMORY_MB}&maxTotalChargeUsd={max_charge}"
            f"&limit={self.config.max_results}&clean=1"
        )
        items = await self.client.post_json(url + query, body, headers=self._headers)
        if not isinstance(items, list):
            return
        remote = criteria.city == CityScope.REMOTE
        for item in items[: self.config.max_results]:
            if isinstance(item, dict):
                # поиск шёл с фильтром «удалённо» — сама вакансия об этом может не говорить
                yield {**item, REMOTE_SEARCH: True} if remote else item

    async def health(self) -> SourceHealth:
        if not self.is_configured():
            return SourceHealth(
                self.name, ok=False, status="not_configured", detail="нет APIFY_TOKEN"
            )
        # Запуск актора стоит денег — проверяем только доступ к API и токен
        try:
            await self.client.get_json(
                "https://api.apify.com/v2/users/me", headers=self._headers, use_cache=False
            )
        except Exception as exc:
            return SourceHealth(
                self.name, ok=False, status=getattr(exc, "kind", "error"), detail=str(exc)
            )
        return SourceHealth(self.name, ok=True, status="ok", latency_ms=self.client.last_latency_ms)


INDEED_COUNTRIES = {
    "AR", "AU", "AT", "BH", "BE", "BR", "CA", "CL", "CN", "CO", "CR", "CZ", "DK", "EC", "EG", "FI",
    "FR", "DE", "GR", "HK", "HU", "IN", "ID", "IE", "IL", "IT", "JP", "KW", "LU", "MY", "MX", "MA",
    "NL", "NZ", "NG", "NO", "OM", "PK", "PA", "PE", "PH", "PL", "PT", "QA", "RO", "SA", "SG", "ZA",
    "KR", "ES", "SE", "CH", "TW", "TH", "TR", "UA", "AE", "GB", "US", "UY", "VE", "VN",
}  # fmt: skip
INDEED_DATE = ((1, "1"), (3, "3"), (7, "7"), (14, "14"))
# Города-тёзки штатов: «New York» Indeed понимает как штат (живой запуск 2026-10-25 вернул
# Олбани и Форт-Драм), поэтому уточняем
INDEED_LOCATION = {("US", "New York"): "New York, NY", ("US", "Washington"): "Washington, DC"}


class IndeedAdapter(ApifyActorAdapter):
    name: ClassVar[str] = "indeed"
    label: ClassVar[str] = "Indeed"
    actor: ClassVar[str] = "valig~indeed-jobs-scraper"
    item_usd: ClassVar[float] = 0.0001

    def build_input(self, c: SearchCriteria) -> dict[str, Any]:
        country, city = self._target(c)
        keywords = (c.q or "").strip()
        if country == "REMOTE":
            country, city = "US", "remote"  # у Indeed удалёнка — это location «remote»
        if country not in INDEED_COUNTRIES:
            raise SkipSearch(f"indeed: страны {country} нет в списке актора")
        body: dict[str, Any] = {
            "country": "uk" if country == "GB" else country.lower(),
            "title": keywords,
            "location": INDEED_LOCATION.get((country, city or ""), city or ""),
            "limit": self.config.max_results,
        }
        if c.published_within_days:
            body["datePosted"] = next(
                (v for d, v in INDEED_DATE if d >= c.published_within_days), ""
            )
        return body

    def normalize(self, raw: RawVacancy) -> Vacancy:
        if raw.get("expired") or not raw.get("key") or not raw.get("title") or not raw.get("url"):
            raise SkipRaw("expired or empty")
        loc = raw.get("location") or {}
        city_name = loc.get("city")
        city = self.cities.by_name(city_name)
        attributes = [str(v) for v in (raw.get("attributes") or {}).values()]
        job_types = [str(v) for v in (raw.get("jobTypes") or {}).values()]
        schedule, employment = _types(job_types)

        work_format: set[WorkFormat] = set()
        text_attrs = " ".join(attributes)
        if (
            raw.get(REMOTE_SEARCH)
            or re.search(r"\bremote\b", text_attrs, re.I)
            or _REMOTE.search(str(city_name or ""))
        ):
            work_format.add(WorkFormat.REMOTE)
        if re.search(r"hybrid", text_attrs, re.I):
            work_format.add(WorkFormat.HYBRID)

        salary = raw.get("baseSalary") or {}
        unit = str(salary.get("unitOfWork") or "").upper()
        salary_from, salary_to = salary.get("min"), salary.get("max")
        has_salary = isinstance(salary_from, int | float) or isinstance(salary_to, int | float)

        description = raw.get("description") or {}
        employer = raw.get("employer") or {}
        published = parse_datetime(raw.get("datePublished")) or parse_datetime(
            raw.get("dateOnIndeed")
        )
        return Vacancy(
            source=self.name,
            external_id=str(raw["key"]),
            source_url=str(raw["url"]),
            title=str(raw["title"]).strip(),
            employer=employer.get("name") or None,
            employer_site=employer.get("corporateWebsite") or None,
            city=city_name,
            city_slug=city.slug if city else None,
            country=city.country if city else (loc.get("countryCode") or None),
            address=loc.get("streetAddress") or None,
            salary_from=round(salary_from) if isinstance(salary_from, int | float) else None,
            salary_to=round(salary_to) if isinstance(salary_to, int | float) else None,
            salary_currency=salary.get("currencyCode") if has_salary else None,
            salary_period=_UNITS.get(unit) if has_salary else None,
            schedule=frozenset(schedule),
            work_format=frozenset(work_format),
            employment=frozenset(employment),
            description=html_to_text(description.get("html")) or description.get("text") or None,
            published_at=published or datetime.now(UTC),
            # без данных о CEO и прочего «обогащения» карточки компании
            raw={k: raw.get(k) for k in ("key", "jobUrl", "jobTypes", "datePublished", "language")},
        )


LINKEDIN_DATE = ((1, "r86400"), (7, "r604800"), (30, "r2592000"))


class LinkedInAdapter(ApifyActorAdapter):
    name: ClassVar[str] = "linkedin"
    label: ClassVar[str] = "LinkedIn"
    actor: ClassVar[str] = "valig~linkedin-jobs-scraper"
    item_usd: ClassVar[float] = 0.0004

    def build_input(self, c: SearchCriteria) -> dict[str, Any]:
        country, city = self._target(c)
        keywords = (c.q or "").strip()
        location = "Worldwide" if country == "REMOTE" else city or country
        body: dict[str, Any] = {
            "keywords": keywords,
            "location": location,
            "limit": self.config.max_results,
        }
        if country == "REMOTE":
            # f_WT=2 — фильтр LinkedIn «Remote»; urlParam актора дописывает его в URL поиска.
            # Слово «remote» в запросе не помогает: живой запуск 2026-10-25 вернул офисные вакансии
            body["urlParam"] = [{"key": "f_WT", "value": "2"}]
        if c.published_within_days:
            body["datePosted"] = next(
                (v for d, v in LINKEDIN_DATE if d >= c.published_within_days), ""
            )
        return body

    def normalize(self, raw: RawVacancy) -> Vacancy:
        if not raw.get("id") or not raw.get("title") or not raw.get("url"):
            raise SkipRaw("empty")
        location = (fix_mojibake(raw.get("location")) or "").strip()
        city_name = location.split(",")[0].strip() or None
        city = self.cities.by_name(city_name)
        description = html_to_text(raw.get("descriptionHtml")) or raw.get("description") or None
        schedule, employment = _types([str(raw.get("contractType") or "")])
        if str(raw.get("experienceLevel") or "").lower() == "internship":
            employment.add(Employment.INTERNSHIP)
        remote = raw.get(REMOTE_SEARCH) or _REMOTE.search(location) or _REMOTE.search(raw["title"])
        work_format = {WorkFormat.REMOTE} if remote else set()

        salary_from, salary_to, currency, period = parse_salary_text(raw.get("salary"))
        if salary_from is None and salary_to is None:
            currency = period = None
        posted = raw.get("postedDate")
        published = None
        if isinstance(posted, str):
            try:
                published = datetime.combine(
                    datetime.fromisoformat(posted[:10]).date(), time(12), UTC
                )
            except ValueError:
                published = None
        return Vacancy(
            source=self.name,
            external_id=str(raw["id"]),
            source_url=str(raw["url"]),
            title=str(raw["title"]).strip(),
            employer=raw.get("companyName") or None,
            city=location or None,
            city_slug=city.slug if city else None,
            country=city.country if city else None,
            salary_from=salary_from,
            salary_to=salary_to,
            salary_currency=currency,
            salary_period={
                "hour": SalaryPeriod.HOUR,
                "month": SalaryPeriod.MONTH,
                "year": SalaryPeriod.YEAR,
            }.get(period or ""),
            schedule=frozenset(schedule),
            work_format=frozenset(work_format),
            employment=frozenset(employment),
            description=description,
            published_at=published or datetime.now(UTC),
            # без имени и профиля рекрутера и счётчиков откликов
            raw={
                k: raw.get(k)
                for k in ("id", "companyUrl", "experienceLevel", "contractType", "postedDate")
            },
        )
