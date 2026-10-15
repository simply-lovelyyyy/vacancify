"""Досбор вакансий из источников — общая логика для очереди arq и для режима без Redis.

Поиск пользователя всегда отвечает из нашей БД. Если данных под его критерии давно не
обновляли, ставим задачу на досбор и честно сообщаем `refreshing: true` — фронтенд
подтянет свежую выдачу чуть позже.
"""

import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import MergedVacancy, SearchRefresh, Vacancy
from app.db.session import get_sessionmaker
from app.domain.models import SearchCriteria
from app.ingest.service import RunResult, ingest
from app.sources.cities import load_city_directory
from app.sources.registry import build_sources

log = logging.getLogger(__name__)

# От этих полей зависит, что именно нужно собрать у источников; сортировка и страница — нет
_FETCH_FIELDS = (
    "city",
    "country",
    "q",
    "experience",
    "schedule",
    "work_format",
    "employment",
    "published_within_days",
)


def fetch_criteria(criteria: SearchCriteria) -> SearchCriteria:
    """Критерии, приведённые к тому, что важно для сбора (без сортировки, страниц и т. п.)."""
    data = criteria.model_dump(include=set(_FETCH_FIELDS))
    if data.get("q"):
        data["q"] = " ".join(str(data["q"]).lower().split())
    return SearchCriteria(**data)


def refresh_key(criteria: SearchCriteria) -> str:
    payload = fetch_criteria(criteria).model_dump(mode="json", include=set(_FETCH_FIELDS))
    normalized = {k: sorted(v) if isinstance(v, list) else v for k, v in payload.items()}
    return hashlib.sha256(
        json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


async def mark_requested(session: AsyncSession, criteria: SearchCriteria) -> tuple[str, bool]:
    """Учесть поиск и решить, нужен ли досбор. Возвращает (key, нужно_ли_ставить_задачу).

    - данные свежие (моложе refresh_ttl) — ничего не делаем;
    - досбор уже запрошен недавно (моложе refresh_grace) — ждём его, второй раз не ставим;
    - иначе — помечаем запрос и просим поставить задачу.
    """
    settings = get_settings()
    now = datetime.now(UTC)
    key = refresh_key(criteria)
    stmt = (
        insert(SearchRefresh)
        .values(
            key=key,
            criteria=fetch_criteria(criteria).model_dump(mode="json"),
            hits=1,
            last_hit_at=now,
        )
        .on_conflict_do_update(
            index_elements=[SearchRefresh.key],
            set_={"hits": SearchRefresh.hits + 1, "last_hit_at": now},
        )
        .returning(SearchRefresh.refreshed_at, SearchRefresh.requested_at)
    )
    refreshed_at, requested_at = (await session.execute(stmt)).one()

    fresh = refreshed_at is not None and refreshed_at > now - timedelta(
        minutes=settings.refresh_ttl_minutes
    )
    pending = (
        requested_at is not None
        and requested_at > now - timedelta(minutes=settings.refresh_grace_minutes)
        and (refreshed_at is None or requested_at > refreshed_at)
    )
    if fresh or pending:
        await session.commit()
        return key, False
    await session.execute(
        update(SearchRefresh).where(SearchRefresh.key == key).values(requested_at=now)
    )
    await session.commit()
    return key, True


async def is_refreshing(session: AsyncSession, key: str) -> bool:
    row = await session.get(SearchRefresh, key, populate_existing=True)
    if row is None or row.requested_at is None:
        return False
    return row.refreshed_at is None or row.requested_at > row.refreshed_at


async def run_refresh(criteria: SearchCriteria, trigger: str = "on_demand") -> list[RunResult]:
    """Собрать вакансии из всех активных источников под критерии и отметить время."""
    settings = get_settings()
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        cities = await load_city_directory(session)
    sources = build_sources(settings, cities)
    try:
        results = await ingest(sessionmaker, sources, cities, fetch_criteria(criteria), trigger)
    finally:
        await sources.aclose()
    async with sessionmaker() as session:
        await session.execute(
            update(SearchRefresh)
            .where(SearchRefresh.key == refresh_key(criteria))
            .values(refreshed_at=datetime.now(UTC))
        )
        await session.commit()
    log.info(
        "refresh %s: %s", trigger, ", ".join(f"{r.source}={r.status}/{r.saved}" for r in results)
    )
    return results


async def popular_criteria(session: AsyncSession) -> list[SearchCriteria]:
    """Популярные города без запроса + самые частые поиски пользователей за сутки."""
    settings = get_settings()
    picked = [SearchCriteria(city=slug) for slug in settings.popular_cities]
    since = datetime.now(UTC) - timedelta(days=1)
    rows = await session.scalars(
        select(SearchRefresh.criteria)
        .where(SearchRefresh.last_hit_at >= since)
        .order_by(SearchRefresh.hits.desc())
        .limit(settings.popular_refresh_top)
    )
    seen = {refresh_key(c) for c in picked}
    for data in rows:
        criteria = SearchCriteria(**data)
        if (key := refresh_key(criteria)) not in seen:
            seen.add(key)
            picked.append(criteria)
    return picked


async def refresh_popular() -> int:
    async with get_sessionmaker()() as session:
        criteria_list = await popular_criteria(session)
    # По очереди, а не параллельно: так мы вежливее к источникам
    for criteria in criteria_list:
        await run_refresh(criteria, trigger="periodic")
    return len(criteria_list)


async def deactivate_stale() -> int:
    """Скрыть объявления, которых давно не видно в источниках, и карточки без живых объявлений."""
    days = get_settings().stale_after_days
    cutoff = datetime.now(UTC) - timedelta(days=days)
    async with get_sessionmaker()() as session:
        result = await session.execute(
            update(Vacancy)
            .where(Vacancy.is_active.is_(True), Vacancy.fetched_at < cutoff)
            .values(is_active=False)
        )
        has_active = (
            select(Vacancy.id)
            .where(Vacancy.merged_id == MergedVacancy.id, Vacancy.is_active.is_(True))
            .exists()
        )
        await session.execute(
            update(MergedVacancy)
            .where(MergedVacancy.is_active.is_(True), ~has_active)
            .values(is_active=False)
        )
        await session.commit()
    count: int = result.rowcount  # type: ignore[attr-defined]
    return count
