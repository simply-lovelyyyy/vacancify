import math
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.criteria import search_criteria
from app.api.errors import ApiError
from app.api.schemas import DegradedSource, SearchResponse, VacancyCard, VacancyDetail
from app.db.models import MergedVacancy
from app.db.session import get_session
from app.domain.models import SearchCriteria
from app.search.query import UnknownCityError, search
from app.sources.catalog import source_label
from app.sources.health import degraded_sources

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

    return SearchResponse(
        items=[VacancyCard.from_db(m) for m in result.items],
        total=result.total,
        page=criteria.page,
        per_page=criteria.per_page,
        pages=math.ceil(result.total / criteria.per_page) if result.total else 0,
        sort=criteria.sort,
        degraded_sources=[
            DegradedSource(source=s, label=source_label(s)) for s in await degraded_sources(session)
        ],
        refreshing=False,
    )


@router.get("/{vacancy_id}", response_model=VacancyDetail)
async def get_vacancy(vacancy_id: int, session: Session) -> VacancyDetail:
    merged = await session.scalar(
        select(MergedVacancy).where(MergedVacancy.id == vacancy_id, MergedVacancy.is_active)
    )
    if merged is None:
        raise ApiError("not_found", "Вакансия не найдена — возможно, её уже закрыли", status=404)
    return VacancyDetail.from_db(merged)
