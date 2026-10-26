"""Подписка на поиск в Telegram: сайт получает ссылку t.me/<бот>?start=<токен>."""

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.criteria import search_criteria
from app.api.errors import ApiError
from app.api.ratelimit import rate_limit
from app.bot.subscriptions import saved_search_for
from app.core.config import get_settings
from app.db.session import get_session
from app.domain.models import SearchCriteria

router = APIRouter(prefix="/api", tags=["subscriptions"])

Session = Annotated[AsyncSession, Depends(get_session)]


class SubscriptionLink(BaseModel):
    url: str  # открыть в Telegram: бот сам предложит нажать «Start»
    code: str  # тот же код вручную — если Telegram не передал его боту по ссылке


@router.post(
    "/subscriptions",
    response_model=SubscriptionLink,
    dependencies=[Depends(rate_limit("subscriptions", 30, 3600))],  # 30 в час с одного IP
)
async def create_subscription_link(
    request: Request,
    session: Session,
    criteria: Annotated[SearchCriteria, Depends(search_criteria)],
) -> SubscriptionLink:
    """Параметры — те же, что у /api/vacancies. Ничего о человеке не сохраняем: только
    критерии поиска; подписка появится, когда он нажмёт Start в боте."""
    settings = get_settings()
    if not settings.telegram_enabled:
        raise ApiError("not_configured", "Подписки в Telegram пока не подключены", status=503)
    query = urlencode(
        [(k, v) for k, v in request.query_params.multi_items() if k not in ("page", "per_page")]
    )
    saved = await saved_search_for(session, criteria, query)
    await session.commit()
    return SubscriptionLink(
        url=f"https://t.me/{settings.telegram_bot_username}?start={saved.token}", code=saved.token
    )
