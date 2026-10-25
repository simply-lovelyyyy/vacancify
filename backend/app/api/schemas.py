from datetime import datetime

from pydantic import BaseModel, Field

from app.db.models import City, MergedVacancy
from app.domain.enums import Employment, Experience, Schedule, Sort, WorkFormat
from app.sources.catalog import source_label


class CityOut(BaseModel):
    slug: str
    name: str
    region: str | None
    country: str

    @classmethod
    def from_db(cls, city: City) -> "CityOut":
        return cls(slug=city.slug, name=city.name, region=city.region, country=city.country)


class SalaryOut(BaseModel):
    from_: int | None = Field(serialization_alias="from")
    to: int | None
    currency: str | None
    gross: bool | None
    period: str | None  # month | year | hour | shift | rotation | service; None — не указан


class SourceLinkOut(BaseModel):
    source: str
    label: str
    url: str
    published_at: datetime
    is_company_site: bool


class SalaryStatsOut(BaseModel):
    """Зарплаты по рынку, ₽ в месяц (середина вилки; см. app/search/salary.py)."""

    count: int
    p25: int
    median: int
    p75: int


class VacancyCard(BaseModel):
    id: int
    title: str
    employer: str | None
    city: CityOut | None
    salary: SalaryOut | None  # None = зарплата не указана (в UI — пометка, не скрываем)
    experience: Experience | None
    schedule: list[Schedule]
    work_format: list[WorkFormat]
    employment: list[Employment]
    snippet: str | None
    published_at: datetime
    has_company_site: bool
    relocation: bool  # предлагают переезд / визовую поддержку (определено по тексту)
    # признаки мошенничества: prepayment, drop_scheme, personal_data, easy_money, crypto,
    # messenger_only, too_good (app/quality/scam.py); пусто — всё в порядке
    risk_flags: list[str]
    above_market: bool = False  # зарплата выше верхнего квартиля по тем же критериям
    sources: list[SourceLinkOut]

    @classmethod
    def from_db(cls, m: MergedVacancy) -> "VacancyCard":
        return cls(**_card_fields(m))


class VacancyDetail(VacancyCard):
    description: str | None
    # зарплаты похожих вакансий (по названию) в том же городе или стране
    market: SalaryStatsOut | None = None

    @classmethod
    def from_db(cls, m: MergedVacancy) -> "VacancyDetail":
        return cls(**_card_fields(m), description=m.description)


def _card_fields(m: MergedVacancy) -> dict[str, object]:
    has_salary = m.salary_from is not None or m.salary_to is not None
    return {
        "id": m.id,
        "title": m.title,
        "employer": m.employer_name,
        "city": CityOut.from_db(m.city) if m.city else None,
        "salary": SalaryOut(
            from_=m.salary_from,
            to=m.salary_to,
            currency=m.salary_currency,
            gross=m.salary_gross,
            period=m.salary_period,
        )
        if has_salary
        else None,
        "experience": m.experience,
        "schedule": m.schedule,
        "work_format": m.work_format,
        "employment": m.employment,
        "snippet": m.snippet,
        "published_at": m.published_at,
        "has_company_site": m.has_company_site,
        "relocation": m.relocation,
        "risk_flags": m.risk_flags,
        "sources": [
            SourceLinkOut(
                source=p.source,
                label=source_label(p.source),
                url=p.source_url,
                published_at=p.published_at,
                is_company_site=p.is_company_site,
            )
            for p in m.postings
            if p.is_active
        ],
    }


class DegradedSource(BaseModel):
    source: str
    label: str


class SearchResponse(BaseModel):
    items: list[VacancyCard]
    total: int
    page: int
    per_page: int
    pages: int
    sort: Sort
    degraded_sources: list[DegradedSource]
    salary_stats: SalaryStatsOut | None  # None — мало вакансий с зарплатой (< MIN_SAMPLE)
    refreshing: bool  # идёт фоновый досбор под эти критерии (этап 6)


class ErrorOut(BaseModel):
    code: str
    field: str | None = None
    message: str
