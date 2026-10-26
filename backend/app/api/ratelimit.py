"""Ограничение частоты для эндпоинтов, которые стоят денег или пишут в базу.

- POST /api/vacancies/{id}/translate — запрос в Claude API (поверх дневного лимита переводов);
- POST /api/subscriptions — новая запись saved_search.

Окно скользящее, счётчики — в памяти процесса API: IP нигде не сохраняется и не пишется
в журнал (см. /privacy), а после окна забывается. В docker-compose API — один процесс uvicorn,
поэтому общий счётчик не нужен; при нескольких процессах лимит станет «на процесс».

IP берём из X-Forwarded-For: в продакшене API доступен только через Caddy и Next.js
(порт слушает 127.0.0.1 и сеть Docker), и заголовок ставят они.
"""

import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import Request

from app.api.errors import ApiError

_hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_last_sweep = 0.0


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _sweep(now: float, window: float) -> None:
    """Раз в окно выкидываем пустые и устаревшие счётчики, чтобы словарь не рос."""
    global _last_sweep
    if now - _last_sweep < window:
        return
    _last_sweep = now
    for key in [k for k, q in _hits.items() if not q or now - q[-1] > window]:
        del _hits[key]


def rate_limit(bucket: str, limit: int, window_s: float) -> Callable[[Request], None]:
    def dependency(request: Request) -> None:
        now = time.monotonic()
        _sweep(now, window_s)
        hits = _hits[(bucket, client_ip(request))]
        while hits and now - hits[0] > window_s:
            hits.popleft()
        if len(hits) >= limit:
            raise ApiError("rate_limited", "Слишком часто — попробуй чуть позже", status=429)
        hits.append(now)

    return dependency


def reset() -> None:
    """Для тестов."""
    _hits.clear()
