import httpx
import pytest

from app.core.http import (
    HostThrottle,
    HttpPolicy,
    MemoryCache,
    PoliteClient,
    SourceAuthError,
    SourceBlockedError,
    SourceTimeoutError,
    SourceUnavailableError,
)
from tests.sources_helpers import make_client


async def test_sends_user_agent_with_contact_and_caches() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"ok": True})

    client = make_client(handler)
    assert await client.get_json("https://api.example.test/x", {"a": "1", "b": None}) == {
        "ok": True
    }
    assert await client.get_json("https://api.example.test/x", {"a": "1"}) == {"ok": True}
    assert len(calls) == 1  # второй ответ из кэша, None-параметры не влияют на ключ
    assert calls[0].headers["User-Agent"] == "VacancyHub/0.1 (test@example.com)"
    assert "b" not in calls[0].url.params


async def test_retries_temporary_errors_with_retry_after() -> None:
    responses = [
        httpx.Response(503),
        httpx.Response(429, headers={"Retry-After": "7"}),
        httpx.Response(200, json=[1]),
    ]
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    client = PoliteClient(
        "UA",
        HttpPolicy(min_interval_s=0, respect_robots=False),
        transport=httpx.MockTransport(lambda r: responses.pop(0)),
        cache=MemoryCache(),
        sleep=sleep,
    )
    assert await client.get_json("https://api.example.test/") == [1]
    assert sleeps == [1, 7]


@pytest.mark.parametrize(
    ("status", "error"),
    [(403, SourceBlockedError), (401, SourceAuthError), (500, SourceUnavailableError)],
)
async def test_errors_are_typed_and_not_retried(status: int, error: type[Exception]) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status, json={"errors": [{"type": "captcha_required"}]})

    with pytest.raises(error):
        await make_client(handler, max_retries=2).get_json("https://api.example.test/")
    assert calls == 1  # повторяем только 429/502/503/504 и таймауты


async def test_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(SourceTimeoutError):
        await make_client(handler, max_retries=1).get_json("https://api.example.test/")


async def test_robots_txt_is_respected() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private\n")
        return httpx.Response(200, json={})

    client = make_client(handler, respect_robots=True)
    await client.get_json("https://site.example.test/public")
    with pytest.raises(SourceBlockedError):
        await client.get_json("https://site.example.test/private/jobs")


async def test_missing_robots_allows_and_exempt_policy_skips_check() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, json={})

    await make_client(handler, respect_robots=True).get_json("https://other.example.test/a")
    assert seen == ["/robots.txt", "/a"]
    seen.clear()
    await make_client(handler, respect_robots=False).get_json("https://third.example.test/a")
    assert seen == ["/a"]


async def test_throttle_spaces_requests_per_host() -> None:
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    throttle = HostThrottle(sleep=sleep)
    await throttle.wait("a.test", 1.0)
    await throttle.wait("a.test", 1.0)
    await throttle.wait("b.test", 1.0)
    assert len(sleeps) == 1 and 0.9 < sleeps[0] <= 1.0


async def test_robots_block_has_own_status_without_leaking_path() -> None:
    from app.core.http import RobotsDisallowedError

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="User-agent: *\nDisallow: /\n")

    with pytest.raises(RobotsDisallowedError) as exc:
        await make_client(handler, respect_robots=True).get_json(
            "https://api.example.test/secret-key/x"
        )
    assert exc.value.kind == "robots"
    assert "secret-key" not in str(exc.value)
