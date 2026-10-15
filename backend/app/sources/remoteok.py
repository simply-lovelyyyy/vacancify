"""Remote OK — публичный JSON API https://remoteok.com/api (сверено 2026-10-15).

- Ответ — массив: первый элемент содержит условия (legal), дальше ~100 последних вакансий.
- Параметров поиска в документации нет → забираем ленту целиком (с кэшем) и фильтруем у себя.
- Условия API: ссылка на вакансию на Remote OK (follow, без nofollow) и упоминание «Remote OK»
  как источника; логотип без письменного разрешения не используем.
- robots.txt: Allow: /, Crawl-delay: 1.
- Зарплата — годовая, в USD (salary_min / salary_max; 0 = не указана).
- Часть текстов приходит с двойной перекодировкой («MÃ©xico») — чиним fix_mojibake.
"""

from collections.abc import AsyncIterator
from typing import ClassVar

from app.domain.enums import CityScope, SalaryPeriod, WorkFormat
from app.domain.models import SearchCriteria, Vacancy
from app.sources.base import (
    RawVacancy,
    SkipRaw,
    SkipSearch,
    SourceAdapter,
    SourceHealth,
    SourceMode,
)
from app.sources.text import fix_mojibake, html_to_text, parse_datetime, positive_int

API = "https://remoteok.com/api"


class RemoteOkAdapter(SourceAdapter):
    name: ClassVar[str] = "remoteok"
    label: ClassVar[str] = "Remote OK"
    mode: ClassVar[SourceMode] = SourceMode.API

    async def search(self, criteria: SearchCriteria) -> AsyncIterator[RawVacancy]:
        wants_remote = (
            criteria.city == CityScope.REMOTE or WorkFormat.REMOTE in criteria.work_format
        )
        if not wants_remote:
            raise SkipSearch("remoteok: только удалённые вакансии")
        data = await self.client.get_json(API)
        jobs = [item for item in data if isinstance(item, dict) and item.get("id")]
        for item in jobs[: self.config.max_results]:
            yield item

    def normalize(self, raw: RawVacancy) -> Vacancy:
        if not raw.get("id") or not raw.get("position") or not raw.get("url"):
            raise SkipRaw("empty")
        published = parse_datetime(raw.get("date"))
        if published is None:
            raise SkipRaw("no date")
        salary_from = positive_int(raw.get("salary_min"))
        salary_to = positive_int(raw.get("salary_max"))
        has_salary = salary_from is not None or salary_to is not None
        location = (fix_mojibake(raw.get("location")) or "").strip()
        return Vacancy(
            source=self.name,
            external_id=str(raw["id"]),
            source_url=str(raw["url"]),
            title=(fix_mojibake(str(raw["position"])) or "").strip(),
            employer=fix_mojibake(raw.get("company")),
            city=location or None,
            salary_from=salary_from,
            salary_to=salary_to,
            salary_currency="USD" if has_salary else None,
            salary_period=SalaryPeriod.YEAR if has_salary else None,
            work_format=frozenset({WorkFormat.REMOTE}),
            description=html_to_text(fix_mojibake(raw.get("description"))),
            published_at=published,
            raw={k: v for k, v in raw.items() if k not in ("description", "logo", "company_logo")},
        )

    async def health(self) -> SourceHealth:
        try:
            await self.client.get_json(API, use_cache=False)
        except Exception as exc:
            return SourceHealth(
                self.name, ok=False, status=getattr(exc, "kind", "error"), detail=str(exc)
            )
        return SourceHealth(self.name, ok=True, status="ok", latency_ms=self.client.last_latency_ms)
