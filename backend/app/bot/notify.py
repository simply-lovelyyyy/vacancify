"""Уведомления: раз в час (cron воркера) — новые карточки по каждой подписке.

- «новые» — появились в базе после прошлой проверки этой подписки (created_at), причём
  опубликованы не раньше чем за 2 дня до неё: после `dedup.rebuild` все карточки создаются
  заново, и без этого условия подписчики получили бы старые вакансии как новые;
- подозрительные (risk_flags) не присылаем — в выдаче на сайте они с предупреждением,
  а пуш на телефон предупреждение не покажет;
- заодно ставим досбор под каждый подписанный поиск, чтобы к следующей проверке данные
  были свежими (сам по себе поиск подписчика на сайт может больше не заходить);
- бот заблокирован (403) — удаляем все подписки этого чата;
- сообщение — случайная картинка из app/bot/assets с дайджестом в подписи (подпись ≤ 1024
  символов, поэтому вакансий в ней может быть меньше alert_items).
"""

import logging
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import messages
from app.bot.cards import send_card
from app.bot.telegram import TelegramClient, TelegramError
from app.core.config import get_settings
from app.db.models import MergedVacancy, TgSubscription
from app.db.session import get_sessionmaker
from app.domain.enums import Sort
from app.domain.models import SearchCriteria
from app.jobs.queue import get_queue
from app.search.freshness import ensure_fresh
from app.search.query import UnknownCityError, build_query

log = logging.getLogger(__name__)
REPUBLISH_GRACE = timedelta(days=2)


async def _new_cards(
    session: AsyncSession, criteria: SearchCriteria, since: datetime, limit: int
) -> tuple[list[MergedVacancy], int]:
    stmt = (await build_query(session, criteria.model_copy(update={"sort": Sort.FRESH}))).where(
        MergedVacancy.created_at > since,
        MergedVacancy.published_at > since - REPUBLISH_GRACE,
        MergedVacancy.risk_flags == [],
    )
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    items = list((await session.scalars(stmt.limit(limit))).unique())
    return items, total or 0


async def notify_subscribers(client: TelegramClient | None = None) -> int:
    """Возвращает, сколько сообщений отправлено."""
    settings = get_settings()
    if not settings.telegram_enabled:
        return 0
    own_client = client is None
    client = client or TelegramClient(settings.telegram_bot_token)
    sent = 0
    try:
        async with get_sessionmaker()() as session:
            subs = list(await session.scalars(select(TgSubscription).order_by(TgSubscription.id)))
            by_search: dict[int, list[TgSubscription]] = defaultdict(list)
            for sub in subs:
                by_search[sub.saved_search_id].append(sub)

            gone: set[int] = set()
            for group in by_search.values():
                saved = group[0].saved_search
                criteria = SearchCriteria.model_validate(saved.criteria)
                await ensure_fresh(session, criteria, get_queue())
                label = await messages.describe(session, criteria)
                for sub in group:
                    if sub.chat_id in gone:
                        continue
                    checked_at = datetime.now(UTC)
                    try:
                        items, total = await _new_cards(
                            session, criteria, sub.last_checked_at, settings.alert_items
                        )
                    except UnknownCityError:
                        continue  # город убрали из справочника — подписка просто молчит
                    if total:
                        caption = messages.digest_caption(
                            settings.site_url, label, saved, items, total
                        )
                        try:
                            if caption is not None:
                                # картинка в стиле сайта, к каждому уведомлению — случайная
                                buttons = messages.site_buttons(settings.site_url, saved)
                                await send_card(client, sub.chat_id, caption, buttons=buttons)
                            else:
                                text = messages.digest(
                                    settings.site_url, label, saved, items, total
                                )
                                await client.send_message(sub.chat_id, text)
                            sent += 1
                        except TelegramError as exc:
                            if exc.chat_gone:
                                gone.add(sub.chat_id)
                                continue
                            log.warning("не отправили уведомление: %s", exc)
                            continue  # last_checked_at не двигаем — попробуем в следующий раз
                    sub.last_checked_at = checked_at
            if gone:
                await session.execute(
                    delete(TgSubscription).where(TgSubscription.chat_id.in_(gone))
                )
                log.info("бот заблокирован в %d чатах — подписки удалены", len(gone))
            await session.commit()
    finally:
        if own_client:
            await client.close()
    return sent
