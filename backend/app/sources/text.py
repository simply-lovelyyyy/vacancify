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


_SALARY_NUM = re.compile(r"(\d+(?:[.,]\d+)?)\s*([kKкК])?")
_SALARY_SIGNS = {"$": "USD", "€": "EUR", "£": "GBP", "₽": "RUB", "₸": "KZT"}


def parse_salary_text(value: str | None) -> tuple[int | None, int | None, str | None, str | None]:
    """«$22 - $24 per hour», «$206.09k - $285.6k», «€50,000 a year» → (от, до, валюта, период).

    Период — "hour" | "month" | "year" | None. Если он не указан, а суммы большие (≥ 10 000 в
    долларах/евро/фунтах), это годовая зарплата — так публикуют в США и Европе.
    """
    if not value or not value.strip():
        return None, None, None, None
    text = value.replace("\u00a0", " ").replace("\u202f", " ")
    text = re.sub(r"(?<=\d) (?=\d{3}\b)", "", text)  # «90 000» → «90000»
    currency = next((code for sign, code in _SALARY_SIGNS.items() if sign in text), None)
    numbers: list[int] = []
    for raw, kilo in _SALARY_NUM.findall(text.replace(",", "")):
        amount = float(raw) * (1000 if kilo else 1)
        if amount > 0:
            numbers.append(round(amount))
    if not numbers:
        return None, None, currency, None
    low = text.lower()
    period = (
        "hour"
        if re.search(r"hour|/\s*hr|в час", low)
        else "month"
        if re.search(r"month|/\s*mo|в месяц", low)
        else "year"
        if re.search(r"year|annum|/\s*yr|в год", low)
        else None
    )
    if period is None and currency in ("USD", "EUR", "GBP") and min(numbers) >= 10_000:
        period = "year"
    if len(numbers) == 1 and re.search(r"up to|до\s", low):
        return None, numbers[0], currency, period  # «up to $3,000» — это верхняя граница
    return numbers[0], numbers[1] if len(numbers) > 1 else None, currency, period


_RELOCATION = re.compile(
    r"relocat\w*|visa sponsor\w*|sponsor(?:ship)?\s+(?:a\s+|your\s+)?visa|work visa|"
    # «переезд» сам по себе слишком общий («железнодорожные переезды», «организовывать
    # переезды работников») — только явные предложения переезда
    r"релокац\w*|(?:помо\w+|содейств\w+)\s+(?:с|в|при)\s+переезд\w*|"
    r"(?:оплат\w+|компенс\w+|возмещ\w+)\s+(?:\w+\s+)?переезд\w*|переезд\w*\s+за\s+сч[её]т",
    re.I,
)
# «no relocation», «relocation is not provided», «не предоставляем релокацию»…
_NEGATED = re.compile(
    r"(?:\bno\b|\bnot\b|\bwithout\b|\bunable\b|\bcannot\b|\bcan't\b|\bdo not\b|\bdon't\b"
    r"|\bне\b|\bбез\b)"
    r"(?:\W+\w+){0,4}?\W+(?:relocat|visa|sponsor|релокац|переезд)"
    r"|(?:relocat\w*|visa sponsor\w*|релокац\w*)(?:\W+\w+){0,3}?\W+(?:not|не)\b",
    re.I,
)


def detect_relocation(*texts: str | None) -> bool:
    """Предлагают ли переезд (релокацию, визовую поддержку). Отрицания не считаются.

    Эвристика по тексту: у источников нет отдельного поля. Считаем «да», если есть хотя бы
    одно упоминание без отрицания рядом.
    """
    text = " ".join(t for t in texts if t)
    if not text:
        return False
    for match in _RELOCATION.finditer(text):
        window = text[max(0, match.start() - 60) : match.end() + 40]
        if not _NEGATED.search(window):
            return True
    return False
