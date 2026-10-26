"""Профиль бота через Bot API: `python -m app.bot.setup` (или `make bot-setup`).

Ставит имя, описание (блок «What can this bot do?»), короткое описание (профиль и превью
ссылки), список команд и аватарку. Повторный запуск безопасен — значения просто
перезаписываются. Картинку приветствия Bot API не принимает: её загружают в @BotFather
вручную (app/bot/assets/welcome.png, 640×360).

Методы сверены с https://core.telegram.org/bots/api (2026-10-26): setMyName (≤ 64),
setMyDescription (≤ 512), setMyShortDescription (≤ 120), setMyCommands,
setMyProfilePhoto (InputProfilePhotoStatic — только JPG, загрузка multipart «attach://»).
"""

import asyncio

from app.bot.cards import ASSETS
from app.bot.telegram import TelegramClient
from app.core.config import get_settings

NAME = "Vacancify"
SHORT_DESCRIPTION = "Свежие вакансии по твоему поиску — прямо в Telegram. Только новое, без спама."
DESCRIPTION = (
    "Привет! Я присылаю свежие вакансии по твоему поиску с Vacancify — больше не нужно "
    "обновлять сайт каждый час.\n\n"
    "Как подписаться:\n"
    "1. Открой поиск на сайте\n"
    "2. Нажми «Следить в Telegram»\n"
    "3. Нажми «Start» — и всё\n\n"
    "Проверяю раз в час и пишу, только когда появилось новое. Подозрительные вакансии "
    "не присылаю. Отписаться — /stop."
)
COMMANDS = [
    {"command": "list", "description": "Мои подписки"},
    {"command": "stop", "description": "Отписаться от всего и удалить мои данные"},
]


async def main() -> None:
    settings = get_settings()
    if not settings.telegram_enabled:
        raise SystemExit("нет TELEGRAM_BOT_TOKEN / TELEGRAM_BOT_USERNAME")
    client = TelegramClient(settings.telegram_bot_token)
    try:
        await client.call("setMyName", name=NAME)
        await client.call("setMyDescription", description=DESCRIPTION)
        await client.call("setMyShortDescription", short_description=SHORT_DESCRIPTION)
        await client.call("setMyCommands", commands=COMMANDS)
        avatar = (ASSETS / "avatar.jpg").read_bytes()
        await client.call(
            "setMyProfilePhoto",
            photo={"type": "static", "photo": "attach://avatar"},
            files={"avatar": ("avatar.jpg", avatar, "image/jpeg")},
        )
        print(f"профиль @{settings.telegram_bot_username} обновлён")
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
