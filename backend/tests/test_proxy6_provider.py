"""Тесты Proxy6Provider на фикстурах РЕАЛЬНЫХ ответов proxy6.net API.

Формат зафиксирован при проверке на живом ключе (2026-08-20):
- баланс приходит в каждом ответе (getbalance как метода нет);
- getcountry требует version (4=IPv4, 3=shared, 6=IPv6);
- getprice → price (итог за count×period), price_single (за день);
- getcount → count; ошибки: error_id 110/220/240/400/404.
"""
from decimal import Decimal

import httpx
import pytest

from app.integrations.providers.errors import (
    ProviderInsufficientFunds,
    ProviderNotEnoughProxies,
    ProviderPermanentError,
)
from app.integrations.providers.proxy6 import Proxy6Provider

KEY = "242d1be6b7-6621d4e3fe-672d538190"


def _provider(handler) -> Proxy6Provider:
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    return Proxy6Provider(KEY, rate_limit_per_second=0, client=client)


ENVELOPE = {
    "user_id": "1031800", "email": "x@y.z", "balance": "0.00",
    "balance_ref": "0.00", "currency": "USD",
}


def _resp(payload: dict) -> httpx.Response:
    return httpx.Response(200, json={**ENVELOPE, **payload})


def _handler_country(request: httpx.Request) -> httpx.Response:
    assert "getcountry" in request.url.path
    version = request.url.params.get("version")
    if version == "4":
        return _resp({"status": "yes", "list": ["ru", "us", "de"]})
    if version == "6":
        return _resp({"status": "yes", "list": ["ru", "us"]})
    if version == "3":
        return _resp({"status": "yes", "list": ["ru"]})
    return _resp({"status": "no", "error_id": 240, "error": "Error version"})


def _handler_price(request: httpx.Request) -> httpx.Response:
    assert "getprice" in request.url.path
    params = request.url.params
    count = int(params.get("count", 1))
    period = int(params.get("period", 30))
    # price_single = 0.05/день → price = 0.05 * count * period
    price = Decimal("0.05") * count * period
    return _resp({"status": "yes", "price": float(price), "price_single": 0.05,
                  "period": period, "count": count, "country": params.get("country")})


def _handler_count(request: httpx.Request) -> httpx.Response:
    assert "getcount" in request.url.path
    return _resp({"status": "yes", "count": 2112})


async def test_get_balance_reads_envelope():
    p = _provider(_handler_count)
    assert await p.get_balance() == Decimal("0.00")
    await p.aclose()


async def test_list_countries_ipv4():
    p = _provider(lambda r: _handler_country(r) if "getcountry" in r.url.path else _handler_price(r))
    countries = await p.list_countries("ipv4")
    await p.aclose()
    codes = {c.code for c in countries}
    assert codes == {"ru", "us", "de"}
    ru = next(c for c in countries if c.code == "ru")
    # месячная цена 1 прокси = 0.05 * 30 = 1.5
    assert ru.price_for(1) == Decimal("1.5")
    assert ru.type == "ipv4"


async def test_estimate_price_is_total():
    p = _provider(_handler_price)
    # 10 прокси × 30 дней × 0.05 = 15
    assert await p.estimate_price("ru", "ipv4", 10, 30) == Decimal("15.0")
    await p.aclose()


async def test_get_availability():
    p = _provider(_handler_count)
    assert await p.get_availability("ru", "ipv4") == 2112
    await p.aclose()


async def test_buy_insufficient_funds():
    def handler(request):
        return _resp({"status": "no", "error_id": 400, "error": "Error no money"})

    p = _provider(handler)
    with pytest.raises(ProviderInsufficientFunds):
        await p.buy(country="ru", type="ipv4", count=1, period=30, protocol="http")
    await p.aclose()


async def test_buy_not_enough_proxies():
    def handler(request):
        return _resp({"status": "no", "error_id": 404, "error": "Error count"})

    p = _provider(handler)
    with pytest.raises(ProviderNotEnoughProxies):
        await p.buy(country="ru", type="ipv4", count=999, period=30, protocol="http")
    await p.aclose()


async def test_buy_wrong_country_permanent():
    def handler(request):
        return _resp({"status": "no", "error_id": 220, "error": "Error country"})

    p = _provider(handler)
    with pytest.raises(ProviderPermanentError):
        await p.get_availability("zz", "ipv4")
    await p.aclose()


async def test_buy_parses_list_and_caches_by_purchase_id():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if "buy" in path:
            return _resp({
                "status": "yes", "order_id": 100000, "count": 2, "price": 3.0,
                "list": {
                    "1000001": {"id": "1000001", "ip": "1.2.3.4", "host": "1.2.3.4:8080",
                                "user": "u1", "pass": "p1", "type": "http", "country": "ru",
                                "date_end": "2026-09-20 10:00:00", "active": "1"},
                    "1000002": {"id": "1000002", "ip": "1.2.3.5", "host": "1.2.3.5:8080",
                                "user": "u2", "pass": "p2", "type": "http", "country": "ru",
                                "date_end": "2026-09-20 10:00:00", "active": "1"},
                },
            })
        if "getproxy" in path:
            return _resp({"status": "yes", "list_count": 0, "list": [], "page": 1})
        return _resp({"status": "yes"})

    p = _provider(handler)
    result = await p.buy(country="ru", type="ipv4", count=2, period=30, protocol="http")
    assert result.purchase_id == "100000"
    assert result.sum == Decimal("3.0")

    # Выдача доступна сразу из кэша покупки (без повторного getproxy)
    proxies = await p.list_proxies(filter="100000")
    assert len(proxies) == 2
    assert proxies[0].username == "u1"
    assert proxies[0].http == "1.2.3.4:8080"
    await p.aclose()
