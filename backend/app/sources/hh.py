"""hh.ru — официальный API (https://api.hh.ru/openapi/redoc).

Сверено с OpenAPI-спецификацией и /dictionaries (2026-10-15):
- обязателен User-Agent «App/1.0 (email)»;
- без токена поиск отвечает 403 «требуется капча» → работаем только с токеном приложения;
- глубина выдачи не больше 2000 (page * per_page), per_page ≤ 100;
- schedule / employment / salary в вакансии устарели → читаем work_format, employment_form,
  work_schedule_by_days, working_hours, salary_range; устаревшие поля — только как запасной вариант.
"""

import re
from collections.abc import AsyncIterator
from typing import ClassVar

from app.domain.enums import (
    CityScope,
    Employment,
    Experience,
    SalaryPeriod,
    Schedule,
    WorkFormat,
)
from app.domain.models import SearchCriteria, Vacancy
from app.sources.base import (
    RawVacancy,
    SkipRaw,
    SkipSearch,
    SourceAdapter,
    SourceHealth,
    SourceMode,
)
from app.sources.text import join_text, normalize_currency, parse_datetime, positive_int

API = "https://api.hh.ru"
RUSSIA_AREA_ID = "113"
MAX_DEPTH = 2000
PER_PAGE = 100

EXPERIENCE_FROM_HH = {
    "noExperience": Experience.NONE,
    "between1And3": Experience.Y1_3,
    "between3And6": Experience.Y3_6,
    "moreThan6": Experience.Y6_PLUS,
}
# «до 1 года» у hh отдельной категории нет — это «без опыта» (см. app/search/query.py)
EXPERIENCE_TO_HH = {
    Experience.NONE: "noExperience",
    Experience.LT_1: "noExperience",
    Experience.Y1_3: "between1And3",
    Experience.Y3_6: "between3And6",
    Experience.Y6_PLUS: "moreThan6",
}

WORK_FORMAT_FROM_HH = {
    "ON_SITE": WorkFormat.OFFICE,
    "REMOTE": WorkFormat.REMOTE,
    "HYBRID": WorkFormat.HYBRID,
    # FIELD_WORK («разъездной») — не офис и не вахта; в наших фильтрах аналога нет
}
WORK_FORMAT_TO_HH = {v: k for k, v in WORK_FORMAT_FROM_HH.items()}

EMPLOYMENT_FORM_TO_SCHEDULE = {
    "FULL": Schedule.FULL_DAY,
    "PART": Schedule.PART_TIME,
    "FLY_IN_FLY_OUT": Schedule.ROTATION,
    "SIDE_JOB": Schedule.SIDE_JOB,
    # PROJECT — проектная работа, графика не задаёт
}
SCHEDULE_TO_EMPLOYMENT_FORM = {v: k for k, v in EMPLOYMENT_FORM_TO_SCHEDULE.items()}

# Графики «N через M», кроме 5/2 и 6/1, — сменная работа
SHIFT_PATTERNS = {
    "FOUR_ON_FOUR_OFF",
    "FOUR_ON_THREE_OFF",
    "FOUR_ON_TWO_OFF",
    "THREE_ON_THREE_OFF",
    "THREE_ON_TWO_OFF",
    "TWO_ON_TWO_OFF",
    "TWO_ON_ONE_OFF",
    "ONE_ON_THREE_OFF",
    "ONE_ON_TWO_OFF",
}

# Устаревшее поле schedule — только если новых полей нет
LEGACY_SCHEDULE = {
    "fullDay": (Schedule.FULL_DAY, None),
    "shift": (Schedule.SHIFT, None),
    "flexible": (Schedule.FLEXIBLE, None),
    "remote": (None, WorkFormat.REMOTE),
    "flyInFlyOut": (Schedule.ROTATION, WorkFormat.ROTATION),
}

SALARY_MODE = {
    "MONTH": SalaryPeriod.MONTH,
    "SHIFT": SalaryPeriod.SHIFT,
    "HOUR": SalaryPeriod.HOUR,
    "FLY_IN_FLY_OUT": SalaryPeriod.ROTATION,
    "SERVICE": SalaryPeriod.SERVICE,
}

_HIGHLIGHT = re.compile(r"</?highlighttext>")


def _ids(items: object) -> list[str]:
    if not isinstance(items, list):
        return []
    return [str(i["id"]) for i in items if isinstance(i, dict) and "id" in i]


def _id(obj: object) -> str | None:
    return str(obj["id"]) if isinstance(obj, dict) and obj.get("id") is not None else None


def _hh_address(address: object) -> str | None:
    if not isinstance(address, dict):
        return None
    if address.get("raw"):
        return str(address["raw"])
    parts = [address.get(k) for k in ("city", "street", "building")]
    return ", ".join(str(p) for p in parts if p) or None


class HhAdapter(SourceAdapter):
    name: ClassVar[str] = "hh"
    label: ClassVar[str] = "hh.ru"
    mode: ClassVar[SourceMode] = SourceMode.API

    @property
    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.settings.hh_app_token}"}

    def is_configured(self) -> bool:
        return bool(self.settings.hh_app_token)

    def build_params(self, c: SearchCriteria) -> dict[str, str | list[str] | int | None]:
        params: dict[str, str | list[str] | int | None] = {
            "text": c.q,
            "order_by": "publication_time",
        }
        if c.city == CityScope.REMOTE:
            params["work_format"] = ["REMOTE"]
        elif c.city == CityScope.COUNTRY:
            if c.country != "RU":
                raise SkipSearch("hh: поддерживаем только Россию")
            params["area"] = RUSSIA_AREA_ID
        else:
            city = self.cities.get(c.city)
            area = city.external_ids.get(self.name) if city else None
            if not area:
                raise SkipSearch(f"hh: нет кода города {c.city} — запусти sync_city_codes")
            params["area"] = area

        if c.experience:
            params["experience"] = sorted({EXPERIENCE_TO_HH[e] for e in c.experience})

        # Внутри группы фильтры объединяются через OR, а hh ANDит разные параметры.
        # Поэтому группу передаём источнику, только если ВСЕ её значения выражаются одним
        # параметром hh; иначе собираем шире и фильтруем уже у себя.
        if (
            c.work_format
            and c.city != CityScope.REMOTE
            and c.work_format <= WORK_FORMAT_TO_HH.keys()
        ):
            params["work_format"] = sorted(WORK_FORMAT_TO_HH[w] for w in c.work_format)
        if c.schedule and c.schedule <= SCHEDULE_TO_EMPLOYMENT_FORM.keys():
            params["employment_form"] = sorted(SCHEDULE_TO_EMPLOYMENT_FORM[s] for s in c.schedule)

        if c.published_within_days:
            params["period"] = c.published_within_days
        return params

    async def search(self, criteria: SearchCriteria) -> AsyncIterator[RawVacancy]:
        params = self.build_params(criteria)
        limit = min(self.config.max_results, MAX_DEPTH)
        fetched = 0
        page = 0
        while fetched < limit and (page + 1) * PER_PAGE <= MAX_DEPTH:
            data = await self.client.get_json(
                f"{API}/vacancies",
                {**params, "page": page, "per_page": PER_PAGE},
                headers=self._auth,
            )
            items = data.get("items") or []
            for item in items:
                yield item
                fetched += 1
                if fetched >= limit:
                    return
            page += 1
            if not items or page >= int(data.get("pages") or 0):
                return

    def normalize(self, raw: RawVacancy) -> Vacancy:
        if raw.get("archived") or not raw.get("id") or not raw.get("name"):
            raise SkipRaw("archived or empty")

        area = raw.get("area") or {}
        city = self.cities.by_external(self.name, area.get("id")) or self.cities.by_name(
            area.get("name")
        )

        schedule: set[Schedule] = set()
        work_format: set[WorkFormat] = set()
        employment: set[Employment] = set()

        for wf in _ids(raw.get("work_format")):
            if mapped := WORK_FORMAT_FROM_HH.get(wf):
                work_format.add(mapped)
            elif wf != "FIELD_WORK":
                self.stats.unknown("work_format", wf)

        if form := _id(raw.get("employment_form")):
            if mapped_schedule := EMPLOYMENT_FORM_TO_SCHEDULE.get(form):
                schedule.add(mapped_schedule)
            elif form != "PROJECT":
                self.stats.unknown("employment_form", form)

        days = set(_ids(raw.get("work_schedule_by_days")))
        if days & SHIFT_PATTERNS:
            schedule.add(Schedule.SHIFT)
        if "FLEXIBLE" in days or "FLEXIBLE" in _ids(raw.get("working_hours")):
            schedule.add(Schedule.FLEXIBLE)

        if raw.get("fly_in_fly_out_duration") or Schedule.ROTATION in schedule:
            schedule.add(Schedule.ROTATION)
            work_format.add(WorkFormat.ROTATION)

        if not schedule and not work_format and (legacy := _id(raw.get("schedule"))):
            legacy_schedule, legacy_format = LEGACY_SCHEDULE.get(legacy, (None, None))
            if legacy_schedule:
                schedule.add(legacy_schedule)
            if legacy_format:
                work_format.add(legacy_format)

        if raw.get("accept_labor_contract"):
            employment.add(Employment.LABOR)
        if raw.get("civil_law_contracts"):
            employment.add(Employment.GPH)
        if raw.get("internship") or _id(raw.get("employment")) == "probation":
            employment.add(Employment.INTERNSHIP)

        salary = raw.get("salary_range") or raw.get("salary") or {}
        mode = _id(salary.get("mode"))

        snippet = raw.get("snippet") or {}
        description = join_text(
            _HIGHLIGHT.sub("", snippet.get("responsibility") or ""),
            _HIGHLIGHT.sub("", snippet.get("requirement") or ""),
        )

        published = parse_datetime(raw.get("published_at")) or parse_datetime(raw.get("created_at"))
        if published is None:
            raise SkipRaw("no published_at")

        employer = raw.get("employer") or {}
        experience = _id(raw.get("experience"))
        return Vacancy(
            source=self.name,
            external_id=str(raw["id"]),
            source_url=raw.get("alternate_url") or f"https://hh.ru/vacancy/{raw['id']}",
            title=str(raw["name"]).strip(),
            employer=employer.get("name"),
            city=area.get("name"),
            address=_hh_address(raw.get("address")),
            city_slug=city.slug if city else None,
            country=city.country if city else None,  # TODO: страна для городов вне справочника
            salary_from=positive_int(salary.get("from")),
            salary_to=positive_int(salary.get("to")),
            salary_currency=normalize_currency(salary.get("currency")),
            salary_gross=salary.get("gross"),
            salary_period=SALARY_MODE.get(mode) if mode else None,
            experience=EXPERIENCE_FROM_HH.get(experience) if experience else None,
            schedule=frozenset(schedule),
            work_format=frozenset(work_format),
            employment=frozenset(employment),
            description=description,
            published_at=published,
            raw=self.strip_personal_data(raw),
        )

    async def health(self) -> SourceHealth:
        if not self.is_configured():
            return SourceHealth(
                self.name, ok=False, status="not_configured", detail="нет HH_APP_TOKEN"
            )
        try:
            await self.client.get_json(
                f"{API}/vacancies", {"per_page": 1}, headers=self._auth, use_cache=False
            )
        except Exception as exc:
            return SourceHealth(
                self.name, ok=False, status=getattr(exc, "kind", "error"), detail=str(exc)
            )
        return SourceHealth(self.name, ok=True, status="ok", latency_ms=self.client.last_latency_ms)
