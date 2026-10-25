"""Зарплаты по рынку: квартили зарплат под те же критерии, что и выдача.

Считаем по середине вилки в рублях в месяц (salary_rub_*). Не учитываем:
- фильтр «зарплата от» — иначе «рынок» подстраивался бы под сам фильтр;
- подозрительные объявления (risk_flags) — обещания «от 300 тысяч без опыта» тянут вверх;
- часовые и сменные ставки — для них salary_rub_* не заполнены (см. ingest/currency.py).
"""

from dataclasses import dataclass

from sqlalchemy import Float, func, literal, select, type_coerce
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MergedVacancy
from app.domain.enums import Sort
from app.domain.models import SearchCriteria
from app.search.query import build_query

MIN_SAMPLE = 8  # меньше — медиана случайна, не показываем


@dataclass(frozen=True)
class SalaryStats:
    count: int  # сколько вакансий с зарплатой учтено
    p25: int
    median: int
    p75: int

    def is_above(self, salary_rub: int | None) -> bool:
        """Заметно выше рынка: выше верхнего квартиля и хотя бы на 20 % выше медианы
        (у «продавцов-кассиров» в Казани все три квартиля — 60 000, и 60 001 — не «выше рынка»)."""
        return salary_rub is not None and salary_rub > max(self.p75, self.median * 1.2)


def salary_midpoint(rub_from: int | None, rub_to: int | None) -> int | None:
    if rub_from is None and rub_to is None:
        return None
    lo = rub_from if rub_from is not None else rub_to
    hi = rub_to if rub_to is not None else rub_from
    assert lo is not None and hi is not None
    return (lo + hi) // 2


async def salary_stats(session: AsyncSession, criteria: SearchCriteria) -> SalaryStats | None:
    base = criteria.model_copy(update={"salary_from": None, "sort": Sort.FRESH})
    lo = func.coalesce(MergedVacancy.salary_rub_from, MergedVacancy.salary_rub_to)
    hi = func.coalesce(MergedVacancy.salary_rub_to, MergedVacancy.salary_rub_from)
    stmt = (await build_query(session, base)).order_by(None)
    sub = (
        stmt.with_only_columns(((lo + hi) / 2).label("mid"))
        .where(lo.is_not(None), MergedVacancy.risk_flags == [])
        .subquery()
    )
    fractions = literal([0.25, 0.5, 0.75], ARRAY(Float))
    # percentile_cont(массив долей) возвращает массив — без этого SQLAlchemy ждёт одно число
    quartiles = type_coerce(func.percentile_cont(fractions).within_group(sub.c.mid), ARRAY(Float))
    row = (await session.execute(select(func.count(), quartiles).select_from(sub))).one()
    count, values = row[0], row[1]
    if count < MIN_SAMPLE or not values:
        return None
    p25, median, p75 = (round(v) for v in values)
    return SalaryStats(count=count, p25=p25, median=median, p75=p75)
