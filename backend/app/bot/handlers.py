"""Обработка входящих обновлений: команды и кнопка «Отписаться»."""

import logging
from html import escape
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot import messages
from app.bot.subscriptions import (
    SubscribeResult,
    list_subscriptions,
    subscribe,
    unsubscribe,
    unsubscribe_all,
)
from app.bot.telegram import TelegramClient
from app.core.config import get_settings
from app.domain.models import SearchCriteria

log = logging.getLogger(__name__)
UNSUB = "unsub:"  # callback_data кнопки «Отписаться»: «unsub:<id подписки>» (≤ 64 байт)


async def handle_update(
    update: dict[str, Any], client: TelegramClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    if callback := update.get("callback_query"):
        await _on_callback(callback, client, sessions)
        return
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    text = (message.get("text") or "").strip()
    # только личные чаты: в группах подписки были бы общими, а данные — чужими
    if chat.get("type") != "private" or not text.startswith("/"):
        if chat.get("type") == "private":
            await client.send_message(chat["id"], messages.HELP)
        return
    command, _, arg = text.partition(" ")
    command = command.split("@")[0].lower()
    async with sessions() as session:
        reply, buttons = await _command(session, chat["id"], command, arg.strip())
        await session.commit()
    await client.send_message(chat["id"], reply, buttons)


async def _command(
    session: AsyncSession, chat_id: int, command: str, arg: str
) -> tuple[str, list[list[dict[str, str]]] | None]:
    if command == "/start" and arg:
        result, saved = await subscribe(session, chat_id, arg)
        if result == SubscribeResult.UNKNOWN or saved is None:
            return messages.UNKNOWN_LINK, None
        if result == SubscribeResult.LIMIT:
            return messages.LIMIT.format(n=get_settings().subscriptions_per_chat), None
        label = await messages.describe(session, SearchCriteria.model_validate(saved.criteria))
        return messages.subscribed(label), None
    if command == "/list":
        subs = await list_subscriptions(session, chat_id)
        if not subs:
            return messages.EMPTY, None
        lines, buttons = ["Твои подписки:"], []
        for i, sub in enumerate(subs, 1):
            criteria = SearchCriteria.model_validate(sub.saved_search.criteria)
            lines.append(f"{i}. {escape(await messages.describe(session, criteria))}")
            buttons.append([{"text": f"Отписаться от {i}", "callback_data": f"{UNSUB}{sub.id}"}])
        return "\n".join(lines), buttons
    if command == "/stop":
        await unsubscribe_all(session, chat_id)
        return messages.STOPPED, None
    return messages.HELP, None


async def _on_callback(
    callback: dict[str, Any], client: TelegramClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    data = str(callback.get("data") or "")
    chat_id = ((callback.get("message") or {}).get("chat") or {}).get("id")
    text = "Не понял, что сделать"
    if data.startswith(UNSUB) and data[len(UNSUB) :].isdigit() and chat_id is not None:
        async with sessions() as session:
            done = await unsubscribe(session, chat_id, int(data[len(UNSUB) :]))
            await session.commit()
        text = "Отписал ✔" if done else "Эта подписка уже удалена"
    await client.call("answerCallbackQuery", callback_query_id=callback["id"], text=text)
