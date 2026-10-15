"""Вежливый HTTP-клиент для всех источников.

- User-Agent с названием приложения и контактом;
- не чаще min_interval_s на хост (общий лимит для всех клиентов процесса);
- robots.txt (кроме явно разрешённых официальных API — см. sources.yaml);
- кэш ответов (в памяти; Redis — этап 6);
- ретраи только на временных ошибках (429, 502–504, таймаут), с Retry-After.
Капчи и защиту от ботов не обходим: 403 → SourceBlockedError, без повторов.
"""

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

log = logging.getLogger(__name__)

Params = Mapping[str, str | int | float | bool | list[str] | None]


class SourceError(Exception):
    kind = "error"

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class SourceTimeoutError(SourceError):
    kind = "timeout"


class SourceUnavailableError(SourceError):
    kind = "error"


class SourceBlockedError(SourceError):
    """403/капча/запрет robots.txt — повторять бессмысленно и нельзя."""

    kind = "blocked"


class RobotsDisallowedError(SourceBlockedError):
    """Нас не пускает robots.txt — это наше правило вежливости, а не сбой источника."""

    kind = "robots"


class SourceAuthError(SourceError):
    kind = "auth"


class Cache(Protocol):
    async def get(self, key: str) -> Any | None: ...
    async def set(self, key: str, value: Any, ttl_s: int) -> None: ...


class MemoryCache:
    def __init__(self, max_items: int = 2000) -> None:
        self._data: dict[str, tuple[float, Any]] = {}
        self._max = max_items

    async def get(self, key: str) -> Any | None:
        item = self._data.get(key)
        if item is None:
            return None
        expires, value = item
        if expires < time.monotonic():
            self._data.pop(key, None)
            return None
        return value

    async def set(self, key: str, value: Any, ttl_s: int) -> None:
        if len(self._data) >= self._max:
            self._data.pop(next(iter(self._data)))
        self._data[key] = (time.monotonic() + ttl_s, value)


class RedisCache:
    """Общий кэш ответов источников для API и воркеров (значения — JSON)."""

    def __init__(self, redis_url: str, prefix: str = "vh:http:") -> None:
        from redis.asyncio import Redis

        self._redis = Redis.from_url(redis_url)
        self._prefix = prefix

    async def get(self, key: str) -> Any | None:
        try:
            raw = await self._redis.get(self._prefix + key)
        except Exception:  # Redis недоступен — работаем без кэша, а не падаем
            log.warning("redis cache get failed", exc_info=True)
            return None
        return json.loads(raw) if raw is not None else None

    async def set(self, key: str, value: Any, ttl_s: int) -> None:
        try:
            await self._redis.set(
                self._prefix + key, json.dumps(value, ensure_ascii=False), ex=ttl_s
            )
        except Exception:
            log.warning("redis cache set failed", exc_info=True)


class HostThrottle:
    """Минимальный интервал между запросами к одному хосту, общий для процесса."""

    def __init__(self, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._last: dict[str, float] = {}
        self._sleep = sleep

    async def wait(self, host: str, min_interval_s: float) -> None:
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            delay = self._last.get(host, 0.0) + min_interval_s - time.monotonic()
            if delay > 0:
                await self._sleep(delay)
            self._last[host] = time.monotonic()


@dataclass
class HttpPolicy:
    timeout_s: float = 20
    min_interval_s: float = 1.0
    cache_ttl_s: int = 600
    respect_robots: bool = True
    max_retries: int = 2
    max_retry_after_s: float = 30


_shared_throttle = HostThrottle()
_shared_cache: Cache = MemoryCache()
# origin → разобранный robots.txt, либо True (разрешено всё) / False (запрещено всё)
_robots_cache: dict[str, RobotFileParser | bool] = {}


class PoliteClient:
    def __init__(
        self,
        user_agent: str,
        policy: HttpPolicy,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        throttle: HostThrottle | None = None,
        cache: Cache | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.user_agent = user_agent
        self.policy = policy
        self._client = httpx.AsyncClient(
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            timeout=policy.timeout_s,
            transport=transport,
            follow_redirects=True,
        )
        self._throttle = throttle or _shared_throttle
        self._cache = cache or _shared_cache
        self._sleep = sleep
        self.last_latency_ms: int | None = None

    async def aclose(self) -> None:
        await self._client.aclose()

    async def get_json(
        self,
        url: str,
        params: Params | None = None,
        *,
        headers: Mapping[str, str] | None = None,
        use_cache: bool = True,
    ) -> Any:
        def parse(response: httpx.Response) -> Any:
            try:
                return response.json()
            except ValueError as exc:
                raise SourceUnavailableError(f"не JSON от {url}") from exc

        return await self._fetch(url, params, headers, use_cache, parse)

    async def get_text(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        use_cache: bool = True,
        max_bytes: int = 3_000_000,
    ) -> str:
        """HTML/XML страницы (сайты компаний, sitemap). Слишком большие ответы обрезаются."""
        merged = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.5"}
        merged.update(headers or {})

        def parse(response: httpx.Response) -> str:
            return response.content[:max_bytes].decode(
                response.encoding or "utf-8", errors="replace"
            )

        result: str = await self._fetch(url, None, merged, use_cache, parse)
        return result

    async def post_json(
        self,
        url: str,
        body: Mapping[str, Any],
        *,
        headers: Mapping[str, str] | None = None,
        use_cache: bool = True,
        cache_key_url: str | None = None,
    ) -> Any:
        """POST с JSON-телом (Jooble). Поиск идемпотентен, поэтому кэшируем по телу запроса.

        cache_key_url — адрес для ключа кэша без секретов (у Jooble ключ API прямо в URL)."""

        def parse(response: httpx.Response) -> Any:
            try:
                return response.json()
            except ValueError as exc:
                raise SourceUnavailableError(f"не JSON от {urlsplit(url).netloc}") from exc

        return await self._fetch(
            url, None, headers, use_cache, parse, body=dict(body), cache_key_url=cache_key_url
        )

    async def _fetch(
        self,
        url: str,
        params: Params | None,
        headers: Mapping[str, str] | None,
        use_cache: bool,
        parse: Callable[[httpx.Response], Any],
        *,
        body: dict[str, Any] | None = None,
        cache_key_url: str | None = None,
    ) -> Any:
        clean = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
        key = self._cache_key(
            cache_key_url or url, {**clean, **({"__body__": body} if body else {})}
        )
        if use_cache and (cached := await self._cache.get(key)) is not None:
            return cached

        if self.policy.respect_robots and not await self._robots_allowed(url):
            # только хост: в пути бывают секреты (у Jooble ключ API — часть URL)
            raise RobotsDisallowedError(f"robots.txt запрещает {urlsplit(url).netloc}")

        response = await self._request(url, clean, headers, body)
        data = parse(response)
        if use_cache and self.policy.cache_ttl_s > 0:
            await self._cache.set(key, data, self.policy.cache_ttl_s)
        return data

    async def _request(
        self,
        url: str,
        params: dict[str, Any],
        headers: Mapping[str, str] | None,
        body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        host = urlsplit(url).netloc
        attempt = 0
        while True:
            await self._throttle.wait(host, self.policy.min_interval_s)
            started = time.monotonic()
            try:
                if body is None:
                    response = await self._client.get(url, params=params, headers=headers)
                else:
                    response = await self._client.post(url, json=body, headers=headers)
            except httpx.TimeoutException as exc:
                error: SourceError = SourceTimeoutError(f"таймаут {host}")
                retry_after = None
                cause: BaseException | None = exc
            except httpx.TransportError as exc:
                error = SourceUnavailableError(f"{host}: {exc.__class__.__name__}")
                retry_after = None
                cause = exc
            else:
                self.last_latency_ms = int((time.monotonic() - started) * 1000)
                if response.is_success:
                    return response
                error = self._error_for(response)
                cause = None
                retry_after = _retry_after(response)
                if not _retryable(response.status_code):
                    raise error

            attempt += 1
            if attempt > self.policy.max_retries:
                raise error from cause
            delay = min(retry_after or 2 ** (attempt - 1), self.policy.max_retry_after_s)
            log.info("retry %s in %.1fs after %s", host, delay, error)
            await self._sleep(delay)

    @staticmethod
    def _error_for(response: httpx.Response) -> SourceError:
        code = response.status_code
        host = response.request.url.host
        body = response.text[:300]
        if code == 401:
            return SourceAuthError(f"{host}: 401 — проверь токен", status_code=code)
        if code == 403:
            return SourceBlockedError(f"{host}: 403 {body}", status_code=code)
        if code == 429:
            return SourceUnavailableError(f"{host}: 429 rate limit", status_code=code)
        if code >= 500:
            return SourceUnavailableError(f"{host}: {code}", status_code=code)
        return SourceError(f"{host}: {code} {body}", status_code=code)

    async def _robots_allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        rules = _robots_cache.get(origin)
        if rules is None:
            try:
                await self._throttle.wait(parts.netloc, self.policy.min_interval_s)
                response = await self._client.get(f"{origin}/robots.txt")
            except httpx.HTTPError:
                rules = False  # robots.txt недоступен — осторожничаем: считаем, что нельзя
            else:
                if response.status_code >= 500:
                    rules = False
                elif response.status_code >= 400:
                    rules = True  # robots.txt нет — ограничений нет
                else:
                    rules = RobotFileParser()
                    rules.parse(response.text.splitlines())
            _robots_cache[origin] = rules
        if isinstance(rules, bool):
            return rules
        return rules.can_fetch(self.user_agent, url)

    @staticmethod
    def _cache_key(url: str, params: Mapping[str, Any]) -> str:
        raw = json.dumps([url, sorted(params.items())], ensure_ascii=False, default=str)
        return "http:" + hashlib.sha256(raw.encode()).hexdigest()


def _retryable(code: int) -> bool:
    return code in {429, 502, 503, 504}


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    try:
        return float(value) if value else None
    except ValueError:
        return None


def configure_shared_cache(redis_url: str) -> None:
    """С Redis кэш ответов общий для всех процессов; без него — в памяти процесса."""
    global _shared_cache
    _shared_cache = RedisCache(redis_url) if redis_url else MemoryCache()


def reset_shared_state() -> None:
    """Для тестов: сбросить общий кэш, robots и лимиты."""
    global _shared_throttle, _shared_cache
    _shared_throttle = HostThrottle()
    _shared_cache = MemoryCache()
    _robots_cache.clear()
