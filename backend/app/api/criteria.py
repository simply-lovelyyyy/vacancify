"""Разбор query-параметров поиска.

Терпимы к форме: пустые значения игнорируются, мультивыбор принимается как
`schedule=a&schedule=b`, `schedule[]=a` и `schedule=a,b`. Ошибкой считается только
то, что мы точно не можем понять (неизвестное значение фильтра, «зарплата» не числом).
"""

from enum import StrEnum

from fastapi import Query, Request

from app.api.errors import ApiError
from app.core.config import get_settings
from app.domain.enums import CityScope, Employment, Experience, Schedule, Sort, WorkFormat
from app.domain.models import SearchCriteria

MAX_PUBLISHED_WITHIN_DAYS = 90


def _raw_multi(request: Request, name: str) -> list[str]:
    raw = request.query_params.getlist(name) + request.query_params.getlist(f"{name}[]")
    return [part.strip() for value in raw for part in value.split(",") if part.strip()]


def _enum_set[E: StrEnum](request: Request, name: str, enum: type[E]) -> frozenset[E]:
    result: set[E] = set()
    for value in _raw_multi(request, name):
        try:
            result.add(enum(value))
        except ValueError:
            allowed = ", ".join(e.value for e in enum)
            raise ApiError(
                "invalid_param", f"Не знаем значение «{value}». Можно: {allowed}", field=name
            ) from None
    return frozenset(result)


def _int_or_none(value: str | None, name: str, *, minimum: int = 1) -> int | None:
    if value is None or not value.strip():
        return None
    try:
        number = int(value.strip().replace(" ", ""))
    except ValueError:
        raise ApiError("invalid_param", "Здесь нужно число", field=name) from None
    return number if number >= minimum else None


def _bool(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() not in {"0", "false", "no", "off"}


def search_criteria(
    request: Request,
    city: str | None = Query(
        None, description="slug города, `all` — вся страна, `remote` — удалённо отовсюду"
    ),
    q: str | None = Query(None, description="Профессия или ключевые слова"),
    experience: list[str] = Query([], description="none | lt1 | 1-3 | 3-6 | 6+ (можно несколько)"),
    schedule: list[str] = Query(
        [], description="full_day | shift | flexible | part_time | rotation | side_job"
    ),
    work_format: list[str] = Query([], description="office | remote | hybrid | rotation"),
    employment: list[str] = Query([], description="labor | gph | internship"),
    salary_from: str | None = Query(None, description="Зарплата от, ₽"),
    relocation: str | None = Query(None, description="Только с релокацией (true/false)"),
    with_unknown_salary: str | None = Query(
        None, description="Показывать вакансии без зарплаты (по умолчанию да)"
    ),
    published_within: str | None = Query(None, description="Опубликовано за последние N дней"),
    country: str | None = Query(None, description="Для city=all, ISO-код, по умолчанию RU"),
    sort: str | None = Query(None, description="fresh | salary | relevance"),
    page: str | None = Query(None),
    per_page: str | None = Query(None),
) -> SearchCriteria:
    settings = get_settings()

    city_value = (city or "").strip().lower()
    if not city_value:
        raise ApiError(
            "city_required", "Выбери город — или «вся страна» / «удалённо»", field="city"
        )
    city_param: str | CityScope = (
        CityScope(city_value) if city_value in set(CityScope) else city_value
    )

    sort_value = (sort or "").strip()
    try:
        sort_param = Sort(sort_value) if sort_value else Sort.FRESH
    except ValueError:
        raise ApiError(
            "invalid_param", "Сортировка: fresh, salary или relevance", field="sort"
        ) from None

    within = _int_or_none(published_within, "published_within")
    if within is not None:
        within = min(within, MAX_PUBLISHED_WITHIN_DAYS)

    size = _int_or_none(per_page, "per_page") or settings.page_size_default

    return SearchCriteria(
        city=city_param,
        country=(country or "RU").strip().upper() or "RU",
        q=(q or "").strip() or None,
        experience=_enum_set(request, "experience", Experience),
        schedule=_enum_set(request, "schedule", Schedule),
        work_format=_enum_set(request, "work_format", WorkFormat),
        employment=_enum_set(request, "employment", Employment),
        salary_from=_int_or_none(salary_from, "salary_from"),
        relocation=_bool(relocation, default=False),
        with_unknown_salary=_bool(with_unknown_salary, default=True),
        published_within_days=within,
        sort=sort_param,
        page=_int_or_none(page, "page") or 1,
        per_page=min(size, settings.page_size_max),
    )
