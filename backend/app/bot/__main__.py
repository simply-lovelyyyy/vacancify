"""Бот подписок: `python -m app.bot` (сервис bot в docker-compose). Long polling — бот сам
забирает обновления, входящий вебхук и открытый порт не нужны."""

import asyncio
import logging

import httpx

from app.bot.handlers import handle_update
from app.bot.telegram import TelegramClient, TelegramError
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import dispose_engine, get_sessionmaker

log = logging.getLogger("app.bot")
POLL_TIMEOUT_S = 50


async def run() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    if not settings.telegram_enabled:
        # не падаем: иначе docker-compose (restart: unless-stopped) перезапускал бы нас по кругу
        log.info("TELEGRAM_BOT_TOKEN / TELEGRAM_BOT_USERNAME не заданы — бот выключен")
        await asyncio.Event().wait()
    client = TelegramClient(settings.telegram_bot_token)
    sessions = get_sessionmaker()
    offset: int | None = None
    log.info("бот @%s запущен", settings.telegram_bot_username)
    try:
        while True:
            try:
                updates = await client.call(
                    "getUpdates",
                    offset=offset,
                    timeout=POLL_TIMEOUT_S,
                    allowed_updates=["message", "callback_query"],
                )
            except (httpx.HTTPError, TelegramError) as exc:
                log.warning("getUpdates: %s — повтор через 5 с", exc)
                await asyncio.sleep(5)
                continue
            for update in updates or []:
                offset = update["update_id"] + 1  # подтверждаем, даже если обработка упала
                try:
                    await handle_update(update, client, sessions)
                except Exception:
                    log.exception("ошибка обработки обновления %s", update.get("update_id"))
    finally:
        await client.close()
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(run())
