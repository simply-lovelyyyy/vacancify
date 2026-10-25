from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import City, MergedVacancy, Vacancy
from app.dedup.normalize import normalize_title

_ids = count(1)
NOW = datetime.now(UTC)


async def add_city(session: AsyncSession, slug: str, name: str, country: str = "RU") -> City:
    city = City(slug=slug, name=name, country=country, external_ids={})
    session.add(city)
    await session.flush()
    return city


async def add_merged(
    session: AsyncSession,
    title: str,
    *,
    city: City | None,
    employer: str | None = "ООО Ромашка",
    description: str | None = None,
    salary: tuple[int | None, int | None] | None = None,
    experience: str | None = None,
    schedule: list[str] | None = None,
    work_format: list[str] | None = None,
    employment: list[str] | None = None,
    age_days: float = 0,
    sources: list[str] | None = None,
    is_active: bool = True,
    risk_flags: list[str] | None = None,
) -> MergedVacancy:
    published = NOW - timedelta(days=age_days)
    salary_from, salary_to = salary or (None, None)
    common: dict[str, Any] = {
        "title": title,
        "employer_name": employer,
        "city_id": city.id if city else None,
        "description": description,
        "published_at": published,
        "salary_from": salary_from,
        "salary_to": salary_to,
        "salary_currency": "RUB" if salary else None,
        "salary_rub_from": salary_from,
        "salary_rub_to": salary_to,
        "experience": experience,
        "schedule": schedule or [],
        "work_format": work_format or [],
        "employment": employment or [],
        "risk_flags": risk_flags or [],
    }
    merged = MergedVacancy(
        normalized_title=normalize_title(title),
        snippet=(description or "")[:200] or None,
        is_active=is_active,
        has_company_site="company_site" in (sources or []),
        source_count=len(sources or ["hh"]),
        **common,
    )
    session.add(merged)
    await session.flush()
    for source in sources or ["hh"]:
        ext = next(_ids)
        session.add(
            Vacancy(
                source=source,
                external_id=str(ext),
                source_url=f"https://example.test/{source}/{ext}",
                merged_id=merged.id,
                is_company_site=source == "company_site",
                raw={},
                **common,
            )
        )
    await session.flush()
    return merged
