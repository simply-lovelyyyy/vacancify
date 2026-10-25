"""Контракт источника вакансий.

Каждый источник — отдельный адаптер с методами `search`, `normalize`, `health`.
Ядро (сбор, API) работает только с этим интерфейсом, поэтому источники подключаются
и отключаются через sources.yaml без правки ядра.
"""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, ClassVar

from app.core.config import Settings
from app.core.http import PoliteClient
from app.domain.models import SearchCriteria, Vacancy
from app.sources.cities import CityDirectory

RawVacancy = dict[str, Any]

# Поля с персональными данными рекрутеров (телефоны, имена) — не сохраняем даже в raw
PERSONAL_DATA_KEYS = frozenset(
    {
        "contacts",
        "contact_list",
        "contact_person",
        "contact_email",
        "contact",
        "email",
        "phone",
        "phones",
        "fax",
        "faxes",
        "recruiterName",
        "recruiterUrl",
    }
)


class SourceStatus(StrEnum):
    ENABLED = "enabled"
    API_ONLY = "api_only"
    DISABLED = "disabled"


class SourceMode(StrEnum):
    API = "api"
    RSS = "rss"
    HTML = "html"


class RobotsPolicy(StrEnum):
    RESPECT = "respect"
    OFFICIAL_API_EXEMPT = "official_api_exempt"


@dataclass(frozen=True)
class SourceConfig:
    name: str
    status: SourceStatus
    mode: SourceMode
    timeout_s: float = 20
    min_interval_s: float = 1.0
    cache_ttl_s: int = 600
    max_results: int = 500
    robots: RobotsPolicy = RobotsPolicy.RESPECT
    requires: tuple[str, ...] = ()
    reason: str | None = None
    market: str | None = None  # страна, на которую выдан ключ (Jooble)


@dataclass(frozen=True)
class SourceHealth:
    source: str
    ok: bool
    status: str  # ok | error | timeout | blocked | not_configured | disabled
    latency_ms: int | None = None
    detail: str | None = None


class SkipRaw(Exception):
    """normalize() не может или не должен превращать эту запись в вакансию (архив, мусор)."""


class SkipSearch(Exception):
    """Источник не может выполнить этот поиск (например, не знает такой город). Не ошибка."""


@dataclass
class NormalizeStats:
    """Значения словарей источника, которые адаптер не смог сопоставить (для метрик и доработки)."""

    unknown_values: dict[str, set[str]] = field(default_factory=dict)

    def unknown(self, field_name: str, value: str) -> None:
        self.unknown_values.setdefault(field_name, set()).add(value)


class SourceAdapter(ABC):
    name: ClassVar[str]
    label: ClassVar[str]
    mode: ClassVar[SourceMode]

    def __init__(
        self,
        config: SourceConfig,
        client: PoliteClient,
        cities: CityDirectory,
        settings: Settings,
    ) -> None:
        self.config = config
        self.settings = settings
        self.client = client
        self.cities = cities
        self.stats = NormalizeStats()

    def is_configured(self) -> bool:
        """Есть ли всё нужное для работы (ключи и т. п.)."""
        return True

    @abstractmethod
    def search(self, criteria: SearchCriteria) -> AsyncIterator[RawVacancy]:
        """Сырые вакансии источника по критериям, не больше config.max_results.

        Фильтры, которые источник умеет, передаются ему; остальные применяются уже
        к нашей БД, поэтому выдача источника может быть шире критериев.
        """

    @abstractmethod
    def normalize(self, raw: RawVacancy) -> Vacancy:
        """Сырая запись → единая модель. Может бросить SkipRaw."""

    @abstractmethod
    async def health(self) -> SourceHealth: ...

    @staticmethod
    def strip_personal_data(raw: RawVacancy) -> RawVacancy:
        return {k: v for k, v in raw.items() if k not in PERSONAL_DATA_KEYS}
