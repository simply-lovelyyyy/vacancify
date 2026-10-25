"""Telegram-бот: ссылка с сайта → /start → подписка → уведомление. Telegram — на моке."""

import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import cards, messages
from app.bot.handlers import handle_update
from app.bot.notify import notify_subscribers
from app.bot.telegram import TelegramClient
from app.core.config import get_settings
from app.db.models import SavedSearch, TgSubscription
from app.db.session import get_sessionmaker
from tests.factories import add_city, add_merged

TOKEN = "123456:test-token"
CHAT = 777


@pytest.fixture(autouse=True)
def _one_card(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # одна карточка вместо случайной — чтобы проверить повторную отправку по file_id
    monkeypatch.setattr(cards, "CARDS", cards.CARDS[:1])
    cards.reset_file_ids()
    yield
    cards.reset_file_ids()


@pytest.fixture
def telegram_on(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_BOT_USERNAME", "vacancyhub_test_bot")
    monkeypatch.setenv("SITE_URL", "https://vh.test")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class FakeTelegram:
    """Запоминает вызовы Bot API; blocked — чаты, где бот заблокирован (403)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.blocked: set[int] = set()

    def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("multipart/form-data"):
            params = _form_fields(content_type, request.read())
        else:
            params = json.loads(request.content or b"{}")
        self.calls.append((method, params))
        if int(params.get("chat_id", 0)) in self.blocked:
            body = {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked"}
            return httpx.Response(403, json=body)
        result: Any = True
        if method == "sendPhoto":
            # как в Bot API: массив размеров, последний — самый крупный
            result = {"photo": [{"file_id": "small"}, {"file_id": "file-1"}]}
        return httpx.Response(200, json={"ok": True, "result": result})

    def client(self) -> TelegramClient:
        return TelegramClient(TOKEN, transport=httpx.MockTransport(self.handler))

    def texts(self) -> list[str]:
        return [
            p.get("text") or p.get("caption", "") for m, p in self.calls if m.startswith("send")
        ]


def _form_fields(content_type: str, body: bytes) -> dict[str, Any]:
    """multipart/form-data → поля; у загруженного файла значение «<upload>»."""
    parsed = BytesParser(policy=policy.HTTP).parsebytes(
        f"Content-Type: {content_type}\r\n\r\n".encode() + body
    )
    fields: dict[str, Any] = {}
    for part in parsed.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if part.get_filename():
            fields[name] = "<upload>"
        else:
            # httpx шлёт поля в UTF-8 без charset — декодируем сами
            fields[name] = part.get_payload(decode=True).decode("utf-8")
    return fields


def message(text: str, chat_id: int = CHAT) -> dict[str, Any]:
    return {"update_id": 1, "message": {"chat": {"id": chat_id, "type": "private"}, "text": text}}


async def subscription_token(client: AsyncClient, params: dict[str, str]) -> str:
    r = await client.post("/api/subscriptions", params=params)
    assert r.status_code == 200, r.text
    url = r.json()["url"]
    assert url.startswith("https://t.me/vacancyhub_test_bot?start=")
    return str(url.rsplit("=", 1)[1])


async def test_link_is_disabled_without_bot(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    # настоящий backend/.env может содержать токен — переменная окружения важнее файла
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    get_settings.cache_clear()
    await add_city(session, "kazan", "Казань")
    await session.commit()
    r = await client.post("/api/subscriptions", params={"city": "kazan"})
    assert r.status_code == 503
    assert (await client.get("/api/features")).json()["telegram"] is False


async def test_same_search_same_link(
    client: AsyncClient, session: AsyncSession, telegram_on: None
) -> None:
    await add_city(session, "kazan", "Казань")
    await session.commit()
    a = await subscription_token(client, {"city": "kazan", "q": "бариста", "page": "3"})
    b = await subscription_token(client, {"q": "бариста", "city": "kazan"})
    c = await subscription_token(client, {"city": "kazan", "q": "повар"})
    assert a == b != c
    assert (await client.get("/api/features")).json()["telegram"] is True


async def test_start_list_unsubscribe_stop(
    client: AsyncClient, session: AsyncSession, telegram_on: None
) -> None:
    await add_city(session, "kazan", "Казань")
    await session.commit()
    token = await subscription_token(client, {"city": "kazan", "q": "бариста", "schedule": "shift"})
    tg, sessions = FakeTelegram(), get_sessionmaker()
    bot = tg.client()

    await handle_update(message(f"/start {token}"), bot, sessions)
    assert "бариста · Казань · ещё 1 фильтр" in tg.texts()[-1]
    await handle_update(message(f"/start {token}"), bot, sessions)  # повторно — не дублируем
    await handle_update(message("/stop"), bot, sessions)
    # Telegram Desktop может прислать голый /start — тогда код присылают сообщением
    await handle_update(message("/start"), bot, sessions)
    assert "пришли мне код" in tg.texts()[-1]
    await handle_update(message(token[1:] + ","), bot, sessions)  # потеряли знак при копировании
    assert "Не нашёл такой код" in tg.texts()[-1]
    await handle_update(message(f" {token}, "), bot, sessions)
    assert "Готово!" in tg.texts()[-1]
    await handle_update(message("/start nope"), bot, sessions)
    assert "ссылка устарела" in tg.texts()[-1]

    await handle_update(message("/list"), bot, sessions)
    keyboard = tg.calls[-1][1]["reply_markup"]["inline_keyboard"]
    assert len(keyboard) == 1
    unsub = keyboard[0][0]["callback_data"]

    callback = {
        "update_id": 2,
        "callback_query": {"id": "cb1", "data": unsub, "message": {"chat": {"id": CHAT}}},
    }
    await handle_update(callback, bot, sessions)
    assert tg.calls[-1] == (
        "answerCallbackQuery",
        {"callback_query_id": "cb1", "text": "Отписал ✔"},
    )
    assert await session.scalar(select(func.count()).select_from(TgSubscription)) == 0

    await handle_update(message(f"/start {token}"), bot, sessions)
    await handle_update(message("/stop"), bot, sessions)
    assert await session.scalar(select(func.count()).select_from(TgSubscription)) == 0


async def test_group_chats_are_ignored(telegram_on: None) -> None:
    tg = FakeTelegram()
    group = {"update_id": 1, "message": {"chat": {"id": -5, "type": "group"}, "text": "/start x"}}
    await handle_update(group, tg.client(), get_sessionmaker())
    assert tg.calls == []


async def test_notify_sends_new_cards_once_and_skips_scams(
    client: AsyncClient, session: AsyncSession, telegram_on: None
) -> None:
    kazan = await add_city(session, "kazan", "Казань")
    old = await add_merged(session, "Бариста", city=kazan, salary=(50_000, None))
    await session.commit()
    token = await subscription_token(client, {"city": "kazan", "q": "бариста"})
    tg = FakeTelegram()
    await handle_update(message(f"/start {token}"), tg.client(), get_sessionmaker())
    # подписка «проверена» час назад; старая карточка появилась раньше
    hour_ago = datetime.now(UTC) - timedelta(hours=1)
    await session.execute(update(TgSubscription).values(last_checked_at=hour_ago))
    old.created_at = hour_ago - timedelta(hours=1)
    fresh = await add_merged(session, "Бариста в кофейню", city=kazan, salary=(60_000, 70_000))
    await add_merged(session, "Бариста", city=kazan, risk_flags=["prepayment"])
    await session.commit()

    assert await notify_subscribers(tg.client()) == 1
    method, params = tg.calls[-1]
    assert method == "sendPhoto" and params["photo"] == "<upload>"  # картинка + подпись
    text = tg.texts()[-1]
    assert "1 новая вакансия" in text
    assert f'href="https://vh.test/vacancy/{fresh.id}"' in text
    assert "60 000–70 000 ₽" in text
    assert "q=%D0%B1%D0%B0%D1%80%D0%B8%D1%81%D1%82%D0%B0" in text  # ссылка на поиск на сайте

    assert await notify_subscribers(tg.client()) == 0  # второй раз то же не присылаем


async def test_cards_upload_once_and_caption_fits(
    client: AsyncClient, session: AsyncSession, telegram_on: None
) -> None:
    kazan = await add_city(session, "kazan", "Казань")
    await session.commit()
    token = await subscription_token(client, {"city": "kazan"})
    tg = FakeTelegram()
    await handle_update(message(f"/start {token}"), tg.client(), get_sessionmaker())
    for round_ in range(2):
        await session.execute(
            update(TgSubscription).values(last_checked_at=datetime.now(UTC) - timedelta(hours=1))
        )
        for i in range(8):  # длинные названия — подпись должна ужаться до 1024 символов
            await add_merged(
                session, f"Вакансия {round_}-{i} " + "очень длинное название " * 6, city=kazan
            )
        await session.commit()
        assert await notify_subscribers(tg.client()) == 1

    photos = [p for m, p in tg.calls if m == "sendPhoto"]
    # первый раз загрузили файл, второй — тот же по file_id (одна и та же карточка в тесте)
    assert [p["photo"] for p in photos] == ["<upload>", "file-1"]
    assert all(messages.visible_len(p["caption"]) <= messages.CAPTION_LIMIT for p in photos)
    assert "…и ещё" in photos[0]["caption"]


async def test_blocked_bot_removes_chat(
    client: AsyncClient, session: AsyncSession, telegram_on: None
) -> None:
    kazan = await add_city(session, "kazan", "Казань")
    await session.commit()
    token = await subscription_token(client, {"city": "kazan"})
    tg = FakeTelegram()
    await handle_update(message(f"/start {token}"), tg.client(), get_sessionmaker())
    await session.execute(
        update(TgSubscription).values(last_checked_at=datetime.now(UTC) - timedelta(hours=1))
    )
    await add_merged(session, "Курьер", city=kazan)
    await session.commit()

    tg.blocked.add(CHAT)
    assert await notify_subscribers(tg.client()) == 0
    assert await session.scalar(select(func.count()).select_from(TgSubscription)) == 0


async def test_token_is_not_logged() -> None:
    lines: list[str] = []
    handler = logging.Handler()
    handler.emit = lambda record: lines.append(record.getMessage())  # type: ignore[method-assign]
    logger = logging.getLogger("httpx")
    logger.addHandler(handler)
    level, disabled = logger.level, logger.disabled
    logger.setLevel(logging.INFO)
    logger.disabled = False  # dictConfig в других тестах мог отключить «чужие» логгеры
    try:
        await FakeTelegram().client().send_message(CHAT, "hi")
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)
        logger.disabled = disabled
    assert lines and not any(TOKEN in line for line in lines)
    assert any("<token>" in line for line in lines)


@pytest.mark.parametrize(
    ("url", "public"),
    [
        ("https://vacancyhub.ru", True),
        ("https://vh.test", False),
        ("http://localhost:3000", False),
        ("http://127.0.0.1:3000", False),
    ],
)
def test_site_button_only_for_public_domain(url: str, public: bool) -> None:
    # Telegram не делает кликабельными ссылки на localhost, а URL-кнопку с ним отклоняет (400)
    saved = SavedSearch(token="t" * 16, criteria_key="k", criteria={}, query="city=kazan")
    buttons = messages.site_buttons(url, saved)
    assert (buttons is not None) is public
    if buttons:
        assert buttons[0][0]["url"] == f"{url}/?city=kazan"
