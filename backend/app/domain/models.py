"""Доменные модели: то, что отдают адаптеры, и критерии поиска.

`Vacancy` — одно объявление одного источника после нормализации.
`MergedVacancy` (в БД и в API) — карточка, склеенная из нескольких `Vacancy`.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import (
    CityScope,
    Employment,
    Experience,
    SalaryPeriod,
    Schedule,
    Sort,
    WorkFormat,
)


class Vacancy(BaseModel):
    model_config = ConfigDict(frozen=True)

    source: str  # код источника: "hh", "trudvsem", ...
    external_id: str
    source_url: str

    title: str
    employer: str | None = None
    employer_inn: str | None = None  # Trudvsem отдаёт ИНН — сильный ключ для склейки
    employer_site: str | None = None

    city: str | None = None  # как пришло из источника
    city_slug: str | None = None  # если адаптер смог сопоставить со справочником
    address: str | None = None  # адрес рабочего места, если источник его даёт (для склейки)
    # Страна (ISO 3166-1 alpha-2), если известна даже без города: город мог не попасть
    # в справочник, но вакансия всё равно должна находиться в режиме «вся страна».
    country: str | None = None

    salary_from: int | None = None
    salary_to: int | None = None
    salary_currency: str | None = None  # ISO 4217 (RUB, USD, ...)
    salary_gross: bool | None = None
    salary_period: SalaryPeriod | None = None  # None = не указано, считаем «в месяц»

    experience: Experience | None = None
    schedule: frozenset[Schedule] = frozenset()
    work_format: frozenset[WorkFormat] = frozenset()
    employment: frozenset[Employment] = frozenset()

    description: str | None = None  # уже без HTML
    published_at: datetime
    is_company_site: bool = False
    relocation: bool = False  # предлагают переезд; если адаптер не знает — определит store

    raw: dict[str, Any] = Field(default_factory=dict, repr=False)


class SearchCriteria(BaseModel):
    """Все поля, кроме city, необязательны; пустое множество = фильтр не задан."""

    model_config = ConfigDict(frozen=True)

    city: str | CityScope
    country: str = "RU"
    q: str | None = None
    experience: frozenset[Experience] = frozenset()
    schedule: frozenset[Schedule] = frozenset()
    work_format: frozenset[WorkFormat] = frozenset()
    employment: frozenset[Employment] = frozenset()
    salary_from: int | None = None
    relocation: bool = False  # только вакансии с релокацией
    with_unknown_salary: bool = True
    published_within_days: int | None = None
    sort: Sort = Sort.FRESH
    page: int = 1
    per_page: int = 20
