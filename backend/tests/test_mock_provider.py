from decimal import Decimal

import pytest

from app.integrations.providers.errors import (
    ProviderInsufficientFunds,
    ProviderNotEnoughProxies,
    ProviderPermanentError,
    ProviderTemporaryError,
)
from app.integrations.providers.mock import MockProvider


async def test_catalog_and_tiers():
    p = MockProvider()
    ipv4 = await p.list_countries("ipv4")
    assert {c.code for c in ipv4} == {"r4", "s4", "t4"}
    ipv6 = await p.list_countries("ipv6")
    assert {c.code for c in ipv6} == {"r3", "r2", "r9", "r1", "r8", "rx"}


async def test_estimate_price_tiering():
    p = MockProvider()
    # r4 ipv4: 1 прокси → 119 ₽
    assert await p.estimate_price("r4", "ipv4", 1, 30) == Decimal("119")
    # r4 ipv4: 150 прокси → 99 × 150
    assert await p.estimate_price("r4", "ipv4", 150, 30) == Decimal("14850")


async def test_buy_deducts_balance_and_delivers():
    p = MockProvider(balance="100000")
    before = await p.get_balance()
    result = await p.buy(country="r4", type="ipv4", count=5, period=30, protocol="https")
    after = await p.get_balance()

    assert result.purchase_id
    assert result.sum == Decimal("595")  # 119 × 5
    assert after == before - Decimal("595")

    proxies = await p.list_proxies(filter=result.purchase_id)
    assert len(proxies) == 5
    assert all(px.comment == result.purchase_id for px in proxies)


async def test_buy_insufficient_funds():
    p = MockProvider(balance="10")
    with pytest.raises(ProviderInsufficientFunds):
        await p.buy(country="r4", type="ipv4", count=1, period=30, protocol="https")


async def test_buy_not_enough_proxies():
    p = MockProvider(availability=2)
    with pytest.raises(ProviderNotEnoughProxies) as ei:
        await p.buy(country="r4", type="ipv4", count=5, period=30, protocol="https")
    assert ei.value.available == 2


async def test_failure_injection_then_success():
    p = MockProvider(balance="100000")
    p.fail_next["buy"] = 1
    with pytest.raises(ProviderTemporaryError):
        await p.buy(country="r4", type="ipv4", count=1, period=30, protocol="https")
    # вторая попытка проходит
    result = await p.buy(country="r4", type="ipv4", count=1, period=30, protocol="https")
    assert result.sum == Decimal("119")


async def test_renew():
    p = MockProvider(balance="100000")
    buy = await p.buy(country="r4", type="ipv4", count=2, period=30, protocol="https")
    proxies = await p.list_proxies(filter=buy.purchase_id)
    ids = [px.id for px in proxies]

    result = await p.renew(ids, type="ipv4", country="r4", period=60)
    # 2 прокси × 119 ₽/мес × 2 мес
    assert result.sum == Decimal("476")


async def test_renew_unknown_proxy_rejected():
    p = MockProvider()
    with pytest.raises(ProviderPermanentError):
        await p.renew(["nonexistent"], type="ipv4", country="r4", period=30)
