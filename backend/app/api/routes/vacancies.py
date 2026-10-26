import math
import re
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.criteria import search_criteria
from app.api.errors import ApiError
from app.api.ratelimit import rate_limit
from app.api.schemas import (
    DegradedSource,
    SalaryStatsOut,
    SearchResponse,
    VacancyCard,
    VacancyDetail,
)
from app.db.models import MergedVacancy
from app.db.session import get_session
from app.domain.enums import CityScope
from app.domain.models import SearchCriteria
from app.jobs.queue import get_queue
from app.jobs.refresh import is_refreshing, refresh_key
from app.search.freshness import ensure_fresh
from app.search.query import UnknownCityError, search
from app.search.salary import SalaryStats, salary_midpoint, salary_stats
from app.sources.catalog import source_label
from app.sources.health import degraded_sources
from app.translate.service import TranslateError, Translation, get_or_translate

router = APIRouter(prefix="/api/vacancies", tags=["vacancies"])

Session = Annotated[AsyncSession, Depends(get_session)]


@router.get("", response_model=SearchResponse)
async def list_vacancies(
    session: Session, criteria: Annotated[SearchCriteria, Depends(search_criteria)]
) -> SearchResponse:
    try:
        result = await search(session, criteria)
    except UnknownCityError as exc:
        raise ApiError("unknown_city", f"Не знаем город «{exc.slug}»", field="city") from None

    # Отвечаем сразу из БД; если данные под эти критерии устарели — досбор в фоне.
    # Догрузка следующих страниц досбор не запускает.
    refreshing = await ensure_fresh(session, criteria, get_queue()) if criteria.page == 1 else False
    stats = await salary_stats(session, criteria)

    return SearchResponse(
        items=[_with_market(VacancyCard.from_db(m), m, stats) for m in result.items],
        total=result.total,
        page=criteria.page,
        per_page=criteria.per_page,
        pages=math.ceil(result.total / criteria.per_page) if result.total else 0,
        sort=criteria.sort,
        degraded_sources=[
            DegradedSource(source=s, label=source_label(s)) for s in await degraded_sources(session)
        ],
        salary_stats=_stats_out(stats),
        refreshing=refreshing,
    )


def _stats_out(stats: SalaryStats | None) -> SalaryStatsOut | None:
    return SalaryStatsOut(**vars(stats)) if stats else None


def _with_market[C: VacancyCard](card: C, m: MergedVacancy, stats: SalaryStats | None) -> C:
    if stats and not m.risk_flags:
        card.above_market = stats.is_above(salary_midpoint(m.salary_rub_from, m.salary_rub_to))
    return card


class RefreshStatus(BaseModel):
    refreshing: bool


@router.get("/refresh-status", response_model=RefreshStatus)
async def refresh_status(
    session: Session, criteria: Annotated[SearchCriteria, Depends(search_criteria)]
) -> RefreshStatus:
    """Идёт ли досбор под эти критерии. Лёгкий вызов для опроса с фронтенда:
    ничего не ставит в очередь и не засчитывает поиск в популярность."""
    return RefreshStatus(refreshing=await is_refreshing(session, refresh_key(criteria)))


@router.get("/{vacancy_id}", response_model=VacancyDetail)
async def get_vacancy(vacancy_id: int, session: Session) -> VacancyDetail:
    merged = await session.scalar(
        select(MergedVacancy).where(MergedVacancy.id == vacancy_id, MergedVacancy.is_active)
    )
    if merged is None:
        raise ApiError("not_found", "Вакансия не найдена — возможно, её уже закрыли", status=404)
    detail = VacancyDetail.from_db(merged)
    stats = await _similar_salaries(session, merged)
    detail.market = _stats_out(stats)
    return _with_market(detail, merged, stats)


_TRANSLATE_STATUS = {"not_configured": 503, "limit": 429, "busy": 503, "no_text": 422}


@router.post(
    "/{vacancy_id}/translate",
    response_model=Translation,
    dependencies=[Depends(rate_limit("translate", 20, 3600))],  # 20 в час с одного IP
)
async def translate_vacancy(vacancy_id: int, session: Session) -> Translation:
    """Перевод и выжимка на русском. Первый запрос по карточке ходит в Claude API,
    следующие отдаются из базы."""
    merged = await session.scalar(
        select(MergedVacancy).where(MergedVacancy.id == vacancy_id, MergedVacancy.is_active)
    )
    if merged is None:
        raise ApiError("not_found", "Вакансия не найдена — возможно, её уже закрыли", status=404)
    try:
        return await get_or_translate(session, merged)
    except TranslateError as exc:
        raise ApiError(exc.code, str(exc), status=_TRANSLATE_STATUS.get(exc.code, 502)) from None


async def _similar_salaries(session: AsyncSession, m: MergedVacancy) -> SalaryStats | None:
    """Зарплаты вакансий с похожим названием там же: в городе, иначе по стране.

    Полное название часто слишком узкое («Бариста в спешелти-кофейню»), поэтому если по нему
    мало данных — пробуем первые два слова, потом первое."""
    if m.city is not None:
        where: dict[str, object] = {"city": m.city.slug}
    elif m.country:
        where = {"city": CityScope.COUNTRY, "country": m.country}
    else:
        return None
    words = [w for w in re.findall(r"[\w+#-]+", m.title) if len(w) >= 3]
    for q in dict.fromkeys([m.title, " ".join(words[:2]), " ".join(words[:1])]):
        if q and (stats := await salary_stats(session, SearchCriteria(**where, q=q))):
            return stats
    return None
