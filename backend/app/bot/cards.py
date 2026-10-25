"""Картинки к уведомлениям: три карточки в стиле сайта, к каждому сообщению — случайная.

PNG рендерит frontend/scripts/tg-cards.mjs (next/og, шрифты сайта) в app/bot/assets.
Файл загружается в Telegram один раз, дальше отправляется по file_id — так рекомендует
документация Bot API («Sending files»): без повторной загрузки и без лимитов.
"""

import random
from pathlib import Path
from typing import Any

from app.bot.telegram import TelegramClient, TelegramError

ASSETS = Path(__file__).parent / "assets"
CARDS = sorted(ASSETS.glob("card-*.png"))

_file_ids: dict[str, str] = {}  # имя файла → file_id (свой у каждого бота)


def reset_file_ids() -> None:
    _file_ids.clear()


Buttons = list[list[dict[str, str]]]


async def send_card(
    client: TelegramClient,
    chat_id: int,
    caption: str,
    *,
    buttons: Buttons | None = None,
    card: Path | None = None,
) -> Any:
    card = card or random.choice(CARDS)
    file_id = _file_ids.get(card.name)
    if file_id:
        try:
            return await client.send_photo(chat_id, file_id, caption, buttons)
        except TelegramError as exc:
            if exc.chat_gone:
                raise
            # file_id устарел (например, сменили бота) — загрузим заново
            _file_ids.pop(card.name, None)
    result = await client.send_photo(chat_id, card.read_bytes(), caption, buttons)
    photos = (result or {}).get("photo") or []
    if photos:
        _file_ids[card.name] = photos[-1]["file_id"]  # последний — самый крупный размер
    return result
