from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import CityOut
from app.core.config import get_settings
from app.db.models import City, MergedVacancy
from app.db.session import get_session
from app.dedup.normalize import normalize_title

router = APIRouter(prefix="/api", tags=["meta"])

Session = Annotated[AsyncSession, Depends(get_session)]


class Features(BaseModel):
    """Что включено на этом сервере — фронтенд прячет кнопки выключенных функций."""

    telegram: bool  # подписки в Telegram (нужны TELEGRAM_BOT_TOKEN и TELEGRAM_BOT_USERNAME)
    translate: bool  # перевод и выжимка вакансий (нужен ANTHROPIC_API_KEY)


@router.get("/features", response_model=Features)
async def features() -> Features:
    settings = get_settings()
    return Features(telegram=settings.telegram_enabled, translate=settings.translate_enabled)


@router.get("/health")
async def health(session: Session) -> dict[str, str]:
    await session.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/cities", response_model=list[CityOut])
async def cities(
    session: Session,
    q: str | None = Query(None, description="Начало названия города"),
    limit: int = Query(20, ge=1, le=100),
) -> list[CityOut]:
    # Сначала Россия, затем зарубежные города; внутри — по населению
    stmt = (
        select(City)
        .order_by((City.country != "RU"), City.population.desc().nulls_last(), City.name)
        .limit(limit)
    )
    if q and q.strip():
        needle = q.strip()
        stmt = stmt.where(
            or_(
                City.name.istartswith(needle, autoescape=True),
                City.name_en.istartswith(needle, autoescape=True),
            )
        )
    return [CityOut.from_db(c) for c in await session.scalars(stmt)]


@router.get("/suggest", response_model=list[str])
async def suggest(
    session: Session,
    q: str = Query("", description="Начало профессии"),
    limit: int = Query(8, ge=1, le=20),
) -> list[str]:
    """Подсказки «Кем хочешь работать?»: частые названия вакансий, где слово начинается с q."""
    needle = normalize_title(q)
    if len(needle) < 2:
        return []
    starts_word = or_(
        MergedVacancy.normalized_title.startswith(needle, autoescape=True),
        MergedVacancy.normalized_title.contains(f" {needle}", autoescape=True),
    )
    stmt = (
        select(func.min(MergedVacancy.title))
        .where(MergedVacancy.is_active, starts_word)
        .group_by(MergedVacancy.normalized_title)
        .order_by(func.count().desc(), func.min(MergedVacancy.title))
        .limit(limit)
    )
    return list(await session.scalars(stmt))
