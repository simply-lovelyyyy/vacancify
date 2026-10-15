"""Универсальный парсер вакансий с сайтов компаний: schema.org/JobPosting в JSON-LD.

Многие карьерные сайты и ATS размечают вакансии JobPosting для Google for Jobs —
это самый надёжный и «разрешённый» способ взять структурированные данные со страницы.
https://schema.org/JobPosting

Здесь только чистые функции (HTML → данные), без сети — их легко тестировать на фикстурах.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin, urlsplit

from app.domain.enums import Employment, Experience, SalaryPeriod, Schedule, WorkFormat
from app.sources.text import html_to_text, normalize_currency, parse_datetime, positive_int

_LD_SCRIPT = re.compile(
    r"<script[^>]+type\s*=\s*[\"']application/ld\+json[^\"']*[\"'][^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)
_HREF = re.compile(r"<a\s[^>]*href\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
_SITEMAP_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)
# URL похож на страницу вакансии: /vacancy/123, /jobs/python-dev, /careers/…/position
VACANCY_URL = re.compile(r"/(vacanc|vakans|вакан|jobs?/|careers?/.+/|positions?/|openings?/)", re.I)


def _types(obj: dict[str, Any]) -> set[str]:
    t = obj.get("@type")
    return (
        {t}
        if isinstance(t, str)
        else {x for x in t if isinstance(x, str)}
        if isinstance(t, list)
        else set()
    )


def _walk(node: Any) -> list[dict[str, Any]]:
    """Все объекты JobPosting внутри JSON-LD: напрямую, в @graph, в ItemList, в списках."""
    found: list[dict[str, Any]] = []
    if isinstance(node, list):
        for item in node:
            found.extend(_walk(item))
    elif isinstance(node, dict):
        if "JobPosting" in _types(node):
            found.append(node)
            return found
        for key in ("@graph", "itemListElement", "item", "mainEntity"):
            if key in node:
                found.extend(_walk(node[key]))
    return found


def extract_job_postings(html: str) -> list[dict[str, Any]]:
    postings: list[dict[str, Any]] = []
    for raw in _LD_SCRIPT.findall(html):
        text = raw.strip().removeprefix("<!--").removesuffix("-->").strip()
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # нередко в JSON-LD попадают управляющие символы из описаний — пробуем терпимее
            try:
                data = json.loads(re.sub(r"[\x00-\x1f]", " ", text))
            except json.JSONDecodeError:
                continue
        postings.extend(_walk(data))
    return postings


def vacancy_links(html: str, page_url: str, limit: int = 50) -> list[str]:
    """Ссылки на страницы вакансий того же сайта (эвристика по URL)."""
    host = urlsplit(page_url).netloc
    links: list[str] = []
    for href in _HREF.findall(html):
        url = urljoin(page_url, href.strip())
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or parts.netloc != host:
            continue
        if url.rstrip("/") == page_url.rstrip("/") or not VACANCY_URL.search(parts.path):
            continue
        clean = parts._replace(fragment="").geturl()
        if clean not in links:
            links.append(clean)
        if len(links) >= limit:
            break
    return links


def sitemap_urls(xml: str) -> list[str]:
    return _SITEMAP_LOC.findall(xml)


# --- JobPosting → наши поля --------------------------------------------------------------

EMPLOYMENT_TYPES: dict[str, tuple[Schedule | None, Employment | None]] = {
    "FULL_TIME": (Schedule.FULL_DAY, None),
    "PART_TIME": (Schedule.PART_TIME, None),
    "CONTRACTOR": (None, Employment.GPH),
    "INTERN": (None, Employment.INTERNSHIP),
    "TEMPORARY": (None, None),
    "PER_DIEM": (None, None),
    "VOLUNTEER": (None, None),
    "OTHER": (None, None),
}
SALARY_UNITS = {"HOUR": SalaryPeriod.HOUR, "MONTH": SalaryPeriod.MONTH, "YEAR": SalaryPeriod.YEAR}
COUNTRY_NAMES = {"россия": "RU", "russia": "RU", "российская федерация": "RU", "рф": "RU"}


@dataclass
class ParsedPosting:
    title: str
    url: str | None
    identifier: str | None
    employer: str | None
    city: str | None
    country: str | None
    remote: bool
    description: str | None
    published_at: datetime | None
    valid_through: datetime | None
    salary_from: int | None = None
    salary_to: int | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriod | None = None
    experience: Experience | None = None
    schedule: set[Schedule] = field(default_factory=set)
    employment: set[Employment] = field(default_factory=set)
    unknown: dict[str, set[str]] = field(default_factory=dict)


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else value


def _name(value: Any) -> str | None:
    value = _first(value)
    if isinstance(value, dict):
        value = value.get("name")
    return str(value).strip() if isinstance(value, str | int) and str(value).strip() else None


def _country(value: Any) -> str | None:
    name = _name(value)
    if not name:
        return None
    if re.fullmatch(r"[A-Za-z]{2}", name):
        return name.upper()
    return COUNTRY_NAMES.get(name.lower())


def _experience(value: Any) -> Experience | None:
    if isinstance(value, dict):
        months = positive_int(value.get("monthsOfExperience"))
        if value.get("monthsOfExperience") in (0, "0"):
            return Experience.NONE
        if months is None:
            return None
        if months < 12:
            return Experience.LT_1
        if months < 36:
            return Experience.Y1_3
        if months < 72:
            return Experience.Y3_6
        return Experience.Y6_PLUS
    if isinstance(value, str) and re.search(r"без опыта|no experience|not required", value, re.I):
        return Experience.NONE
    return None


def parse_job_posting(obj: dict[str, Any]) -> ParsedPosting | None:
    title = html_to_text(_name(obj.get("title")) or _name(obj.get("name")))
    if not title:
        return None
    parsed = ParsedPosting(
        title=title,
        url=obj.get("url") if isinstance(obj.get("url"), str) else None,
        identifier=None,
        employer=_name(obj.get("hiringOrganization")),
        city=None,
        country=None,
        remote=False,
        description=html_to_text(
            obj.get("description") if isinstance(obj.get("description"), str) else None
        ),
        published_at=parse_datetime(str(obj.get("datePosted") or "")),
        valid_through=parse_datetime(str(obj.get("validThrough") or "")),
    )
    ident = obj.get("identifier")
    parsed.identifier = (
        str(ident.get("value"))
        if isinstance(ident, dict) and ident.get("value")
        else (str(ident) if isinstance(ident, str | int) else None)
    )

    location = _first(obj.get("jobLocation"))
    address = location.get("address") if isinstance(location, dict) else None
    if isinstance(address, dict):
        parsed.city = _name(address.get("addressLocality"))
        parsed.country = _country(address.get("addressCountry"))
    elif isinstance(address, str):
        parsed.city = address.split(",")[0].strip() or None
    location_type = obj.get("jobLocationType")
    parsed.remote = "TELECOMMUTE" in (
        location_type if isinstance(location_type, list) else [location_type]
    )

    salary = obj.get("baseSalary")
    if isinstance(salary, dict):
        value = salary.get("value")
        if isinstance(value, dict):
            parsed.salary_from = positive_int(value.get("minValue") or value.get("value"))
            parsed.salary_to = positive_int(value.get("maxValue"))
            unit = str(value.get("unitText") or "").upper()
            parsed.salary_period = SALARY_UNITS.get(unit)
            if unit and unit not in SALARY_UNITS:
                parsed.unknown.setdefault("salary_unit", set()).add(unit)
        else:
            parsed.salary_from = positive_int(value)
        if parsed.salary_from or parsed.salary_to:
            parsed.salary_currency = normalize_currency(salary.get("currency"))
        if parsed.salary_period is None and (parsed.salary_from or parsed.salary_to):
            parsed.salary_period = SalaryPeriod.MONTH if parsed.salary_currency == "RUB" else None

    types = obj.get("employmentType")
    for t in types if isinstance(types, list) else [types] if types else []:
        key = str(t).upper().replace("-", "_").replace(" ", "_")
        if key in EMPLOYMENT_TYPES:
            sched, empl = EMPLOYMENT_TYPES[key]
            if sched:
                parsed.schedule.add(sched)
            if empl:
                parsed.employment.add(empl)
        else:
            parsed.unknown.setdefault("employmentType", set()).add(str(t))

    parsed.experience = _experience(obj.get("experienceRequirements"))
    return parsed


def is_expired(p: ParsedPosting, now: datetime | None = None) -> bool:
    return p.valid_through is not None and p.valid_through < (now or datetime.now(UTC))


def remote_from_text(*values: str | None) -> bool:
    return any(v and re.search(r"remote|удал[её]нн|дистанц", v, re.I) for v in values)


def work_formats(p: ParsedPosting) -> set[WorkFormat]:
    return {WorkFormat.REMOTE} if p.remote else set()
