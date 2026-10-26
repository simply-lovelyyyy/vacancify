"""Перевод вакансий: Claude API на заглушке, БД настоящая."""

import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.translate.service import set_client
from tests.factories import add_city, add_merged

RESULT = {
    "title": "Бариста",
    "summary": "Кофейня в Берлине ищет бариста.",
    "requirements": ["Опыт от года", "Немецкий A2"],
    "work_language": "немецкий",
    "visa_relocation": "не указано",
    "salary": "€14 в час",
    "description": "Мы ищем бариста…",
}


class FakeClaude:
    """Вместо anthropic.AsyncAnthropic: запоминает запросы, отвечает заданным текстом."""

    def __init__(self, text: str = json.dumps(RESULT), stop_reason: str = "end_turn") -> None:
        self.requests: list[dict[str, Any]] = []
        self.text, self.stop_reason = text, stop_reason
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    async def create(self, **params: Any) -> Any:
        self.requests.append(params)
        block = SimpleNamespace(type="text", text=self.text)
        return SimpleNamespace(content=[block], stop_reason=self.stop_reason)


@pytest.fixture
def claude(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeClaude]:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    get_settings.cache_clear()
    fake = FakeClaude()
    set_client(fake)
    yield fake
    set_client(None)
    get_settings.cache_clear()


async def _berlin_card(
    session: AsyncSession, description: str | None = "Wir suchen Barista"
) -> int:
    berlin = await add_city(session, "berlin", "Берлин", country="DE")
    card = await add_merged(session, "Barista (m/w/d)", city=berlin, description=description)
    await session.commit()
    return card.id


async def test_translates_once_then_serves_from_db(
    client: AsyncClient, session: AsyncSession, claude: FakeClaude
) -> None:
    card = await _berlin_card(session)
    r = await client.post(f"/api/vacancies/{card}/translate")
    assert r.status_code == 200, r.text
    assert r.json() == RESULT
    again = await client.post(f"/api/vacancies/{card}/translate")
    assert again.json() == RESULT
    assert len(claude.requests) == 1  # второй раз — из базы, без запроса к API

    request = claude.requests[0]
    assert request["model"] == "claude-opus-5-5"
    assert request["output_config"]["format"]["type"] == "json_schema"
    assert request["fallbacks"] == "default"
    # чужой текст — внутри тега, как данные
    assert "<job_posting>" in request["messages"][0]["content"]
    assert "Wir suchen Barista" in request["messages"][0]["content"]


async def test_features_and_disabled_without_key(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    get_settings.cache_clear()
    card = await _berlin_card(session)
    assert (await client.get("/api/features")).json()["translate"] is False
    r = await client.post(f"/api/vacancies/{card}/translate")
    assert r.status_code == 503 and r.json()["error"]["code"] == "not_configured"


async def test_daily_limit(
    client: AsyncClient, session: AsyncSession, claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRANSLATE_DAILY_LIMIT", "1")
    get_settings.cache_clear()
    berlin = await add_city(session, "berlin", "Берлин", country="DE")
    a = await add_merged(session, "Barista", city=berlin, description="Wir suchen Barista")
    b = await add_merged(session, "Koch", city=berlin, description="Wir suchen Koch")
    await session.commit()
    assert (await client.post(f"/api/vacancies/{a.id}/translate")).status_code == 200
    r = await client.post(f"/api/vacancies/{b.id}/translate")
    assert r.status_code == 429 and r.json()["error"]["code"] == "limit"
    # уже переведённое по-прежнему отдаётся
    assert (await client.post(f"/api/vacancies/{a.id}/translate")).status_code == 200


@pytest.mark.parametrize(
    ("text", "stop_reason", "code"),
    [
        ("{}", "refusal", "failed"),
        ("{", "max_tokens", "too_long"),
        ("not json", "end_turn", "failed"),
    ],
)
async def test_model_failures_are_not_cached(
    client: AsyncClient,
    session: AsyncSession,
    claude: FakeClaude,
    text: str,
    stop_reason: str,
    code: str,
) -> None:
    card = await _berlin_card(session)
    claude.text, claude.stop_reason = text, stop_reason
    r = await client.post(f"/api/vacancies/{card}/translate")
    assert r.status_code == 502 and r.json()["error"]["code"] == code
    claude.text, claude.stop_reason = json.dumps(RESULT), "end_turn"
    assert (await client.post(f"/api/vacancies/{card}/translate")).status_code == 200


async def test_empty_description(
    client: AsyncClient, session: AsyncSession, claude: FakeClaude
) -> None:
    card = await _berlin_card(session, description=None)
    r = await client.post(f"/api/vacancies/{card}/translate")
    assert r.status_code == 422 and claude.requests == []


async def test_translate_is_rate_limited_per_ip(
    client: AsyncClient, session: AsyncSession, claude: FakeClaude
) -> None:
    card = await _berlin_card(session)
    me, other = {"X-Forwarded-For": "203.0.113.5"}, {"X-Forwarded-For": "198.51.100.7"}
    for _ in range(20):
        assert (
            await client.post(f"/api/vacancies/{card}/translate", headers=me)
        ).status_code == 200
    r = await client.post(f"/api/vacancies/{card}/translate", headers=me)
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
    # у другого адреса свой счётчик
    assert (await client.post(f"/api/vacancies/{card}/translate", headers=other)).status_code == 200
