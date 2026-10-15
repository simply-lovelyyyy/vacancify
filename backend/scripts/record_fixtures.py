"""Записать живые ответы источников в tests/fixtures (контакты рекрутеров вычищаются).

uv run python scripts/record_fixtures.py hh        # нужен HH_APP_TOKEN в .env
"""

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.http import HttpPolicy, PoliteClient
from app.sources.base import PERSONAL_DATA_KEYS

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if k not in PERSONAL_DATA_KEYS}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


async def record_hh() -> None:
    settings = get_settings()
    if not settings.hh_app_token:
        sys.exit("нет HH_APP_TOKEN в backend/.env")
    client = PoliteClient(settings.user_agent, HttpPolicy(cache_ttl_s=0))
    try:
        data = await client.get_json(
            "https://api.hh.ru/vacancies",
            {"area": "88", "per_page": 50, "order_by": "publication_time"},
            headers={"Authorization": f"Bearer {settings.hh_app_token}"},
            use_cache=False,
        )
    finally:
        await client.aclose()
    path = FIXTURES / "hh" / "search_live.json"
    path.write_text(json.dumps(scrub(data), ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{path}: {len(data.get('items', []))} вакансий")


if __name__ == "__main__":
    targets = {"hh": record_hh}
    if len(sys.argv) != 2 or sys.argv[1] not in targets:
        sys.exit(f"usage: record_fixtures.py {{{'|'.join(targets)}}}")
    asyncio.run(targets[sys.argv[1]]())
