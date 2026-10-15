"""SuperJob — официальный API https://api.superjob.ru (документация v2.20, сверено 2026-10-15).

- GET /2.0/vacancies/ (слеш в конце обязателен), ключ приложения в заголовке X-Api-App-Id;
  для поиска без контактов авторизация пользователя не нужна.
- count ≤ 100, page 0…, всего не больше 500 вакансий на запрос; 120 запросов в минуту с IP.
- town принимает название или ID города → ID не нужны, передаём название из справочника.
- Числовые фильтры (type_of_work, experience, place_of_work) — по одному значению.
Сверено с живым API по ключу (2026-10-15, один запрос): формат совпадает с v2.20, плюс
vacancyRichText (полный текст, HTML), phones / faxes (контакты — вычищаем), client,
trud_vsem.is_uploded (вакансию выгрузили в «Работу России» → будет дубль у trudvsem).
experience / place_of_work могут быть {id: 0, «Не имеет значения»} → «не указано».
robots.txt api.superjob.ru: «Disallow: /» для всех, /2.0/vacancies/ открыт только
AdsBot-Google-Mobile-Apps → по умолчанию robots: respect (источник не ходит), см. sources.yaml.
TODO: актуальная документация api.superjob.ru/doc/ закрыта (403); «Правила работы» — 404.
"""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import ClassVar

from app.domain.enums import CityScope, Experience, SalaryPeriod, Schedule, WorkFormat
from app.domain.models import SearchCriteria, Vacancy
from app.sources.base import (
    RawVacancy,
    SkipRaw,
    SkipSearch,
    SourceAdapter,
    SourceHealth,
    SourceMode,
)
from app.sources.text import join_text, normalize_currency, positive_int

API = "https://api.superjob.ru/2.0/vacancies/"
PAGE_SIZE = 100
MAX_TOTAL = 500

# Справочники из документации
TYPE_OF_WORK: dict[int, Schedule] = {
    6: Schedule.FULL_DAY,  # полный день
    10: Schedule.PART_TIME,  # неполный день
    12: Schedule.SHIFT,  # сменный график
    13: Schedule.PART_TIME,  # частичная занятость
    9: Schedule.ROTATION,  # вахтовым методом
    # 7 — временная работа: аналога в наших фильтрах нет
}
TYPE_OF_WORK_TO_SJ = {
    Schedule.FULL_DAY: 6,
    Schedule.PART_TIME: 10,
    Schedule.SHIFT: 12,
    Schedule.ROTATION: 9,
}
PLACE_OF_WORK: dict[int, WorkFormat] = {
    1: WorkFormat.OFFICE,
    2: WorkFormat.REMOTE,
}  # 3 — разъездной
EXPERIENCE: dict[int, Experience] = {
    1: Experience.NONE,
    2: Experience.Y1_3,  # «от 1 года»
    3: Experience.Y3_6,  # «от 3 лет»
    4: Experience.Y6_PLUS,  # «от 6 лет»
}
EXPERIENCE_TO_SJ = {
    Experience.NONE: 1,
    Experience.LT_1: 1,
    Experience.Y1_3: 2,
    Experience.Y3_6: 3,
    Experience.Y6_PLUS: 4,
}
PERIODS = (1, 3, 7)  # 0 — за всё время


def _id(obj: object) -> int | None:
    if isinstance(obj, dict) and isinstance(obj.get("id"), int):
        return int(obj["id"])
    return None


class SuperJobAdapter(SourceAdapter):
    name: ClassVar[str] = "superjob"
    label: ClassVar[str] = "SuperJob"
    mode: ClassVar[SourceMode] = SourceMode.API

    @property
    def _headers(self) -> dict[str, str]:
        return {"X-Api-App-Id": self.settings.superjob_app_key}

    def is_configured(self) -> bool:
        return bool(self.settings.superjob_app_key)

    def build_params(self, c: SearchCriteria) -> dict[str, str | int | None]:
        params: dict[str, str | int | None] = {
            "keyword": c.q,
            "order_field": "date",
            "count": PAGE_SIZE,
        }
        if c.city == CityScope.REMOTE:
            params["place_of_work"] = 2
        elif c.city == CityScope.COUNTRY:
            if c.country != "RU":
                raise SkipSearch("superjob: только Россия")
        else:
            city = self.cities.get(c.city)
            if city is None or city.country != "RU":
                raise SkipSearch(f"superjob: только города России, а не {c.city}")
            params["town"] = city.name

        # API принимает по одному значению; несколько (OR) — собираем шире, фильтруем у себя
        if len(c.experience) == 1:
            params["experience"] = EXPERIENCE_TO_SJ[next(iter(c.experience))]
        if len(c.schedule) == 1 and (sj := TYPE_OF_WORK_TO_SJ.get(next(iter(c.schedule)))):
            params["type_of_work"] = sj
        if c.work_format == frozenset({WorkFormat.REMOTE}):
            params["place_of_work"] = 2
        if c.published_within_days:
            params["period"] = next((p for p in PERIODS if p >= c.published_within_days), 0)
        return params

    async def search(self, criteria: SearchCriteria) -> AsyncIterator[RawVacancy]:
        params = self.build_params(criteria)
        limit = min(self.config.max_results, MAX_TOTAL)
        fetched = 0
        page = 0
        while fetched < limit:
            data = await self.client.get_json(API, {**params, "page": page}, headers=self._headers)
            items = data.get("objects") or []
            for item in items:
                yield item
                fetched += 1
                if fetched >= limit:
                    return
            page += 1
            if not items or not data.get("more"):
                return

    def normalize(self, raw: RawVacancy) -> Vacancy:
        if (
            raw.get("is_archive")
            or raw.get("is_storage")
            or not raw.get("id")
            or not raw.get("profession")
        ):
            raise SkipRaw("archived or empty")
        published_ts = raw.get("date_published")
        if not isinstance(published_ts, int):
            raise SkipRaw("no date")

        town = raw.get("town") or {}
        city = self.cities.by_name(town.get("title"))

        schedule: set[Schedule] = set()
        work_format: set[WorkFormat] = set()
        if (tow := _id(raw.get("type_of_work"))) is not None:
            if tow in TYPE_OF_WORK:
                schedule.add(TYPE_OF_WORK[tow])
            elif tow != 7:
                self.stats.unknown("type_of_work", str(tow))
        if (pow_ := _id(raw.get("place_of_work"))) in PLACE_OF_WORK:
            work_format.add(PLACE_OF_WORK[pow_])
        if Schedule.ROTATION in schedule:
            work_format.discard(WorkFormat.OFFICE)
            work_format.add(WorkFormat.ROTATION)

        exp_id = _id(raw.get("experience"))
        salary_from = None if raw.get("agreement") else positive_int(raw.get("payment_from"))
        salary_to = None if raw.get("agreement") else positive_int(raw.get("payment_to"))
        has_salary = salary_from is not None or salary_to is not None

        return Vacancy(
            source=self.name,
            external_id=str(raw["id"]),
            source_url=raw.get("link") or f"https://www.superjob.ru/vakansii/{raw['id']}.html",
            title=str(raw["profession"]).strip(),
            employer=raw.get("firm_name"),
            employer_site=raw.get("url"),
            city=town.get("title"),
            address=raw.get("address") if isinstance(raw.get("address"), str) else None,
            city_slug=city.slug if city else None,
            country=city.country if city else None,
            salary_from=salary_from,
            salary_to=salary_to,
            salary_currency=normalize_currency(raw.get("currency")) if has_salary else None,
            salary_period=SalaryPeriod.MONTH if has_salary else None,
            experience=EXPERIENCE.get(exp_id) if exp_id is not None else None,
            schedule=frozenset(schedule),
            work_format=frozenset(work_format),
            # Живой API (2026-10-15) кладёт полный текст в HTML-поле vacancyRichText, а work
            # и т. п. часто пустые — старые поля оставляем запасным вариантом
            description=join_text(raw.get("vacancyRichText"))
            or join_text(raw.get("work"), raw.get("candidat"), raw.get("compensation")),
            published_at=datetime.fromtimestamp(published_ts, tz=UTC),
            raw=self._clean_raw(raw),
        )

    def _clean_raw(self, raw: RawVacancy) -> RawVacancy:
        clean = self.strip_personal_data(raw)
        clean.pop("vacancyRichText", None)  # уже в description
        if isinstance(clean.get("client"), dict):  # о компании храним только опознавательное
            clean["client"] = {k: clean["client"].get(k) for k in ("id", "title", "link", "url")}
        return clean

    async def health(self) -> SourceHealth:
        if not self.is_configured():
            return SourceHealth(
                self.name, ok=False, status="not_configured", detail="нет SUPERJOB_APP_KEY"
            )
        try:
            await self.client.get_json(API, {"count": 1}, headers=self._headers, use_cache=False)
        except Exception as exc:
            return SourceHealth(
                self.name, ok=False, status=getattr(exc, "kind", "error"), detail=str(exc)
            )
        return SourceHealth(self.name, ok=True, status="ok", latency_ms=self.client.last_latency_ms)
