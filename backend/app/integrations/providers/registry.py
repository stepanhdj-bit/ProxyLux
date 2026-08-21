"""Реестр поставщиков прокси (мультипровайдер).

Каждый провайдер — реализация ProviderInterface. Каталог магазина объединяет
позиции ВСЕХ сконфигурированных провайдеров; каждый товар/страна помечены
именем провайдера, и закупка идёт через своего поставщика.
"""
from __future__ import annotations

import logging

from app.core.config import get_settings
from app.integrations.providers.base import ProviderInterface
from app.integrations.providers.mock import MockProvider, MockWideProvider
from app.integrations.providers.proxy6 import Proxy6Provider
from app.integrations.providers.proxymania import ProxyManiaProvider

log = logging.getLogger("app.providers.registry")

_providers: dict[str, ProviderInterface] = {}


def build_provider(name: str, cfg: dict | None = None) -> ProviderInterface:
    cfg = cfg or {}
    settings = get_settings()
    if name == "proxymania":
        return ProxyManiaProvider(
            cfg.get("api_key") or settings.proxymania_api_key,
            base_url=cfg.get("base_url") or settings.proxymania_base_url,
            timeout=settings.provider_timeout_seconds,
            rate_limit_per_second=settings.provider_rate_limit_per_second,
        )
    if name == "mock":
        return MockProvider()
    if name == "mockwide":
        return MockWideProvider()
    if name in ("proxy6", "proxystore"):
        base = cfg.get("base_url") or (
            "https://proxy6.net/api" if name == "proxy6" else "https://proxy-store.com/api"
        )
        return Proxy6Provider(
            cfg.get("api_key", ""),
            base_url=base,
            timeout=settings.provider_timeout_seconds,
            rate_limit_per_second=settings.provider_rate_limit_per_second,
        )
    raise ValueError(f"unknown provider: {name!r}")


def get_provider(name: str | None = None) -> ProviderInterface:
    """Возвращает (кэшированный) провайдер. Без аргумента — первый сконфигурированный."""
    settings = get_settings()
    if name is None:
        name = settings.provider_configs[0]["name"]
    if name not in _providers:
        cfg = next((c for c in settings.provider_configs if c.get("name") == name), {})
        _providers[name] = build_provider(name, cfg)
    return _providers[name]


def configured_providers() -> list[ProviderInterface]:
    """Все сконфигурированные провайдеры (в порядке PROVIDERS)."""
    settings = get_settings()
    return [get_provider(c["name"]) for c in settings.provider_configs]


def set_provider(name: str, provider: ProviderInterface) -> None:
    """Переопределение (тесты/админ-переключение)."""
    _providers[name] = provider


def reset_providers() -> None:
    _providers.clear()
