"""Сохранение нормализованных вакансий в БД и склейка их в карточки (app/dedup)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Employer
from app.db.models import Vacancy as VacancyRow
from app.dedup.matcher import MatchConfig
from app.dedup.normalize import fingerprint, normalize_employer
from app.dedup.service import Deduplicator
from app.domain.models import Vacancy
from app.ingest.currency import to_rub_monthly
from app.quality.scam import detect_risk_flags
from app.sources.cities import CityDirectory
from app.sources.text import detect_relocation


@dataclass
class SaveResult:
    inserted: int = 0
    updated: int = 0


class VacancyStore:
    def __init__(
        self, session: AsyncSession, cities: CityDirectory, match: MatchConfig | None = None
    ) -> None:
        self.session = session
        self.cities = cities
        self.dedup = Deduplicator(session, match)
        self._employer_ids: dict[str, int] = {}

    async def save(self, vacancies: Sequence[Vacancy]) -> SaveResult:
        result = SaveResult()
        for vacancy in vacancies:
            row_id, merged_id, inserted = await self._upsert_vacancy(vacancy)
            await self._attach_merged(row_id, merged_id)
            if inserted:
                result.inserted += 1
            else:
                result.updated += 1
        await self.session.commit()
        return result

    async def _employer_id(self, v: Vacancy) -> int | None:
        normalized = normalize_employer(v.employer)
        if not normalized:
            return None
        cache_key = v.employer_inn or normalized
        if cache_key in self._employer_ids:
            return self._employer_ids[cache_key]

        employer = None
        if v.employer_inn:
            employer = await self.session.scalar(
                select(Employer).where(Employer.inn == v.employer_inn)
            )
        if employer is None:
            employer = await self.session.scalar(
                select(Employer)
                .where(Employer.normalized_name == normalized)
                .order_by(Employer.inn.is_(None))  # сначала с ИНН — он надёжнее
                .limit(1)
            )
            if (
                employer is not None
                and v.employer_inn
                and employer.inn not in (None, v.employer_inn)
            ):
                employer = None  # одинаковое имя, разные ИНН — разные компании
        if employer is None:
            employer = Employer(
                name=v.employer or normalized,
                normalized_name=normalized,
                aliases=[],
                inn=v.employer_inn,
                site_url=v.employer_site,
            )
            self.session.add(employer)
            await self.session.flush()
        else:
            if v.employer_inn and not employer.inn:
                employer.inn = v.employer_inn
            if v.employer and v.employer != employer.name and v.employer not in employer.aliases:
                employer.aliases = [*employer.aliases, v.employer]
            if v.employer_site and not employer.site_url:
                employer.site_url = v.employer_site
        self._employer_ids[cache_key] = employer.id
        return employer.id

    async def _upsert_vacancy(self, v: Vacancy) -> tuple[int, int | None, bool]:
        city = self.cities.get(v.city_slug) if v.city_slug else None
        salary_rub_from = to_rub_monthly(v.salary_from, v.salary_currency, v.salary_period)
        salary_rub_to = to_rub_monthly(v.salary_to, v.salary_currency, v.salary_period)
        experience = v.experience.value if v.experience else None
        values = {
            "source": v.source,
            "external_id": v.external_id,
            "source_url": v.source_url,
            "title": v.title[:512],
            "employer_id": await self._employer_id(v),
            "employer_name": (v.employer or "")[:512] or None,
            "employer_inn": v.employer_inn,
            "city_id": city.id if city else None,
            "city_raw": (v.city or "")[:256] or None,
            "address": (v.address or "")[:512] or None,
            "country": city.country if city else v.country,
            "description": v.description,
            "published_at": v.published_at,
            "is_company_site": v.is_company_site,
            "is_active": True,
            "fingerprint": fingerprint(v.employer, v.title, v.city_slug)[:1024],
            "raw": v.raw,
            "salary_from": v.salary_from,
            "salary_to": v.salary_to,
            "salary_currency": v.salary_currency,
            "salary_gross": v.salary_gross,
            "salary_period": v.salary_period.value if v.salary_period else None,
            "salary_rub_from": salary_rub_from,
            "salary_rub_to": salary_rub_to,
            "experience": experience,
            "relocation": v.relocation or detect_relocation(v.title, v.description),
            "risk_flags": detect_risk_flags(
                v.title,
                v.description,
                salary_rub_floor=salary_rub_from or salary_rub_to,
                experience=experience,
            ),
            "schedule": sorted(s.value for s in v.schedule),
            "work_format": sorted(w.value for w in v.work_format),
            "employment": sorted(e.value for e in v.employment),
        }
        insert_stmt = insert(VacancyRow).values(**values)
        update: dict[str, Any] = {
            k: insert_stmt.excluded[k] for k in values if k not in ("source", "external_id")
        }
        update["fetched_at"] = func.now()
        update["updated_at"] = func.now()
        stmt: Any = insert_stmt.on_conflict_do_update(
            constraint="uq_vacancy_source_ext", set_=update
        ).returning(
            VacancyRow.id,
            VacancyRow.merged_id,
            # xmax = 0 у строки, которую вставили, а не обновили (особенность Postgres)
            literal_column("xmax = 0").label("inserted"),
        )
        row = (await self.session.execute(stmt)).one()
        return row.id, row.merged_id, bool(row.inserted)

    async def _attach_merged(self, vacancy_id: int, merged_id: int | None) -> None:
        posting = await self.session.get(VacancyRow, vacancy_id, populate_existing=True)
        assert posting is not None
        await self.dedup.assign(posting)
