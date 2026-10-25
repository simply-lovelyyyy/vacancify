"""Тексты бота (HTML-разметка Telegram: <b>, <i>, <a>; остальное экранируем)."""

import re
from html import escape, unescape
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import City, MergedVacancy, SavedSearch
from app.domain.enums import CityScope
from app.domain.models import SearchCriteria

HELP = (
    "Я присылаю новые вакансии по поискам с сайта VacancyHub.\n\n"
    "Как подписаться: открой поиск на сайте и нажми «Следить в Telegram». "
    "Если после этого пришло это сообщение, а не «Готово!», — просто пришли мне код, "
    "который сайт покажет под кнопкой.\n\n"
    "/list — мои подписки\n"
    "/stop — отписаться от всего и удалить мои данные"
)
UNKNOWN_CODE = (
    "Не нашёл такой код. Скопируй его с сайта целиком — он из 16 знаков, например Jhg1d3QSbek570BO."
)
UNKNOWN_LINK = "Не нашёл такой поиск — возможно, ссылка устарела. Открой поиск на сайте ещё раз."
LIMIT = "У тебя уже {n} подписок — это максимум. Отпишись от лишних в /list."
EMPTY = "Подписок пока нет. Открой поиск на сайте и нажми «Следить в Telegram»."
STOPPED = "Готово: подписок больше нет, твой чат удалён из базы."
_FILTERS = ("experience", "schedule", "work_format", "employment")


def plural_ru(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


async def describe(session: AsyncSession, criteria: SearchCriteria) -> str:
    """«бариста · Казань · ещё 2 фильтра» — чтобы в списке подписок было понятно, что есть что."""
    if criteria.city == CityScope.REMOTE:
        place = "удалённо"
    elif criteria.city == CityScope.COUNTRY:
        place = "вся страна" if criteria.country == "RU" else f"вся страна ({criteria.country})"
    else:
        place = await session.scalar(select(City.name).where(City.slug == criteria.city)) or str(
            criteria.city
        )
    extra = sum(bool(getattr(criteria, f)) for f in _FILTERS)
    extra += bool(criteria.salary_from) + bool(criteria.relocation)
    parts = [criteria.q or "все вакансии", place]
    if extra:
        parts.append(f"ещё {extra} {plural_ru(extra, 'фильтр', 'фильтра', 'фильтров')}")
    return " · ".join(parts)


def subscribed(label: str) -> str:
    return (
        f"Готово! Буду присылать новые вакансии по поиску <b>{escape(label)}</b>.\n\n"
        "Проверяю раз в час и пишу, только когда появилось что-то новое. "
        "/list — подписки, /stop — отписаться от всего."
    )


def _money(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _salary(m: MergedVacancy) -> str | None:
    if m.salary_from is None and m.salary_to is None:
        return None
    sign = {"RUB": "₽", "USD": "$", "EUR": "€"}.get(
        m.salary_currency or "", m.salary_currency or ""
    )
    if m.salary_from and m.salary_to and m.salary_from != m.salary_to:
        text = f"{_money(m.salary_from)}–{_money(m.salary_to)}"
    elif m.salary_from:
        text = f"от {_money(m.salary_from)}"
    else:
        text = f"до {_money(m.salary_to or 0)}"
    return f"{text} {sign}".strip()


def digest(
    site_url: str, label: str, saved: SavedSearch, items: list[MergedVacancy], total: int
) -> str:
    word = plural_ru(total, "новая вакансия", "новые вакансии", "новых вакансий")
    lines = [f"🔔 <b>{total} {word}</b> · {escape(label)}", ""]
    for m in items:
        link = f'<a href="{escape(site_url)}/vacancy/{m.id}">{escape(m.title)}</a>'
        details = [x for x in (m.employer_name, _salary(m)) if x]
        lines.append(f"• {link}" + (f"\n   {escape(' · '.join(details))}" if details else ""))
    if total > len(items):
        lines += ["", f"…и ещё {total - len(items)}"]
    lines += [
        "",
        f'<a href="{escape(site_url)}/?{escape(saved.query)}">Открыть поиск на сайте →</a>',
    ]
    return "\n".join(lines)


def is_public_url(url: str) -> bool:
    """Telegram делает ссылки кликабельными и принимает URL-кнопки только с публичным доменом:
    http://localhost:3000 в сообщении остаётся текстом, а кнопка с ним — ошибка 400."""
    host = (urlsplit(url).hostname or "").lower()
    local = host in {"localhost", "127.0.0.1", "::1"} or host.endswith(
        (".localhost", ".local", ".test")
    )
    return "." in host and not local


def site_buttons(site_url: str, saved: SavedSearch) -> list[list[dict[str, str]]] | None:
    if not is_public_url(site_url):
        return None
    return [[{"text": "Открыть поиск на сайте →", "url": f"{site_url}/?{saved.query}"}]]


CAPTION_LIMIT = 1024  # подпись к фото: 0–1024 символа после разбора разметки (Bot API)


def visible_len(html_text: str) -> int:
    """Длина так, как её считает Telegram: без тегов и с раскрытыми &amp; и т. п."""
    return len(unescape(re.sub(r"<[^>]+>", "", html_text)))


def digest_caption(
    site_url: str, label: str, saved: SavedSearch, items: list[MergedVacancy], total: int
) -> str | None:
    """Дайджест, урезанный до подписи к картинке: убираем вакансии с конца, пока не влезет
    («…и ещё N» досчитывается сам). None — не влезает даже одна, отправим текстом."""
    for n in range(len(items), 0, -1):
        text = digest(site_url, label, saved, items[:n], total)
        if visible_len(text) <= CAPTION_LIMIT:
            return text
    return None
