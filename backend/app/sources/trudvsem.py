"""«Работа России» (trudvsem.ru) — официальный открытый API.

Документация: https://trudvsem.ru/opendata/api (сверено 2026-10-15):
- GET /api/v1/vacancies, /api/v1/vacancies/region/{region_code}; параметры text, offset, limit;
- offset — НОМЕР СТРАНИЦЫ (проверено: offset=0 и offset=1 не пересекаются), limit ≤ 100;
- не больше 10 000 записей на запрос; ответ ~10 с;
- фильтра по городу нет, только по региону (код КЛАДР региона, 13 цифр) → город берём из адреса.
TODO: experienceFrom/experienceTo — в документации не описано, включительны ли границы; пока
не передаём, опыт фильтруем у себя.
"""

import re
from collections.abc import AsyncIterator
from typing import Any, ClassVar

from app.core.http import SourceUnavailableError
from app.domain.enums import CityScope, Employment, Experience, SalaryPeriod, Schedule, WorkFormat
from app.domain.models import SearchCriteria, Vacancy
from app.sources.base import (
    RawVacancy,
    SkipRaw,
    SkipSearch,
    SourceAdapter,
    SourceHealth,
    SourceMode,
)
from app.sources.text import join_text, normalize_currency, parse_date_msk, positive_int

API = "https://opendata.trudvsem.ru/api/v1/vacancies"
# Города федерального значения: регион = город (Москва, Санкт-Петербург, Севастополь)
FEDERAL_CITY_REGIONS = {"7700000000000", "7800000000000", "9200000000000"}
PAGE_SIZE = 100

# Ключевые слова → наш словарь. Значения из выборки 300 вакансий (Казань, Москва):
# «Полный рабочий день», «Сменная работа», «Режим гибкого рабочего времени»,
# «Неполный рабочий день/неполная рабочая неделя», «Ненормированный рабочий день».
SCHEDULE_KEYWORDS: list[tuple[str, Schedule]] = [
    ("вахт", Schedule.ROTATION),
    ("смен", Schedule.SHIFT),
    ("гибк", Schedule.FLEXIBLE),
    ("неполн", Schedule.PART_TIME),
    ("полный", Schedule.FULL_DAY),
]
KNOWN_UNMAPPED_SCHEDULES = {"ненормированный рабочий день"}

# employment: «Полная занятость», «Дистанционная (удаленная) работа», «Временная работа»
EMPLOYMENT_KEYWORDS: list[tuple[str, Schedule | WorkFormat | Employment]] = [
    ("дистанц", WorkFormat.REMOTE),
    ("удален", WorkFormat.REMOTE),
    ("вахт", Schedule.ROTATION),
    ("стажир", Employment.INTERNSHIP),
    ("частичн", Schedule.PART_TIME),
    ("полная", Schedule.FULL_DAY),
]
KNOWN_UNMAPPED_EMPLOYMENT = {"временная работа", "сезонная работа"}


def experience_bucket(years: int) -> Experience:
    if years <= 0:
        return Experience.NONE
    if years < 3:
        return Experience.Y1_3
    if years < 6:
        return Experience.Y3_6
    return Experience.Y6_PLUS


def _parse_years(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str) and (m := re.search(r"\d+", value)):
        return int(m.group())
    return None


class TrudvsemAdapter(SourceAdapter):
    name: ClassVar[str] = "trudvsem"
    label: ClassVar[str] = "Работа России"
    mode: ClassVar[SourceMode] = SourceMode.API

    def build_request(self, c: SearchCriteria) -> tuple[str, dict[str, str | None]]:
        params: dict[str, str | None] = {"text": c.q}
        if c.city in (CityScope.COUNTRY, CityScope.REMOTE):
            if c.country != "RU":
                raise SkipSearch("trudvsem: только Россия")
            return API, params
        city = self.cities.get(c.city)
        region = city.external_ids.get(self.name) if city else None
        if not region:
            raise SkipSearch(f"trudvsem: нет кода региона для {c.city} — запусти sync_city_codes")
        return f"{API}/region/{region}", params

    async def search(self, criteria: SearchCriteria) -> AsyncIterator[RawVacancy]:
        url, params = self.build_request(criteria)
        fetched = 0
        page = 0
        while fetched < self.config.max_results:
            data = await self.client.get_json(url, {**params, "offset": page, "limit": PAGE_SIZE})
            if str(data.get("status")) != "200":
                raise SourceUnavailableError(f"trudvsem: {data.get('meta')}")
            items = (data.get("results") or {}).get("vacancies") or []
            for item in items:
                yield item.get("vacancy") or {}
                fetched += 1
                if fetched >= self.config.max_results:
                    return
            total = positive_int((data.get("meta") or {}).get("total")) or 0
            page += 1
            if len(items) < PAGE_SIZE or page * PAGE_SIZE >= total:
                return

    def normalize(self, raw: RawVacancy) -> Vacancy:
        if not raw.get("id") or not raw.get("job-name"):
            raise SkipRaw("empty")
        company = raw.get("company") or {}
        addresses = (raw.get("addresses") or {}).get("address") or []
        location = addresses[0].get("location") if addresses else None
        city = self.cities.find_in_text(location)
        region_code = str((raw.get("region") or {}).get("region_code") or "")
        if city is None and region_code in FEDERAL_CITY_REGIONS:
            city = self.cities.by_external(self.name, region_code)

        schedule: set[Schedule] = set()
        work_format: set[WorkFormat] = set()
        employment: set[Employment] = set()

        if value := (raw.get("schedule") or "").strip():
            lowered = value.lower()
            found = next((s for kw, s in SCHEDULE_KEYWORDS if kw in lowered), None)
            if found:
                schedule.add(found)
            elif lowered not in KNOWN_UNMAPPED_SCHEDULES:
                self.stats.unknown("schedule", value)

        if value := (raw.get("employment") or "").strip():
            lowered = value.lower().replace("ё", "е")
            mapped = next((m for kw, m in EMPLOYMENT_KEYWORDS if kw in lowered), None)
            if isinstance(mapped, Schedule):
                schedule.add(mapped)
            elif isinstance(mapped, WorkFormat):
                work_format.add(mapped)
            elif isinstance(mapped, Employment):
                employment.add(mapped)
            elif lowered not in KNOWN_UNMAPPED_EMPLOYMENT:
                self.stats.unknown("employment", value)

        if Schedule.ROTATION in schedule:
            work_format.add(WorkFormat.ROTATION)
        if not work_format and addresses:
            work_format.add(WorkFormat.OFFICE)  # есть адрес рабочего места и не удалёнка

        published = parse_date_msk(raw.get("creation-date")) or parse_date_msk(
            raw.get("date_modify")
        )
        if published is None:
            raise SkipRaw("no date")

        years = _parse_years((raw.get("requirement") or {}).get("experience"))
        salary_from = positive_int(raw.get("salary_min"))
        salary_to = positive_int(raw.get("salary_max"))

        clean = self.strip_personal_data(raw)
        if isinstance(clean.get("company"), dict):
            clean["company"] = {k: v for k, v in clean["company"].items() if k != "email"}

        return Vacancy(
            source=self.name,
            external_id=str(raw["id"]),
            source_url=raw.get("vac_url")
            or f"https://trudvsem.ru/vacancy/card/{company.get('companycode')}/{raw['id']}",
            title=str(raw["job-name"]).strip(),
            employer=company.get("name"),
            employer_inn=company.get("inn"),
            employer_site=company.get("site"),
            city=city.name if city else location,
            address=location,
            city_slug=city.slug if city else None,
            country="RU",  # «Работа России» публикует только российские вакансии
            salary_from=salary_from,
            salary_to=salary_to,
            salary_currency=normalize_currency((raw.get("currency") or "").strip("«»"))
            if salary_from or salary_to
            else None,
            salary_period=SalaryPeriod.MONTH if salary_from or salary_to else None,
            experience=experience_bucket(years) if years is not None else None,
            schedule=frozenset(schedule),
            work_format=frozenset(work_format),
            employment=frozenset(employment),
            description=join_text(raw.get("duty"), raw.get("requirements")),
            published_at=published,
            raw=clean,
        )

    async def health(self) -> SourceHealth:
        try:
            data = await self.client.get_json(API, {"offset": 0, "limit": 1}, use_cache=False)
            if str(data.get("status")) != "200":
                raise SourceUnavailableError(f"trudvsem: {data.get('meta')}")
        except Exception as exc:
            return SourceHealth(
                self.name, ok=False, status=getattr(exc, "kind", "error"), detail=str(exc)
            )
        return SourceHealth(self.name, ok=True, status="ok", latency_ms=self.client.last_latency_ms)
