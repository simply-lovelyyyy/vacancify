import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from app.core.config import Settings
from app.core.http import HttpPolicy, MemoryCache, PoliteClient
from app.sources.base import SourceAdapter
from app.sources.cities import CityDirectory, CityRef
from app.sources.registry import load_source_configs

FIXTURES = Path(__file__).parent / "fixtures"

CITIES = CityDirectory(
    [
        CityRef(
            None,
            "kazan",
            "Казань",
            "Республика Татарстан",
            external_ids={"hh": "88", "trudvsem": "1600000000000"},
        ),
        CityRef(
            None,
            "moscow",
            "Москва",
            "Москва",
            external_ids={"hh": "1", "trudvsem": "7700000000000"},
        ),
        CityRef(
            None,
            "surgut",
            "Сургут",
            "Ханты-Мансийский АО — Югра",
            external_ids={"hh": "1381", "trudvsem": "8600000000000"},
        ),
    ]
)


def fixture(path: str) -> Any:
    return json.loads((FIXTURES / path).read_text(encoding="utf-8"))


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "contact_email": "test@example.com",
        "hh_app_token": "test-token",
        "sources_config": FIXTURES / "sources.test.yaml",
    }
    return Settings(_env_file=None, **{**values, **overrides})  # type: ignore[call-arg]


async def _no_sleep(_: float) -> None:
    return None


def make_client(handler: Callable[[httpx.Request], httpx.Response], **policy: Any) -> PoliteClient:
    defaults: dict[str, Any] = {"min_interval_s": 0, "respect_robots": False}
    return PoliteClient(
        "VacancyHub/0.1 (test@example.com)",
        HttpPolicy(**{**defaults, **policy}),
        transport=httpx.MockTransport(handler),
        cache=MemoryCache(),
        sleep=_no_sleep,
    )


def make_adapter[A: SourceAdapter](
    cls: type[A],
    handler: Callable[[httpx.Request], httpx.Response] | None = None,
    *,
    cities: CityDirectory = CITIES,
    settings: Settings | None = None,
) -> A:
    settings = settings or make_settings()
    config = load_source_configs(settings.sources_config)[cls.name]

    def unexpected(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"unexpected request {request.url}")

    return cls(config, make_client(handler or unexpected), cities, settings)
