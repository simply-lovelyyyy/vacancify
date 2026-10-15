"""Публичные API систем найма (ATS), через которые компании публикуют вакансии.

Сверено с документацией 2026-10-15:
- Greenhouse Job Board API: GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true,
  авторизация для GET не нужна (https://docs.greenhouse.io/job-board.html).
- Lever Postings API: GET https://api.lever.co/v0/postings/{site}?mode=json&skip=&limit=,
  ключ для чтения не нужен (https://github.com/lever/postings-api).
TODO: SmartRecruiters Posting API требует API key / OAuth — подключить, когда будет ключ.
TODO: Workable (apply.workable.com/api/v1/widget/accounts/{slug}) — описан только сторонними
      источниками, официальной документации нет; Huntflow, Potok, Talantix — публичного API
      без токена нет, их карьерные страницы покрывает JSON-LD-парсер, если там есть разметка.
"""

import html
import re
from datetime import UTC, datetime
from typing import Any

from app.core.http import PoliteClient
from app.domain.enums import Employment, SalaryPeriod, Schedule, WorkFormat
from app.sources.text import html_to_text, normalize_currency, parse_datetime, positive_int

GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
LEVER = "https://api.lever.co/v0/postings/{token}"
LEVER_PAGE = 100


async def fetch_greenhouse(client: PoliteClient, token: str) -> list[dict[str, Any]]:
    data = await client.get_json(GREENHOUSE.format(token=token), {"content": "true"})
    return list(data.get("jobs") or [])


async def fetch_lever(client: PoliteClient, token: str, limit: int) -> list[dict[str, Any]]:
    postings: list[dict[str, Any]] = []
    skip = 0
    while len(postings) < limit:
        page = await client.get_json(
            LEVER.format(token=token), {"mode": "json", "skip": skip, "limit": LEVER_PAGE}
        )
        if not page:
            break
        postings.extend(page)
        if len(page) < LEVER_PAGE:
            break
        skip += LEVER_PAGE
    return postings[:limit]


def split_location(value: str | None) -> tuple[str | None, set[WorkFormat]]:
    """«Remote, France» / «Санкт-Петербург, гибрид» → (город, форматы)."""
    if not value:
        return None, set()
    formats: set[WorkFormat] = set()
    if re.search(r"remote|удал[её]нн|дистанц", value, re.I):
        formats.add(WorkFormat.REMOTE)
    if re.search(r"hybrid|гибрид", value, re.I):
        formats.add(WorkFormat.HYBRID)
    parts = [p.strip() for p in re.split(r"[,;•|]", value) if p.strip()]
    noise = re.compile(r"^(remote|hybrid|гибрид|удал[её]нн\w*|офис|on-?site)$", re.I)
    city = next((p for p in parts if not noise.match(p)), None)
    return city, formats


def greenhouse_fields(job: dict[str, Any]) -> dict[str, Any]:
    location = (job.get("location") or {}).get("name")
    city, formats = split_location(location)
    published = parse_datetime(job.get("first_published")) or parse_datetime(job.get("updated_at"))
    return {
        "external_id": f"greenhouse:{job['id']}",
        "url": job.get("absolute_url"),
        "title": job.get("title"),
        "employer": job.get("company_name"),
        "city": city,
        "work_format": formats,
        # Greenhouse отдаёт content как экранированный HTML
        "description": html_to_text(html.unescape(job.get("content") or "")),
        "published_at": published,
    }


LEVER_COMMITMENT: list[tuple[str, Schedule | Employment]] = [
    ("intern", Employment.INTERNSHIP),
    ("part", Schedule.PART_TIME),
    ("full", Schedule.FULL_DAY),
    ("contract", Employment.GPH),
]
LEVER_WORKPLACE = {
    "remote": WorkFormat.REMOTE,
    "hybrid": WorkFormat.HYBRID,
    "onsite": WorkFormat.OFFICE,
    "on-site": WorkFormat.OFFICE,
}


def lever_fields(posting: dict[str, Any]) -> dict[str, Any]:
    categories = posting.get("categories") or {}
    city, formats = split_location(categories.get("location"))
    if wp := LEVER_WORKPLACE.get(str(posting.get("workplaceType") or "").lower()):
        formats.add(wp)
    schedule: set[Schedule] = set()
    employment: set[Employment] = set()
    commitment = str(categories.get("commitment") or "").lower()
    for keyword, mapped in LEVER_COMMITMENT:
        if keyword in commitment:
            (schedule if isinstance(mapped, Schedule) else employment).add(mapped)  # type: ignore[arg-type]
            break
    created = posting.get("createdAt")
    salary = posting.get("salaryRange") or {}
    interval = str(salary.get("interval") or "").lower()
    period = next(
        (
            p
            for key, p in (
                ("year", SalaryPeriod.YEAR),
                ("month", SalaryPeriod.MONTH),
                ("hour", SalaryPeriod.HOUR),
            )
            if key in interval
        ),
        None,
    )
    salary_from, salary_to = positive_int(salary.get("min")), positive_int(salary.get("max"))
    return {
        "external_id": f"lever:{posting['id']}",
        "url": posting.get("hostedUrl"),
        "title": posting.get("text"),
        "employer": None,
        "city": city,
        "country": str(posting["country"]).upper()
        if isinstance(posting.get("country"), str)
        else None,
        "work_format": formats,
        "schedule": schedule,
        "employment": employment,
        "description": html_to_text(posting.get("descriptionPlain") or posting.get("description")),
        "published_at": datetime.fromtimestamp(created / 1000, tz=UTC)
        if isinstance(created, int)
        else None,
        "salary_from": salary_from,
        "salary_to": salary_to,
        "salary_currency": normalize_currency(salary.get("currency"))
        if salary_from or salary_to
        else None,
        "salary_period": period if salary_from or salary_to else None,
    }
