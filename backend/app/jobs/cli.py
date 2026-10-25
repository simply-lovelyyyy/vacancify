"""Периодические задачи вручную — для разработки без Redis/arq.

uv run python -m app.jobs.cli popular   # обновить популярные города и частые поиски
uv run python -m app.jobs.cli stale     # скрыть давно не встречавшиеся объявления
uv run python -m app.jobs.cli notify    # разослать подписчикам новые вакансии в Telegram
"""

import asyncio
import sys

from app.bot.notify import notify_subscribers
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import dispose_engine
from app.jobs.refresh import deactivate_stale, refresh_popular


async def main(command: str) -> None:
    configure_logging(get_settings().log_level)
    try:
        if command == "popular":
            print(f"обновлено поисков: {await refresh_popular()}")
        elif command == "stale":
            print(f"скрыто объявлений: {await deactivate_stale()}")
        elif command == "notify":
            print(f"отправлено уведомлений: {await notify_subscribers()}")
        else:
            sys.exit("usage: python -m app.jobs.cli popular|stale|notify")
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else ""))
