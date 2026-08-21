"""Тесты ProxyManiaProvider на фикстурах реальных ответов из /devapi."""
from decimal import Decimal

import httpx
import pytest

from app.integrations.providers.errors import (
    ProviderAuthError,
    ProviderInsufficientFunds,
    ProviderNotEnoughProxies,
    ProviderPermanentError,
    ProviderTransportError,
)
from app.integrations.providers.proxymania import ProxyManiaProvider

KEY = "12b4493473dcd1c70d8f4b1c7a5ffc3c"


def _make_provider(handler) -> ProxyManiaProvider:
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    return ProxyManiaProvider(KEY, rate_limit_per_second=0, client=client)


# ------------------------------------------------------------- фикстуры ответов

def _handler_balance(request: httpx.Request) -> httpx.Response:
    assert request.url.path == f"/api/get_balance/{KEY}/"
    return httpx.Response(200, json={"status": "ok", "balance": "502"})


def _handler_countries_ipv4(request: httpx.Request) -> httpx.Response:
    assert request.url.path == f"/api/get_countries/{KEY}"
    return httpx.Response(200, json=[
        {"alpha2": "r4", "name": "Russia IPv4", "price_ipv4": 119, "price_ipv4_2": 99},
        {"alpha2": "s4", "name": "Russia IPv4 Shared", "price_ipv4": 80, "price_ipv4_2": 70},
    ])


def _handler_countries_ipv6(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=[
        {"alpha2": "ru", "name": "Russia",
         "price_ipv6": 7, "price_ipv6_2": 6, "price_ipv6_3": 5,
         "price_ipv6_4": 4.5, "price_ipv6_5": 4, "price_ipv6_6": 3.5, "price_ipv6_7": 3},
    ])


def _handler_freeproxys(request: httpx.Request) -> httpx.Response:
    assert request.url.path == f"/api/get_freeproxys/{KEY}"
    return httpx.Response(200, json=150)


def _handler_buy_ok(request: httpx.Request) -> httpx.Response:
    assert request.url.path == f"/api/buy_proxies/{KEY}"
    return httpx.Response(200, json={"status": "ok", "purchase_id": "a1b2c3", "sum": 300})


def _handler_get_proxies(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=[{
        "id": 12345, "ipv6": "2a00::1", "http": "1.2.3.4:8080", "socks": "1.2.3.4:1080",
        "username": "u", "password": "p", "comment": "a1b2c3",
        "expire": "2025-12-31 23:59:59", "ip_auth": 0, "ip_auth_addr": "",
        "status": 0, "country": "ru",
    }])


# ------------------------------------------------------------- тесты

async def test_get_balance_parses_string():
    p = _make_provider(_handler_balance)
    assert await p.get_balance() == Decimal("502")
    await p.aclose()


async def test_list_countries_ipv4_tiers():
    p = _make_provider(_handler_countries_ipv4)
    countries = await p.list_countries("ipv4")
    await p.aclose()
    r4 = next(c for c in countries if c.code == "r4")
    assert r4.price_for(1) == Decimal("119")     # 1–99
    assert r4.price_for(99) == Decimal("119")
    assert r4.price_for(100) == Decimal("99")    # 100+


async def test_list_countries_ipv6_tiers():
    p = _make_provider(_handler_countries_ipv6)
    countries = await p.list_countries("ipv6")
    await p.aclose()
    ru = countries[0]
    assert ru.price_for(5) == Decimal("7")       # 1–9
    assert ru.price_for(50) == Decimal("6")      # 10–99
    assert ru.price_for(150) == Decimal("5")     # 100–199
    assert ru.price_for(600) == Decimal("3")     # 500+


async def test_get_availability_returns_int():
    p = _make_provider(_handler_freeproxys)
    assert await p.get_availability("r4") == 150
    await p.aclose()


async def test_buy_ok():
    p = _make_provider(_handler_buy_ok)
    result = await p.buy(country="s4", count=10, type="ipv4", period=30, protocol="https")
    await p.aclose()
    assert result.purchase_id == "a1b2c3"
    assert result.sum == Decimal("300")


async def test_buy_invalid_api_key():
    def handler(request):
        return httpx.Response(200, json={"code": 1})

    p = _make_provider(handler)
    with pytest.raises(ProviderAuthError):
        await p.buy(country="r4", count=1, type="ipv4", period=30, protocol="https")
    await p.aclose()


async def test_buy_insufficient_funds():
    def handler(request):
        return httpx.Response(200, json={"code": "insufficient funds", "required": 1000, "balance": 502})

    p = _make_provider(handler)
    with pytest.raises(ProviderInsufficientFunds) as ei:
        await p.buy(country="r4", count=1, type="ipv4", period=30, protocol="https")
    await p.aclose()
    assert ei.value.required == Decimal("1000")
    assert ei.value.balance == Decimal("502")


async def test_buy_not_enough_proxies():
    def handler(request):
        return httpx.Response(200, json={"code": "not enough proxies", "available": 3, "requested": 10})

    p = _make_provider(handler)
    with pytest.raises(ProviderNotEnoughProxies) as ei:
        await p.buy(country="r4", count=10, type="ipv4", period=30, protocol="https")
    await p.aclose()
    assert ei.value.available == 3
    assert ei.value.requested == 10


async def test_http_500_is_transient():
    def handler(request):
        return httpx.Response(500, text="boom")

    p = _make_provider(handler)
    with pytest.raises(ProviderTransportError):
        await p.get_balance()
    await p.aclose()


async def test_http_401_is_permanent():
    def handler(request):
        return httpx.Response(401, text="unauthorized")

    p = _make_provider(handler)
    with pytest.raises(ProviderPermanentError):
        await p.get_balance()
    await p.aclose()


async def test_renew_post_form_and_params():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["params"] = dict(request.url.params)
        captured["body"] = request.content.decode()
        return httpx.Response(200, json={"status": "ok", "transaction_id": 999, "sum": 300, "period": 30})

    p = _make_provider(handler)
    result = await p.renew(["13582", "17371"], type="ipv4", country="r4", period=30)
    await p.aclose()
    assert captured["method"] == "POST"
    assert captured["params"]["type"] == "ipv4"
    assert captured["body"] == "proxy_ids=13582%2C17371" or "proxy_ids=13582,17371" in captured["body"]
    assert result.transaction_id == "999"


async def test_estimate_price_uses_fresh_catalog():
    def handler(request: httpx.Request) -> httpx.Response:
        if "get_countries" in request.url.path:
            return _handler_countries_ipv4(request)
        return httpx.Response(404)

    p = _make_provider(handler)
    # 150 прокси r4 → тир 100+ → 99 ₽/мес → 99*150 = 14850
    price = await p.estimate_price("r4", "ipv4", 150, 30)
    await p.aclose()
    assert price == Decimal("14850")


async def test_list_proxies_parses_fields():
    p = _make_provider(_handler_get_proxies)
    proxies = await p.list_proxies(filter="a1b2c3", extended=True)
    await p.aclose()
    assert len(proxies) == 1
    px = proxies[0]
    assert px.id == "12345"
    assert px.username == "u"
    assert px.expire == "2025-12-31 23:59:59"


async def test_invalid_period_rejected_locally():
    p = _make_provider(_handler_buy_ok)
    with pytest.raises(ProviderPermanentError):
        await p.buy(country="r4", count=1, type="ipv4", period=7, protocol="https")
    await p.aclose()
