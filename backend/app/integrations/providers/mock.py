"""MockProvider — детерминированный поставщик для разработки и тестов.

Повторяет контракт ProxyMania (те же типы данных/ошибки), но работает в памяти.
Используется, пока не подключён реальный PROXYMANIA_API_KEY (PROVIDER_NAME=mock).
Поддерживает инъекцию отказов для тестирования retry/идемпотентности.
"""
from __future__ import annotations

import uuid
from decimal import Decimal

from app.core.config import Settings
from app.integrations.providers.base import (
    CountryInfo,
    ProxyInfo,
    ProviderInterface,
    PurchaseResult,
    RenewResult,
    price_for_tier,
)
from app.integrations.providers.errors import (
    ProviderInsufficientFunds,
    ProviderNotEnoughProxies,
    ProviderPermanentError,
    ProviderTemporaryError,
)
from app.utils.money import round_money

_IPV4_EDGES = (99, None)
_IPV6_EDGES = (9, 99, 199, 299, 399, 499, None)


class MockProvider(ProviderInterface):
    name = "mock"
    currency = "RUB"

    def __init__(
        self,
        *,
        balance: Decimal | str = "100000",
        availability: int = 500,
        catalog: dict[tuple[str, str], CountryInfo] | None = None,
    ):
        self._balance = Decimal(balance)
        self._availability = availability
        self._catalog = catalog if catalog is not None else self._default_catalog()
        self._proxies: dict[str, list[ProxyInfo]] = {}  # purchase_id -> proxies
        self._proxy_index: dict[str, ProxyInfo] = {}     # proxy id -> info
        self.fail_next: dict[str, int] = {}              # method -> оставшиеся отказы

    @staticmethod
    def _default_catalog() -> dict[tuple[str, str], CountryInfo]:
        # Каталог полностью выровнен с реальным API ProxyMania (проверено 2026-08-20):
        # IPv4: Россия dedicated (r4), Россия shared (s4), Турция (t4).
        # IPv6: 6 российских подсетей — /32, /48, ротации /29, /29new, /32, /48.
        ipv6_plain = tuple(Decimal(str(p)) for p in (20, 15, 10, 8, 7, 6, 5))
        ipv6_rot_35 = tuple(Decimal(str(p)) for p in (35, 30, 20, 16, 14, 12, 10))
        ipv6_rot_48 = tuple(Decimal(str(p)) for p in (25, 20, 15, 13, 10, 9, 8))
        return {
            ("ipv4", "r4"): CountryInfo("r4", "Россия IPv4", "ipv4", _IPV4_EDGES,
                                         (Decimal("119"), Decimal("99"))),
            ("ipv4", "s4"): CountryInfo("s4", "Россия IPv4 SHARED", "ipv4", _IPV4_EDGES,
                                        (Decimal("35"), Decimal("30"))),
            ("ipv4", "t4"): CountryInfo("t4", "Турция", "ipv4", _IPV4_EDGES,
                                        (Decimal("120"), Decimal("99"))),
            ("ipv6", "r3"): CountryInfo("r3", "Россия (/32 подсеть)", "ipv6", _IPV6_EDGES, ipv6_plain),
            ("ipv6", "r2"): CountryInfo("r2", "Россия (/48 подсеть)", "ipv6", _IPV6_EDGES, ipv6_plain),
            ("ipv6", "r9"): CountryInfo("r9", "Россия (ротация /29)", "ipv6", _IPV6_EDGES, ipv6_rot_35),
            ("ipv6", "r1"): CountryInfo("r1", "Россия (ротация /29new)", "ipv6", _IPV6_EDGES, ipv6_rot_35),
            ("ipv6", "r8"): CountryInfo("r8", "Россия (ротация /32)", "ipv6", _IPV6_EDGES, ipv6_rot_35),
            ("ipv6", "rx"): CountryInfo("rx", "Россия (ротация /48)", "ipv6", _IPV6_EDGES, ipv6_rot_48),
        }

    @classmethod
    def from_settings(cls, settings: Settings) -> "MockProvider":
        return cls()

    # ------------------------------------------------------------- helpers

    def _maybe_fail(self, method: str) -> None:
        remaining = self.fail_next.get(method, 0)
        if remaining > 0:
            self.fail_next[method] = remaining - 1
            raise ProviderTemporaryError(f"mock {method}: injected transient failure")

    def _get_country(self, type: str, code: str) -> CountryInfo:
        info = self._catalog.get((type, code))
        if info is None:
            raise ProviderPermanentError(
                f"mock: country {code!r} not found for type {type!r}", code="country not found"
            )
        return info

    # ------------------------------------------------------------- API

    async def get_balance(self) -> Decimal:
        self._maybe_fail("get_balance")
        return self._balance

    async def list_countries(self, type: str | None = None) -> list[CountryInfo]:
        self._maybe_fail("list_countries")
        if type:
            return [c for (t, _), c in self._catalog.items() if t == type]
        return list(self._catalog.values())

    async def get_availability(self, country: str, type: str | None = None) -> int:
        self._maybe_fail("get_availability")
        return self._availability

    async def estimate_price(self, country: str, type: str, count: int, period: int) -> Decimal:
        info = self._get_country(type, country)
        return round_money(price_for_tier(info, count, period))

    async def buy(
        self, *, country: str, type: str, count: int, period: int,
        protocol: str, comment: str | None = None,
    ) -> PurchaseResult:
        self._maybe_fail("buy")
        if count <= 0:
            raise ProviderPermanentError("mock: invalid count", code="error count")
        if count > self._availability:
            raise ProviderNotEnoughProxies(
                "mock: not enough proxies", available=self._availability, requested=count
            )
        total = round_money(await self.estimate_price(country, type, count, period))
        if total > self._balance:
            raise ProviderInsufficientFunds(
                "mock: insufficient funds", required=total, balance=self._balance
            )
        self._balance = round_money(self._balance - total)
        self._availability -= count

        purchase_id = str(uuid.uuid4())
        proxies = [
            ProxyInfo(
                id=str(uuid.uuid4()),
                ip=f"198.51.100.{i + 1}" if type == "ipv4" else f"2001:db8::{i + 1}",
                http=f"198.51.100.{i + 1}:8080" if type == "ipv4" else None,
                socks=f"198.51.100.{i + 1}:1080" if type == "ipv4" else None,
                username=f"u{count}_{i}",
                password="mockpass",
                comment=purchase_id,
                country=country,
            )
            for i in range(count)
        ]
        self._proxies[purchase_id] = proxies
        for p in proxies:
            self._proxy_index[p.id] = p
        return PurchaseResult(purchase_id=purchase_id, sum=total)

    async def list_proxies(self, filter: str | None = None, extended: bool = True) -> list[ProxyInfo]:
        self._maybe_fail("list_proxies")
        if filter:
            return self._proxies.get(filter, [])
        return list(self._proxy_index.values())

    async def renew(
        self, ids: list[str], *, type: str, country: str | None = None, period: int = 30,
    ) -> RenewResult:
        self._maybe_fail("renew")
        if not ids:
            raise ProviderPermanentError("mock: proxy ids not specified", code=4)
        monthly_total = Decimal("0")
        for pid in ids:
            info = self._proxy_index.get(pid)
            if info is None:
                raise ProviderPermanentError("mock: user check fail", code=4)
            country_info = self._get_country(type, country or info.country)
            monthly_total += country_info.price_for(1)
        total = round_money(monthly_total * (Decimal(period) / Decimal(30)))
        if total > self._balance:
            raise ProviderInsufficientFunds("mock: insufficient funds", required=total, balance=self._balance)
        self._balance = round_money(self._balance - total)
        return RenewResult(transaction_id=str(uuid.uuid4()), sum=total, period=period)

    async def set_comment(self, ids: list[str], *, type: str, comment: str) -> None:
        self._maybe_fail("set_comment")

    async def replace_proxies(self, ids: list[str]) -> None:
        self._maybe_fail("replace_proxies")

    async def set_ip_auth(self, ids: list[str], *, type: str, status: str, ip: str) -> None:
        self._maybe_fail("set_ipauth")


class MockWideProvider(ProviderInterface):
    """Демо-провайдер с широкой географией (заглушка второго поставщика).

    Используется, чтобы показать мультипровайдерный каталог до подключения
    реального ключа поставщика с широкой географией (Proxy6Provider).
    """
    name = "mockwide"
    currency = "RUB"

    _WIDE_IPV4: dict[str, str] = {
        "us": "United States", "de": "Germany", "gb": "United Kingdom",
        "fr": "France", "nl": "Netherlands", "ca": "Canada",
        "jp": "Japan", "sg": "Singapore", "se": "Sweden", "pl": "Poland",
    }
    _WIDE_IPV6: dict[str, str] = {
        "us": "United States", "de": "Germany", "gb": "United Kingdom",
        "fr": "France", "nl": "Netherlands", "jp": "Japan", "sg": "Singapore",
    }

    def __init__(self, *, balance: Decimal | str = "50000", availability: int = 300):
        self._balance = Decimal(balance)
        self._availability = availability
        self.fail_next: dict[str, int] = {}
        self._proxies: dict[str, list[ProxyInfo]] = {}

    def _maybe_fail(self, method: str) -> None:
        remaining = self.fail_next.get(method, 0)
        if remaining > 0:
            self.fail_next[method] = remaining - 1
            raise ProviderTemporaryError(f"mockwide {method}: injected failure")

    async def get_balance(self) -> Decimal:
        return self._balance

    async def list_countries(self, type: str | None = None) -> list[CountryInfo]:
        result: list[CountryInfo] = []
        for code, name in self._WIDE_IPV4.items():
            if type in (None, "ipv4"):
                result.append(CountryInfo(code, name, "ipv4", (None,), (Decimal("95"),)))
        for code, name in self._WIDE_IPV6.items():
            if type in (None, "ipv6"):
                result.append(CountryInfo(code, name, "ipv6", (None,), (Decimal("8"),)))
        return result

    async def get_availability(self, country: str, type: str | None = None) -> int:
        return self._availability

    async def estimate_price(self, country: str, type: str, count: int, period: int) -> Decimal:
        base = Decimal("95") if type in ("ipv4", "ipv4_shared") else Decimal("8")
        return round_money(base * count * (Decimal(period) / Decimal(30)))

    async def buy(self, *, country, type, count, period, protocol, comment=None) -> PurchaseResult:
        self._maybe_fail("buy")
        if count > self._availability:
            raise ProviderNotEnoughProxies("mockwide: not enough proxies",
                                           available=self._availability, requested=count)
        total = round_money(await self.estimate_price(country, type, count, period))
        if total > self._balance:
            raise ProviderInsufficientFunds("mockwide: insufficient funds",
                                            required=total, balance=self._balance)
        self._balance = round_money(self._balance - total)
        self._availability -= count
        pid = f"w{uuid.uuid4().hex[:12]}"
        ip_prefix = "203.0.113" if type in ("ipv4", "ipv4_shared") else "2001:db8:2"
        proxies = [
            ProxyInfo(
                id=f"wid-{uuid.uuid4().hex[:10]}",
                ip=f"{ip_prefix}.{i + 1}" if ":" not in ip_prefix else f"{ip_prefix}::{i + 1}",
                http=f"{ip_prefix}.{i + 1}:8080" if ":" not in ip_prefix else None,
                socks=f"{ip_prefix}.{i + 1}:1080" if ":" not in ip_prefix else None,
                username=f"wu{count}_{i}",
                password="widepass",
                comment=pid,
                country=country,
            )
            for i in range(count)
        ]
        self._proxies[pid] = proxies
        return PurchaseResult(purchase_id=pid, sum=total)

    async def list_proxies(self, filter: str | None = None, extended: bool = True) -> list[ProxyInfo]:
        if filter:
            return self._proxies.get(filter, [])
        return [p for group in self._proxies.values() for p in group]

    async def renew(self, ids, *, type, country=None, period=30) -> RenewResult:
        return RenewResult(transaction_id=str(uuid.uuid4()), sum=Decimal("0"), period=period)

    async def set_comment(self, ids, *, type, comment) -> None:
        pass

    async def replace_proxies(self, ids) -> None:
        pass

    async def set_ip_auth(self, ids, *, type, status, ip) -> None:
        pass
