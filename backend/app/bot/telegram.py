"""Минимальный клиент Telegram Bot API (https://core.telegram.org/bots/api, сверено 2026-10-25).

- запросы: POST JSON на https://api.telegram.org/bot<token>/<метод>;
- ответ всегда содержит ok; при ошибке — error_code, description и, при флуд-контроле,
  parameters.retry_after (секунды);
- токен — часть URL, поэтому он вычищается из логов httpx (см. _RedactToken) и не попадает
  в тексты ошибок.
"""

import asyncio
import logging
from typing import Any

import httpx

API = "https://api.telegram.org"
log = logging.getLogger(__name__)


class TelegramError(Exception):
    def __init__(self, method: str, code: int | None, description: str, retry_after: int | None):
        super().__init__(f"telegram {method}: {code} {description}")
        self.code = code
        self.retry_after = retry_after

    @property
    def chat_gone(self) -> bool:
        # Документация не перечисляет коды (error_code «may change»); на практике бот,
        # которого заблокировали или чей чат удалён, получает 403 Forbidden
        return self.code == 403


class _RedactToken(logging.Filter):
    def __init__(self, token: str) -> None:
        super().__init__()
        self.token = token

    def filter(self, record: logging.LogRecord) -> bool:
        if self.token and record.args:
            record.args = tuple(
                str(a).replace(self.token, "<token>") if self.token in str(a) else a
                for a in (record.args if isinstance(record.args, tuple) else (record.args,))
            )
        return True


class TelegramClient:
    def __init__(
        self,
        token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 65,  # больше, чем timeout long polling (50 с)
    ) -> None:
        self._token = token
        self._http = httpx.AsyncClient(base_url=API, transport=transport, timeout=timeout)
        logging.getLogger("httpx").addFilter(_RedactToken(token))

    async def call(self, method: str, **params: Any) -> Any:
        for attempt in range(2):
            response = await self._http.post(f"/bot{self._token}/{method}", json=params)
            try:
                data = response.json()
            except ValueError:
                raise TelegramError(method, response.status_code, "not json", None) from None
            if data.get("ok"):
                return data.get("result")
            retry_after = (data.get("parameters") or {}).get("retry_after")
            error = TelegramError(
                method, data.get("error_code"), str(data.get("description", "")), retry_after
            )
            if retry_after and attempt == 0 and retry_after <= 30:
                log.warning("флуд-контроль Telegram, ждём %s с", retry_after)
                await asyncio.sleep(retry_after)
                continue
            raise error
        raise AssertionError("unreachable")

    async def send_message(
        self, chat_id: int, text: str, buttons: list[list[dict[str, str]]] | None = None
    ) -> Any:
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if buttons:
            params["reply_markup"] = {"inline_keyboard": buttons}
        return await self.call("sendMessage", **params)

    async def close(self) -> None:
        await self._http.aclose()
