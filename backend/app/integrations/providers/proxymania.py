"""ProxyManiaProvider — реализация строго по официальной документации.

Источник: https://proxymania.su/devapi (проверено). База: https://proxymania.su/api/
API-ключ передаётся в пути URL → только серверные вызовы, ключ не логируется.

Особенности, учтённые в реализации:
- метод наличия называется `get_freeproxys` (с «s» на конце) — именно так в доке;
- `balance` возвращается строкой; `get_freeproxys` — числом;
- у покупки нет параметра комментария: провайдер сам проставляет `purchase_id`
  как comment — по нему мы и ищем выданные прокси (filter=purchase_id);
- IPv6 выдаётся асинхронно → polling `get_proxies?filter=purchase_id` каждые ~30 с;
- rate limits не задокументированы → консервативный клиентский throttle.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from decimal import Decimal

import httpx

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
    ProviderAuthError,
    ProviderInsufficientFunds,
    ProviderNotEnoughProxies,
    ProviderPermanentError,
    ProviderTransportError,
)
from app.utils.money import to_decimal

log = logging.getLogger("app.providers.proxymania")

# Тиры IPv4/IPv6 (по документации).
_IPV4_TIER_EDGES = (99, None)
_IPV6_TIER_EDGES = (9, 99, 199, 299, 399, 499, None)

# Периоды (дни), допустимые для покупки.
_IPV4_PERIODS = {30, 60, 90, 180}
_IPV6_PERIODS = {3, 7, 14, 30, 60, 90, 180}
_RENEW_PERIODS = {30, 60, 90, 180, 360}

# Временные коды ошибок (допустим retry).
_TRANSIENT_STR_CODES = {"no available proxies", "not enough proxies"}


class ProxyManiaProvider(ProviderInterface):
    name = "proxymania"
    currency = "RUB"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://proxymania.su/api",
        timeout: float = 15.0,
        rate_limit_per_second: float = 2.0,
        client: httpx.AsyncClient | None = None,
    ):
        if not api_key:
            raise ValueError("PROXYMANIA_API_KEY is required for ProxyManiaProvider")
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._min_interval = 1.0 / rate_limit_per_second if rate_limit_per_second > 0 else 0.0
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(timeout))
        self._owns_client = client is None
        self._rate_lock = asyncio.Lock()
        self._last_request_at = 0.0

    @classmethod
    def from_settings(cls, settings: Settings) -> "ProxyManiaProvider":
        return cls(
            settings.proxymania_api_key,
            base_url=settings.proxymania_base_url,
            timeout=settings.provider_timeout_seconds,
            rate_limit_per_second=settings.provider_rate_limit_per_second,
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "ProxyManiaProvider":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    # ------------------------------------------------------------------ HTTP

    async def _throttle(self) -> None:
        if self._min_interval <= 0:
            return
        async with self._rate_lock:
            now = time.monotonic()
            wait = self._last_request_at + self._min_interval - now
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request_at = time.monotonic()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        data: dict | None = None,
    ) -> object:
        await self._throttle()
        url = f"{self._base_url}/{path}"
        # В лог — только метод + endpoint БЕЗ ключа (ключ находится в path).
        try:
            resp = await self._client.request(method, url, params=params, data=data)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ProviderTransportError(f"proxymania transport error: {exc}") from exc

        endpoint = path.split("/", 1)[0] if "/" in path else path
        if resp.status_code in {429, 500, 502, 503, 504}:
            raise ProviderTransportError(
                f"proxymania {endpoint} HTTP {resp.status_code}",
                code=resp.status_code,
                provider=self.name,
            )
        if resp.status_code in {400, 401, 403, 404}:
            raise ProviderPermanentError(
                f"proxymania {endpoint} HTTP {resp.status_code}",
                code=resp.status_code,
                provider=self.name,
            )

        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderTransportError(f"proxymania {endpoint}: non-JSON response") from exc

        self._raise_for_error(endpoint, payload)
        return payload

    def _raise_for_error(self, endpoint: str, payload: object) -> None:
        """Маппинг ошибок поставщика на нашу иерархию.

        Успешные ответы не содержат поля `code` (или содержат status=ok) —
        обрабатываются до вызова этого метода.
        """
        if not isinstance(payload, dict) or "code" not in payload:
            return
        code = payload.get("code")
        msg = str(payload.get("msg") or code)

        if code == 1:
            raise ProviderAuthError(
                f"proxymania {endpoint}: invalid API key", code=code, provider=self.name
            )
        if code == "insufficient funds" or code == 3:
            raise ProviderInsufficientFunds(
                f"proxymania {endpoint}: insufficient funds",
                code=code,
                provider=self.name,
                required=_maybe_decimal(payload.get("required")),
                balance=_maybe_decimal(payload.get("balance")),
            )
        if code in _TRANSIENT_STR_CODES:
            raise ProviderNotEnoughProxies(
                f"proxymania {endpoint}: {msg}",
                code=code,
                provider=self.name,
                available=_maybe_int(payload.get("available")),
                requested=_maybe_int(payload.get("requested")),
            )
        # Всё остальное — постоянные ошибки (неверные параметры, страна и т.д.).
        raise ProviderPermanentError(
            f"proxymania {endpoint}: {msg}", code=code, provider=self.name
        )

    # ------------------------------------------------------------- API методы

    async def get_balance(self) -> Decimal:
        payload = await self._request("GET", f"get_balance/{self._api_key}/")
        assert isinstance(payload, dict)
        return to_decimal(payload["balance"])

    async def list_countries(self, type: str | None = None) -> list[CountryInfo]:
        params = {"type": type} if type else None
        payload = await self._request("GET", f"get_countries/{self._api_key}", params=params)
        if not isinstance(payload, list):
            raise ProviderTransportError("proxymania get_countries: unexpected response shape")
        result: list[CountryInfo] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            # Живой API возвращает явное поле `type`; фолбэк — по ключам цен.
            item_type = item.get("type") or (
                "ipv4" if "price_ipv4" in item else "ipv6" if "price_ipv6" in item else None
            )
            if item_type == "ipv4":
                result.append(CountryInfo(
                    code=str(item["alpha2"]), name=str(item.get("name", "")), type="ipv4",
                    tier_edges=_IPV4_TIER_EDGES,
                    prices=(to_decimal(item["price_ipv4"]), to_decimal(item["price_ipv4_2"])),
                ))
            elif item_type == "ipv6":
                prices = tuple(
                    to_decimal(item[f"price_ipv6{i}"]) for i in ([""] + [f"_{n}" for n in range(2, 8)])
                    if f"price_ipv6{i}" in item
                )
                result.append(CountryInfo(
                    code=str(item["alpha2"]), name=str(item.get("name", "")), type="ipv6",
                    tier_edges=_IPV6_TIER_EDGES[: len(prices)],
                    prices=prices,
                ))
        return result

    async def get_availability(self, country: str, type: str | None = None) -> int:
        payload = await self._request(
            "GET", f"get_freeproxys/{self._api_key}", params={"country": country}
        )
        return int(payload)

    async def estimate_price(self, country: str, type: str, count: int, period: int) -> Decimal:
        countries = await self.list_countries(type)
        info = _find_country(countries, country)
        return price_for_tier(info, count, period)

    async def buy(
        self, *, country: str, type: str, count: int, period: int,
        protocol: str, comment: str | None = None,
    ) -> PurchaseResult:
        self._validate_purchase(type, period)
        params = {
            "country": country,
            "count": count,
            "type": type,
            "period": period,
            "protocol": protocol,
        }
        payload = await self._request("GET", f"buy_proxies/{self._api_key}", params=params)
        assert isinstance(payload, dict)
        return PurchaseResult(
            purchase_id=str(payload["purchase_id"]),
            sum=to_decimal(payload["sum"]),
        )

    async def list_proxies(self, filter: str | None = None, extended: bool = True) -> list[ProxyInfo]:
        params: dict = {"extended": 1 if extended else 0}
        if filter:
            params["filter"] = filter
        payload = await self._request("GET", f"get_proxies/{self._api_key}/", params=params)
        if not isinstance(payload, list):
            raise ProviderTransportError("proxymania get_proxies: unexpected response shape")
        return [_parse_proxy(item) for item in payload if isinstance(item, dict)]

    async def renew(
        self, ids: list[str], *, type: str, country: str | None = None, period: int = 30,
    ) -> RenewResult:
        if not ids:
            raise ProviderPermanentError("proxymania renew: proxy ids not specified", code=4)
        if period not in _RENEW_PERIODS:
            raise ProviderPermanentError(
                f"proxymania renew: invalid period {period} (allowed: {sorted(_RENEW_PERIODS)})",
                code="invalid period",
            )
        params = {"type": type, "period": period}
        if country:
            params["country"] = country
        payload = await self._request(
            "POST", f"renew/{self._api_key}",
            params=params, data={"proxy_ids": ",".join(str(i) for i in ids)},
        )
        assert isinstance(payload, dict)
        return RenewResult(
            transaction_id=str(payload["transaction_id"]),
            sum=to_decimal(payload["sum"]),
            period=int(payload["period"]),
        )

    async def set_comment(self, ids: list[str], *, type: str, comment: str) -> None:
        await self._request(
            "POST", f"set_comment/{self._api_key}",
            params={"type": type, "comment": comment},
            data={"proxy_ids": ",".join(str(i) for i in ids)},
        )

    async def replace_proxies(self, ids: list[str]) -> None:
        await self._request(
            "POST", f"replace_proxies/{self._api_key}",
            data={"proxy_ids": ",".join(str(i) for i in ids)},
        )

    async def set_ip_auth(self, ids: list[str], *, type: str, status: str, ip: str) -> None:
        data = {"proxy_ids": ",".join(str(i) for i in ids)}
        if status == "on":
            data["ip"] = ip
        await self._request(
            "POST", f"set_ipauth/{self._api_key}",
            params={"type": type, "status": status},
            data=data,
        )

    # ------------------------------------------------------------- helpers

    @staticmethod
    def _validate_purchase(type: str, period: int) -> None:
        if type not in ("ipv4", "ipv6"):
            raise ProviderPermanentError(f"proxymania buy: invalid type {type!r}")
        allowed = _IPV4_PERIODS if type == "ipv4" else _IPV6_PERIODS
        if period not in allowed:
            raise ProviderPermanentError(
                f"proxymania buy: invalid period {period} (allowed for {type}: {sorted(allowed)})",
                code="invalid period",
            )


def _find_country(countries: list[CountryInfo], code: str) -> CountryInfo:
    for c in countries:
        if c.code == code:
            return c
    raise ProviderPermanentError(
        f"proxymania: country {code!r} not found in catalog", code="country not found"
    )


def _parse_proxy(item: dict) -> ProxyInfo:
    return ProxyInfo(
        id=str(item.get("id", "")),
        ip=item.get("ipv6") or None,
        http=item.get("http"),
        socks=item.get("socks"),
        username=str(item.get("username", "")),
        password=str(item.get("password", "")),
        comment=str(item.get("comment", "")),
        expire=item.get("expire"),
        ip_auth=bool(item.get("ip_auth", 0)),
        ip_auth_addr=str(item.get("ip_auth_addr", "")),
        status=int(item.get("status", 0) or 0),
        country=str(item.get("country", "")),
    )


def _maybe_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    with contextlib.suppress(Exception):
        return to_decimal(value)
    return None


def _maybe_int(value: object) -> int | None:
    if value is None:
        return None
    with contextlib.suppress(Exception):
        return int(value)
    return None
