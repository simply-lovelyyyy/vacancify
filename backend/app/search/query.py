"""Сборка поискового запроса по SearchCriteria.

Правила:
- между группами фильтров — AND, внутри мультивыбора — OR;
- незаданный фильтр (None / пустое множество) не добавляет условий;
- без q и без фильтров — свежие вакансии города.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, Select, and_, func, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.db.models import FTS_CONFIG, City, MergedVacancy
from app.domain.enums import CityScope, Experience, Sort, WorkFormat
from app.domain.models import SearchCriteria


class UnknownCityError(LookupError):
    def __init__(self, slug: str) -> None:
        super().__init__(slug)
        self.slug = slug


@dataclass(frozen=True)
class SearchPage:
    items: list[MergedVacancy]
    total: int


def _array_overlaps(
    column: InstrumentedAttribute[list[str]], values: frozenset[str]
) -> ColumnElement[bool]:
    return column.overlap(sorted(values))  # type: ignore[no-any-return]


async def _city_condition(
    session: AsyncSession, criteria: SearchCriteria
) -> ColumnElement[bool] | None:
    remote = MergedVacancy.work_format.contains([WorkFormat.REMOTE.value])

    if criteria.city == CityScope.REMOTE:
        return remote

    if criteria.city == CityScope.COUNTRY:
        in_country = or_(
            MergedVacancy.country == criteria.country,
            MergedVacancy.city_id.in_(select(City.id).where(City.country == criteria.country)),
        )
        return or_(in_country, remote) if WorkFormat.REMOTE in criteria.work_format else in_country

    city_id = await session.scalar(select(City.id).where(City.slug == criteria.city))
    if city_id is None:
        raise UnknownCityError(criteria.city)
    in_city = MergedVacancy.city_id == city_id
    # «Удалёнка» в конкретном городе: показываем и удалённые вакансии из других городов —
    # иначе чип «Удалёнка» в небольшом городе почти всегда даёт пустой список.
    return or_(in_city, remote) if WorkFormat.REMOTE in criteria.work_format else in_city


def _ts_query(q: str) -> ColumnElement[object]:
    # websearch_to_tsquery безопасно разбирает любой пользовательский ввод (кавычки, минусы, OR)
    config: ColumnElement[str] = literal_column(f"'{FTS_CONFIG}'::regconfig")
    return func.websearch_to_tsquery(config, q)


def _salary_sort_key() -> ColumnElement[int | None]:
    return func.coalesce(MergedVacancy.salary_rub_from, MergedVacancy.salary_rub_to)


async def build_query(session: AsyncSession, criteria: SearchCriteria) -> Select[MergedVacancy]:
    conditions: list[ColumnElement[bool]] = [MergedVacancy.is_active.is_(True)]

    city_cond = await _city_condition(session, criteria)
    if city_cond is not None:
        conditions.append(city_cond)

    q = (criteria.q or "").strip()
    if q:
        conditions.append(MergedVacancy.search_tsv.op("@@")(_ts_query(q)))

    if criteria.experience:
        experience = set(criteria.experience)
        # «Требуется до 1 года» — это и вакансии «без опыта»: ни hh, ни «Работа России»
        # не выделяют отдельную категорию «до года», так что без этого фильтр был бы пустым.
        if Experience.LT_1 in experience:
            experience.add(Experience.NONE)
        conditions.append(MergedVacancy.experience.in_(sorted(experience)))
    if criteria.schedule:
        conditions.append(_array_overlaps(MergedVacancy.schedule, criteria.schedule))
    if criteria.work_format:
        conditions.append(_array_overlaps(MergedVacancy.work_format, criteria.work_format))
    if criteria.employment:
        conditions.append(_array_overlaps(MergedVacancy.employment, criteria.employment))

    if criteria.relocation:
        conditions.append(MergedVacancy.relocation.is_(True))

    if criteria.salary_from is not None:
        upper = func.coalesce(MergedVacancy.salary_rub_to, MergedVacancy.salary_rub_from)
        matches = upper >= criteria.salary_from
        if criteria.with_unknown_salary:
            unknown = and_(
                MergedVacancy.salary_rub_from.is_(None), MergedVacancy.salary_rub_to.is_(None)
            )
            matches = or_(matches, unknown)
        conditions.append(matches)

    if criteria.published_within_days:
        since = datetime.now(UTC) - timedelta(days=criteria.published_within_days)
        conditions.append(MergedVacancy.published_at >= since)

    stmt = select(MergedVacancy).where(*conditions)

    sort = criteria.sort
    if sort == Sort.RELEVANCE and not q:
        sort = Sort.FRESH
    match sort:
        case Sort.RELEVANCE:
            rank = func.ts_rank_cd(MergedVacancy.search_tsv, _ts_query(q))
            stmt = stmt.order_by(rank.desc(), MergedVacancy.published_at.desc())
        case Sort.SALARY:
            stmt = stmt.order_by(
                _salary_sort_key().desc().nulls_last(), MergedVacancy.published_at.desc()
            )
        case _:
            stmt = stmt.order_by(MergedVacancy.published_at.desc())
    return stmt.order_by(MergedVacancy.id.desc())


async def search(session: AsyncSession, criteria: SearchCriteria) -> SearchPage:
    stmt = await build_query(session, criteria)
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    offset = (criteria.page - 1) * criteria.per_page
    rows = await session.scalars(stmt.limit(criteria.per_page).offset(offset))
    return SearchPage(items=list(rows.unique()), total=total or 0)
