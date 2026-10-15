"""Словари фильтров. Значения — стабильные коды API и БД; подписи живут во фронтенде (i18n)."""

from enum import StrEnum


class Experience(StrEnum):
    NONE = "none"  # без опыта
    LT_1 = "lt1"  # до 1 года
    Y1_3 = "1-3"
    Y3_6 = "3-6"
    Y6_PLUS = "6+"


class Schedule(StrEnum):
    FULL_DAY = "full_day"
    SHIFT = "shift"
    FLEXIBLE = "flexible"
    PART_TIME = "part_time"
    ROTATION = "rotation"  # вахта
    SIDE_JOB = "side_job"  # подработка


class WorkFormat(StrEnum):
    OFFICE = "office"
    REMOTE = "remote"
    HYBRID = "hybrid"
    ROTATION = "rotation"  # вахта как формат (выездная работа)


class Employment(StrEnum):
    LABOR = "labor"  # трудовой договор (ТК)
    GPH = "gph"  # договор ГПХ / самозанятость
    INTERNSHIP = "internship"


class SalaryPeriod(StrEnum):
    MONTH = "month"
    YEAR = "year"  # так публикуют зарубежные площадки (RemoteOK, Greenhouse)
    SHIFT = "shift"
    HOUR = "hour"
    ROTATION = "rotation"  # за вахту
    SERVICE = "service"  # за услугу / проект


class Sort(StrEnum):
    FRESH = "fresh"
    SALARY = "salary"
    RELEVANCE = "relevance"


class CityScope(StrEnum):
    """Специальные значения параметра city помимо slug конкретного города."""

    COUNTRY = "all"  # вся страна
    REMOTE = "remote"  # удалённо из любой точки
