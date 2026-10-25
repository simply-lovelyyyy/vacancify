"""Telegram-бот: подписки на поиски и уведомления о новых вакансиях.

- `python -m app.bot` — сам бот (long polling, сервис bot в docker-compose): /start, /list, /stop;
- notify.notify_subscribers — раз в час из воркера: новые карточки по каждой подписке.
"""
