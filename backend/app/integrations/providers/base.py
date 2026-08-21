"""Абстракция поставщика прокси.

Основная система зависит только от этого интерфейса — подключение нового
поставщика (например, Proxy6, ProxyStore) не требует изменения магазина.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol, runtime_checkable

from app.utils.money import pro_rata_monthly_price


@dataclass(frozen=True)
class CountryInfo:
    code: str                       # код страны поставщика: r4 / s4 / ru …
    name: str
    type: str                       # ipv4 | ipv6
    tier_edges: tuple[int | None, ...]  # верхние границы тиров (None = без лимита)
    prices: tuple[Decimal, ...]         # цена за 1 прокси/месяц по тирам (выровнено с tier_edges)

    def price_for(self, count: int) -> Decimal:
        for edge, price in zip(self.tier_edges, self.prices):
            if edge is None or count <= edge:
                return price
        return self.prices[-1]


def price_for_tier(country: CountryInfo, count: int, period_days: int) -> Decimal:
    """Оценка стоимости: месячная цена по тиру × количество × доля периода.

    ВАЖНО: это оценка для отображения. Авторитетная сумма возвращается
    поставщиком в ответе buy/renew (`sum`) и используется для расчётов.
    """
    monthly = country.price_for(count)
    return pro_rata_monthly_price(monthly * count, period_days)


def store_type_to_provider_type(provider_name: str, store_type: str) -> str:
    """Маппинг типа магазина (ipv4/ipv4_shared/ipv6) на тип, который понимает провайдер.

    ProxyMania и mock различают shared по коду страны (s4), а тип buy — только
    ipv4/ipv6. proxy6 использует свой version-код (3=shared) — тип передаётся как есть.
    """
    if provider_name in ("proxymania", "mock", "mockwide"):
        return "ipv4" if store_type in ("ipv4", "ipv4_shared") else "ipv6"
    return store_type


@dataclass(frozen=True)
class ProxyInfo:
    id: str
    ip: str | None
    http: str | None
    socks: str | None
    username: str
    password: str
    comment: str
    expire: str | None = None
    ip_auth: bool = False
    ip_auth_addr: str = ""
    status: int = 0
    country: str = ""


@dataclass(frozen=True)
class PurchaseResult:
    purchase_id: str
    sum: Decimal


@dataclass(frozen=True)
class RenewResult:
    transaction_id: str
    sum: Decimal
    period: int


@runtime_checkable
class ProviderInterface(Protocol):
    name: str
    currency: str = "RUB"  # валюта цен поставщика (для админки/аналитики)

    async def get_balance(self) -> Decimal: ...

    async def list_countries(self, type: str | None = None) -> list[CountryInfo]: ...

    async def get_availability(self, country: str, type: str | None = None) -> int: ...

    async def estimate_price(self, country: str, type: str, count: int, period: int) -> Decimal: ...

    async def buy(
        self, *, country: str, type: str, count: int, period: int,
        protocol: str, comment: str | None = None,
    ) -> PurchaseResult: ...

    async def list_proxies(self, filter: str | None = None, extended: bool = True) -> list[ProxyInfo]: ...

    async def renew(
        self, ids: list[str], *, type: str, country: str | None = None, period: int = 30,
    ) -> RenewResult: ...

    async def set_comment(self, ids: list[str], *, type: str, comment: str) -> None: ...

    async def replace_proxies(self, ids: list[str]) -> None: ...

    async def set_ip_auth(self, ids: list[str], *, type: str, status: str, ip: str) -> None: ...
