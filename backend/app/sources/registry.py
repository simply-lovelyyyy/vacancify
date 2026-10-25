"""Реестр источников: sources.yaml + классы адаптеров → готовые к работе адаптеры."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import yaml

from app.core.config import Settings
from app.core.http import HttpPolicy, PoliteClient
from app.sources.apify import IndeedAdapter, LinkedInAdapter
from app.sources.base import (
    RobotsPolicy,
    SourceAdapter,
    SourceConfig,
    SourceMode,
    SourceStatus,
)
from app.sources.cities import CityDirectory
from app.sources.company_sites.adapter import CompanySitesAdapter
from app.sources.hh import HhAdapter
from app.sources.jooble import JoobleAdapter
from app.sources.remoteok import RemoteOkAdapter
from app.sources.superjob import SuperJobAdapter
from app.sources.trudvsem import TrudvsemAdapter

ADAPTER_CLASSES: dict[str, type[SourceAdapter]] = {
    HhAdapter.name: HhAdapter,
    TrudvsemAdapter.name: TrudvsemAdapter,
    RemoteOkAdapter.name: RemoteOkAdapter,
    SuperJobAdapter.name: SuperJobAdapter,
    CompanySitesAdapter.name: CompanySitesAdapter,
    JoobleAdapter.name: JoobleAdapter,
    IndeedAdapter.name: IndeedAdapter,
    LinkedInAdapter.name: LinkedInAdapter,
}


def load_source_configs(path: Path) -> dict[str, SourceConfig]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    defaults: dict[str, Any] = data.get("defaults", {})
    configs = {}
    for name, raw in data["sources"].items():
        merged = {**defaults, **raw}
        configs[name] = SourceConfig(
            name=name,
            status=SourceStatus(merged["status"]),
            mode=SourceMode(merged["mode"]),
            timeout_s=float(merged.get("timeout_s", 20)),
            min_interval_s=float(merged.get("min_interval_s", 1.0)),
            cache_ttl_s=int(merged.get("cache_ttl_s", 600)),
            max_results=int(merged.get("max_results", 500)),
            robots=RobotsPolicy(merged.get("robots", RobotsPolicy.RESPECT)),
            requires=tuple(merged.get("requires", ())),
            reason=merged.get("reason"),
            market=merged.get("market"),
        )
    return configs


def _has_env(settings: Settings, var: str) -> bool:
    return bool(getattr(settings, var.lower(), None) or os.environ.get(var))


@dataclass(frozen=True)
class SourceAvailability:
    name: str
    status: str  # active | disabled | not_configured | not_implemented
    detail: str | None = None


@dataclass
class SourceSet:
    adapters: list[SourceAdapter]
    availability: list[SourceAvailability]

    async def aclose(self) -> None:
        for adapter in self.adapters:
            await adapter.client.aclose()


def build_sources(
    settings: Settings,
    cities: CityDirectory,
    *,
    only: set[str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SourceSet:
    configs = load_source_configs(settings.sources_config)
    adapters: list[SourceAdapter] = []
    availability: list[SourceAvailability] = []
    for name, config in configs.items():
        if only is not None and name not in only:
            continue
        if config.status == SourceStatus.DISABLED:
            availability.append(SourceAvailability(name, "disabled", config.reason))
            continue
        adapter_cls = ADAPTER_CLASSES.get(name)
        if adapter_cls is None:
            availability.append(SourceAvailability(name, "not_implemented"))
            continue
        if config.status == SourceStatus.API_ONLY and adapter_cls.mode != SourceMode.API:
            availability.append(
                SourceAvailability(name, "disabled", "api_only, а адаптер не через API")
            )
            continue
        missing = [var for var in config.requires if not _has_env(settings, var)]
        if missing:
            availability.append(
                SourceAvailability(name, "not_configured", f"нет {', '.join(missing)}")
            )
            continue
        policy = HttpPolicy(
            timeout_s=config.timeout_s,
            min_interval_s=config.min_interval_s,
            cache_ttl_s=config.cache_ttl_s,
            respect_robots=config.robots == RobotsPolicy.RESPECT,
        )
        client = PoliteClient(settings.user_agent, policy, transport=transport)
        adapters.append(adapter_cls(config, client, cities, settings))
        availability.append(SourceAvailability(name, "active"))
    return SourceSet(adapters, availability)
