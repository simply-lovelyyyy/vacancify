"""Общие помощники нормализации: HTML → текст, даты, валюты."""

import html
import re
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

MOSCOW = ZoneInfo("Europe/Moscow")

_BLOCK_TAGS = re.compile(r"(?i)<\s*(br|/p|/li|/div|/h[1-6]|/tr)\s*/?>")
_LI = re.compile(r"(?i)<\s*li[^>]*>")
_TAGS = re.compile(r"<[^>]+>")
_DANGLING_TAG = re.compile(r"<[^>]*$")  # оборванная разметка в конце (обрезанный источником текст)
_SPACES = re.compile(r"[ \t ]+")
_NEWLINES = re.compile(r"\n\s*\n+")


def html_to_text(value: str | None) -> str | None:
    if not value:
        return None
    text = _BLOCK_TAGS.sub("\n", value)
    text = _LI.sub("\n• ", text)
    text = html.unescape(_DANGLING_TAG.sub("", _TAGS.sub("", text)))
    text = _SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.splitlines())
    text = _NEWLINES.sub("\n\n", text).strip()
    return text or None


_MOJIBAKE = re.compile("[ÃÂâ][\u0080-\u00bf\u2018-\u203a\u0152-\u0178\u20ac\u2122]")


def fix_mojibake(value: str | None) -> str | None:
    """UTF-8, прочитанный как latin-1/cp1252 («MÃ©xico» → «México»). Не уверены — не трогаем."""
    if not value or not _MOJIBAKE.search(value):
        return value
    for codec in ("cp1252", "latin-1"):
        try:
            return value.encode(codec).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
    return value


def join_text(*parts: str | None) -> str | None:
    cleaned = [p for p in (html_to_text(p) for p in parts) if p]
    return "\n\n".join(cleaned) or None


def parse_datetime(value: str | None) -> datetime | None:
    """ISO 8601 c таймзоной, включая формат hh «2013-07-08T16:17:21+0400»."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        try:
            parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=MOSCOW)


def parse_date_msk(value: str | None) -> datetime | None:
    """Дата без времени (как у «Работы России») → полдень по Москве, в UTC."""
    if not value:
        return None
    try:
        day = date.fromisoformat(value[:10])
    except ValueError:
        return None
    return datetime.combine(day, time(12, 0), tzinfo=MOSCOW).astimezone(UTC)


CURRENCY_ALIASES = {"RUR": "RUB", "РУБ": "RUB", "РУБ.": "RUB", "«РУБ.»": "RUB", "₽": "RUB"}


def normalize_currency(value: str | None) -> str | None:
    if not value:
        return None
    code = value.strip().upper()
    return CURRENCY_ALIASES.get(code, code if re.fullmatch(r"[A-Z]{3}", code) else None)


def positive_int(value: object) -> int | None:
    try:
        number = int(float(str(value)))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None
