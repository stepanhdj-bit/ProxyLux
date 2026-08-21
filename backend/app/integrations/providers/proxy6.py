"""Proxy6Provider — поставщик с широкой географией (proxy6.net).

Реализован по РЕАЛЬНОМУ API proxy6.net (проверено на живом ключе 2026-08-20):

База: https://proxy6.net/api/{key}/{method} (всё GET, параметры в query).

Фактические особенности (отличаются от некоторых публичных описаний):
- Отдельного getbalance НЕТ: баланс приходит в КАЖДОМ ответе (поле `balance`).
- getcountry требует `version` (3=shared, 4=IPv4, 6=IPv6), возвращает `list` кодов.
- getprice(country, count, period, version) → `price` (ИТОГ за count×period),
  `price_single` (цена за 1 прокси в ДЕНЬ). Цена линейна по count.
- getcount(country, version) → `count`.
- buy(count, period, country, version[, type=http|socks][, descr]) → order_id + list прокси.
- Ошибки (envelope): {"status":"no","error_id":N,"error":"..."}:
    110 = Error method, 220 = Error country, 240 = Error version,
    400 = Error no money, 404 = Error count (недостаточно прокси), 1 = неверный ключ.
- Валюта: account currency (в конверте `currency`, здесь USD).

Примечание по валюте: магазин ведёт расчёты в DEFAULT_CURRENCY (RUB). Провайдер в USD.
Цены передаются как есть; при необходимости конвертации — настроить правила наценки
или FX на уровне конфигурации (см. README, раздел «Мультипровайдер»).
"""
from __future__ import annotations

import asyncio
import logging
import time
from decimal import Decimal

import httpx

from app.integrations.providers.base import (
    CountryInfo,
    ProxyInfo,
    ProviderInterface,
    PurchaseResult,
    RenewResult,
)
from app.integrations.providers.errors import (
    ProviderAuthError,
    ProviderInsufficientFunds,
    ProviderNotEnoughProxies,
    ProviderPermanentError,
    ProviderTransportError,
)
from app.utils.money import to_decimal

log = logging.getLogger("app.providers.proxy6")

VERSION_BY_TYPE = {"ipv4": "4", "ipv4_shared": "3", "ipv6": "6"}
_TYPE_BY_VERSION = {"4": "ipv4", "3": "ipv4_shared", "6": "ipv6"}
_DEFAULT_PERIODS = {3, 7, 14, 30, 60, 90, 180, 360}

# Названия стран (RU) для кодов, которые отдаёт proxy6 getcountry.
COUNTRY_NAMES: dict[str, str] = {
    "ru": "Россия", "in": "Индия", "gb": "Великобритания", "ph": "Филиппины",
    "au": "Австралия", "ng": "Нигерия", "br": "Бразилия", "za": "ЮАР",
    "cn": "Китай", "ae": "ОАЭ", "gr": "Греция", "tw": "Тайвань",
    "id": "Индонезия", "fr": "Франция", "cz": "Чехия", "ie": "Ирландия",
    "il": "Израиль", "ma": "Марокко", "eg": "Египет", "jp": "Япония",
    "sg": "Сингапур", "mx": "Мексика", "it": "Италия", "sa": "Саудовская Аравия",
    "vn": "Вьетнам", "dk": "Дания", "bd": "Бангладеш", "no": "Норвегия",
    "ro": "Румыния", "hk": "Гонконг", "kr": "Южная Корея", "es": "Испания",
    "ua": "Украина", "pl": "Польша", "cl": "Чили", "at": "Австрия",
    "ca": "Канада", "be": "Бельгия", "cy": "Кипр", "us": "США",
    "by": "Беларусь", "md": "Молдова", "bg": "Болгария", "kg": "Киргизия",
    "rs": "Сербия", "de": "Германия", "ch": "Швейцария", "th": "Таиланд",
    "kz": "Казахстан", "tr": "Турция", "se": "Швеция", "my": "Малайзия",
    "tm": "Туркменистан", "nl": "Нидерланды", "lv": "Латвия", "pt": "Португалия",
    "ee": "Эстония", "tj": "Таджикистан", "ge": "Грузия", "am": "Армения",
    "lt": "Литва", "uz": "Узбекистан", "si": "Словения", "fi": "Финляндия",
}


class Proxy6Provider(ProviderInterface):
    name = "proxy6"
    currency = "USD"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://proxy6.net/api",
        timeout: float = 15.0,
        rate_limit_per_second: float = 3.0,
        client: httpx.AsyncClient | None = None,
    ):
        if not api_key:
            raise ValueError("API key is required for Proxy6Provider")
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._min_interval = 1.0 / rate_limit_per_second if rate_limit_per_second > 0 else 0.0
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(timeout))
        self._owns_client = client is None
        self._rate_lock = asyncio.Lock()
        self._last_request_at = 0.0
        # Кэш стран+цен (цены меняются редко) и выданных покупок (purchase_id → прокси).
        self._catalog_cache: tuple[float, list[CountryInfo]] | None = None
        self._catalog_ttl = 1800.0  # 30 мин — каталог из ~83 запросов, не чаще
        self._purchases: dict[str, list[ProxyInfo]] = {}

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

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

    async def _request(self, method: str, params: dict | None = None) -> dict:
        await self._throttle()
        url = f"{self._base_url}/{self._api_key}/{method}"
        try:
            resp = await self._client.get(url, params=params)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ProviderTransportError(f"proxy6 transport error: {exc}") from exc

        if resp.status_code in {429, 500, 502, 503, 504}:
            raise ProviderTransportError(f"proxy6 {method} HTTP {resp.status_code}",
                                         code=resp.status_code, provider=self.name)
        if resp.status_code in {400, 401, 403, 404}:
            raise ProviderPermanentError(f"proxy6 {method} HTTP {resp.status_code}",
                                         code=resp.status_code, provider=self.name)
        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderTransportError(f"proxy6 {method}: non-JSON response") from exc

        if not isinstance(payload, dict):
            raise ProviderTransportError(f"proxy6 {method}: unexpected shape", provider=self.name)

        if payload.get("status") != "yes":
            self._raise_for_error(method, payload)
        return payload

    def _raise_for_error(self, method: str, payload: dict) -> None:
        error_id = payload.get("error_id")
        error = str(payload.get("error") or error_id)
        if error_id in (1,):
            raise ProviderAuthError("proxy6: invalid API key", code=error_id, provider=self.name)
        if error_id in (400,):
            raise ProviderInsufficientFunds(
                "proxy6: insufficient funds", code=error_id, provider=self.name,
                balance=_maybe_decimal(payload.get("balance")),
            )
        if error_id in (404,):
            raise ProviderNotEnoughProxies("proxy6: not enough proxies", code=error_id,
                                           provider=self.name)
        # 110 method, 220 country, 240 version, 250 period и т.п. — постоянные
        raise ProviderPermanentError(f"proxy6 {method}: {error} (id={error_id})",
                                     code=error_id, provider=self.name)

    # ------------------------------------------------------------- API методы

    async def get_balance(self) -> Decimal:
        # Баланс приходит в каждом ответе; нет отдельного метода.
        payload = await self._request("getcount", params={"country": "ru", "version": "4"})
        return to_decimal(payload.get("balance", 0))

    async def list_countries(self, type: str | None = None) -> list[CountryInfo]:
        now = time.monotonic()
        # Всегда строим ПОЛНЫЙ каталог (все типы) и кэшируем целиком —
        # иначе частичное кэширование по одному типу теряет остальные.
        #
        # Оптимизация: цена запрашивается ОДИН раз на тип (базовая «от»),
        # а не на каждую страну (~83 запроса → 6). Точную цену партии в момент
        # покупки отдаёт estimate_price(getprice с реальным count) — она
        # авторитетна и учитывает объёмные скидки по странам.
        if self._catalog_cache is None or now - self._catalog_cache[0] >= self._catalog_ttl:
            result: list[CountryInfo] = []
            for ptype in ("ipv4", "ipv4_shared", "ipv6"):
                version = VERSION_BY_TYPE.get(ptype)
                if version is None:
                    continue
                payload = await self._request("getcountry", params={"version": version})
                codes = [str(c) for c in (payload.get("list") or [])]
                if not codes:
                    continue
                # Базовая цена типа (для отображения в каталоге)
                base_price: Decimal | None = None
                try:
                    price_payload = await self._request("getprice", params={
                        "country": codes[0], "count": 1, "period": 30, "version": version,
                    })
                    base_price = to_decimal(price_payload.get("price", 0))
                except Exception as exc:  # noqa: BLE001
                    log.warning("proxy6 getprice failed", extra={"type": ptype, "error": str(exc)})
                if base_price is None or base_price <= 0:
                    continue
                for code in codes:
                    result.append(CountryInfo(
                        code=code,
                        name=COUNTRY_NAMES.get(code, code.upper()),
                        type=ptype,
                        tier_edges=(None,),   # «цена от»; точная — в estimate_price
                        prices=(base_price,),
                    ))
            self._catalog_cache = (now, result)

        cached = self._catalog_cache[1]
        return [c for c in cached if type is None or c.type == type]

    async def get_availability(self, country: str, type: str | None = None) -> int:
        version = VERSION_BY_TYPE.get(type or "ipv4", "4")
        payload = await self._request("getcount", params={"country": country, "version": version})
        return int(payload.get("count", 0))

    async def estimate_price(self, country: str, type: str, count: int, period: int) -> Decimal:
        version = VERSION_BY_TYPE.get(type, "4")
        payload = await self._request("getprice", params={
            "country": country, "count": count, "period": period, "version": version,
        })
        # `price` — это уже ИТОГ за count×period
        return to_decimal(payload.get("price", 0))

    async def buy(
        self, *, country: str, type: str, count: int, period: int,
        protocol: str, comment: str | None = None,
    ) -> PurchaseResult:
        if period not in _DEFAULT_PERIODS:
            raise ProviderPermanentError(f"proxy6: invalid period {period}",
                                         code="invalid period")
        params = {
            "country": country,
            "count": count,
            "period": period,
            "version": VERSION_BY_TYPE.get(type, "4"),
        }
        if protocol == "socks5":
            params["type"] = "socks"
        elif protocol == "https":
            params["type"] = "http"
        if comment:
            params["descr"] = comment[:50]
        payload = await self._request("buy", params=params)

        purchase_id = str(payload.get("order_id") or "")
        total = to_decimal(payload.get("price", 0))
        # Прокси приходят в ответе buy (список по id) — кэшируем по purchase_id
        proxies = _parse_proxy_list(payload.get("list"))
        if proxies:
            self._purchases[purchase_id] = proxies
        return PurchaseResult(purchase_id=purchase_id, sum=total)

    async def list_proxies(self, filter: str | None = None, extended: bool = True) -> list[ProxyInfo]:
        # Сначала — кэш свежих покупок (по purchase_id), затем getproxy.
        if filter and filter in self._purchases:
            return self._purchases[filter]
        payload = await self._request("getproxy")
        proxies = _parse_proxy_list(payload.get("list"))
        if filter:
            proxies = [p for p in proxies if filter in p.comment]
        return proxies

    async def renew(
        self, ids: list[str], *, type: str, country: str | None = None, period: int = 30,
    ) -> RenewResult:
        if not ids:
            raise ProviderPermanentError("proxy6: proxy ids not specified", code=4)
        payload = await self._request("prolong", params={
            "period": period, "ids": ",".join(ids),
        })
        return RenewResult(
            transaction_id=str(payload.get("order_id", payload.get("transaction_id", ""))),
            sum=to_decimal(payload.get("price", 0)),
            period=period,
        )

    async def set_comment(self, ids: list[str], *, type: str, comment: str) -> None:
        await self._request("setdescr", params={"ids": ",".join(ids), "descr": comment[:50]})

    async def replace_proxies(self, ids: list[str]) -> None:
        raise ProviderPermanentError("proxy6: replace not supported", provider=self.name)

    async def set_ip_auth(self, ids: list[str], *, type: str, status: str, ip: str) -> None:
        raise ProviderPermanentError("proxy6: set_ip_auth not supported via this adapter",
                                     provider=self.name)


def _parse_proxy_list(raw: object) -> list[ProxyInfo]:
    """Парсит список прокси из ответа buy/getproxy.

    Форматы: {id: {…}} или [{…}]. Поля: id, ip, host|port, user, pass, type,
    country, date_end, active.
    """
    result: list[ProxyInfo] = []
    items: list[object] = []
    if isinstance(raw, dict):
        items = list(raw.values())
    elif isinstance(raw, list):
        items = raw
    for item in items:
        if not isinstance(item, dict):
            continue
        ip = item.get("ip")
        port = item.get("port") or (item.get("host").rsplit(":", 1)[1]
                                    if isinstance(item.get("host"), str) and ":" in item["host"] else None)
        result.append(ProxyInfo(
            id=str(item.get("id", "")),
            ip=str(ip) if ip else None,
            http=f"{ip}:{port}" if ip and port else None,
            socks=f"{ip}:{port}" if ip and port else None,
            username=str(item.get("user", "")),
            password=str(item.get("pass", "")),
            comment=str(item.get("descr", "")),
            expire=item.get("date_end"),
            status=1 if str(item.get("active", "1")) in ("1", "true") else 0,
            country=str(item.get("country", "")),
        ))
    return result


def _maybe_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        return to_decimal(value)
    except Exception:  # noqa: BLE001
        return None
