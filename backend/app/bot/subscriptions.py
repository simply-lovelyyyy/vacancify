"""Подписки: поиск → токен для ссылки t.me/<бот>?start=<токен> → подписка чата."""

import hashlib
import json
import secrets
from enum import StrEnum

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import SavedSearch, TgSubscription
from app.domain.models import SearchCriteria

# что не влияет на набор вакансий — в ключ не входит
_IGNORED = {"page", "per_page", "sort"}


class SubscribeResult(StrEnum):
    OK = "ok"
    EXISTS = "exists"
    LIMIT = "limit"
    UNKNOWN = "unknown"  # токен не найден (ссылка устарела или с ошибкой)


def criteria_key(criteria: SearchCriteria) -> str:
    payload = criteria.model_dump(mode="json", exclude=_IGNORED)
    normalized = {k: sorted(v) if isinstance(v, list) else v for k, v in payload.items()}
    return hashlib.sha256(json.dumps(normalized, sort_keys=True).encode()).hexdigest()


async def saved_search_for(
    session: AsyncSession, criteria: SearchCriteria, query: str
) -> SavedSearch:
    key = criteria_key(criteria)
    saved = await session.scalar(select(SavedSearch).where(SavedSearch.criteria_key == key))
    if saved is None:
        saved = SavedSearch(
            token=secrets.token_urlsafe(12),  # 16 символов base64url — подходит для deep-link
            criteria_key=key,
            criteria=criteria.model_dump(mode="json", exclude=_IGNORED),
            query=query[:2048],
        )
        session.add(saved)
        await session.flush()
    return saved


async def subscribe(
    session: AsyncSession, chat_id: int, token: str
) -> tuple[SubscribeResult, SavedSearch | None]:
    saved = await session.scalar(select(SavedSearch).where(SavedSearch.token == token))
    if saved is None:
        return SubscribeResult.UNKNOWN, None
    exists = await session.scalar(
        select(TgSubscription.id).where(
            TgSubscription.chat_id == chat_id, TgSubscription.saved_search_id == saved.id
        )
    )
    if exists:
        return SubscribeResult.EXISTS, saved
    count = await session.scalar(
        select(func.count()).select_from(TgSubscription).where(TgSubscription.chat_id == chat_id)
    )
    if (count or 0) >= get_settings().subscriptions_per_chat:
        return SubscribeResult.LIMIT, saved
    session.add(TgSubscription(chat_id=chat_id, saved_search_id=saved.id))
    await session.flush()
    return SubscribeResult.OK, saved


async def list_subscriptions(session: AsyncSession, chat_id: int) -> list[TgSubscription]:
    rows = await session.scalars(
        select(TgSubscription).where(TgSubscription.chat_id == chat_id).order_by(TgSubscription.id)
    )
    return list(rows)


async def unsubscribe(session: AsyncSession, chat_id: int, subscription_id: int) -> bool:
    result = await session.execute(
        delete(TgSubscription).where(
            TgSubscription.id == subscription_id, TgSubscription.chat_id == chat_id
        )
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


async def unsubscribe_all(session: AsyncSession, chat_id: int) -> int:
    result = await session.execute(delete(TgSubscription).where(TgSubscription.chat_id == chat_id))
    return int(result.rowcount)  # type: ignore[attr-defined]
