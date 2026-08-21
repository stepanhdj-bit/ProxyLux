"""Мультипровайдер: объединённый каталог и закупка у конкретного поставщика."""
from decimal import Decimal

from sqlalchemy import select

from app.integrations.providers.mock import MockProvider, MockWideProvider
from app.integrations.providers.registry import reset_providers, set_provider
from app.models import Country, Order, ProxyAccount
from app.models.enums import BalanceTxType, OrderStatus
from app.services.balance import change_balance
from app.services.cart import CartItem, CartService, MemoryCartStore
from app.services.catalog import get_catalog, sync_catalog
from app.services.checkout import checkout_with_balance
from app.services.fulfillment import fulfill_order


async def test_merged_catalog_two_providers(session):
    set_provider("mock", MockProvider())
    set_provider("mockwide", MockWideProvider())
    try:
        await sync_catalog(session, [MockProvider(), MockWideProvider()])
        await session.commit()

        catalog = await get_catalog(session)
        providers = {p.provider for p in catalog}
        assert {"mock", "mockwide"} <= providers

        # США есть только у mockwide
        us = await session.scalar(
            select(Country).where(Country.provider == "mockwide", Country.provider_code == "us")
        )
        assert us is not None
        # Россия IPv4 — у mock
        r4 = await session.scalar(
            select(Country).where(Country.provider == "mock", Country.provider_code == "r4")
        )
        assert r4 is not None
    finally:
        reset_providers()


async def test_checkout_and_fulfill_from_wide_provider(session, user, notifier):
    provider = MockWideProvider()
    set_provider("mockwide", provider)
    set_provider("mock", MockProvider())
    try:
        await sync_catalog(session, [MockProvider(), MockWideProvider()])
        await session.commit()

        await change_balance(session, user_id=user.id, amount=Decimal("100000"),
                             tx_type=BalanceTxType.DEPOSIT, idempotency_key="multi:dep")
        await session.commit()

        # Позиция из США (mockwide)
        item = CartItem(product_key="ipv4", country_code="us", type="ipv4",
                        period_days=30, count=2, protocol="https", provider="mockwide")
        order = await checkout_with_balance(session, provider=provider, user=user,
                                            cart_items=[item])
        await session.commit()
        assert order.status == OrderStatus.PAID
        assert order.items[0].provider == "mockwide"

        await fulfill_order(session, provider, order.id, notifier)
        await session.commit()

        order = await session.get(Order, order.id)
        assert order.status == OrderStatus.COMPLETED

        accounts = (await session.scalars(
            select(ProxyAccount).where(ProxyAccount.order_id == order.id)
        )).all()
        assert len(accounts) == 2
        assert all(a.provider == "mockwide" for a in accounts)
    finally:
        reset_providers()


async def test_cart_merge_distinguishes_provider():
    """Одинаковые страна/тип, но разные провайдеры — НЕ сливаются в корзине."""
    cs = CartService(MemoryCartStore())
    a = CartItem(product_key="ipv4", country_code="us", type="ipv4",
                 period_days=30, count=1, protocol="https", provider="proxy6")
    b = CartItem(product_key="ipv4", country_code="us", type="ipv4",
                 period_days=30, count=1, protocol="https", provider="mockwide")

    await cs.add("u", a)
    await cs.add("u", b)
    items = await cs.list("u")
    assert len(items) == 2  # разные провайдеры → разные позиции

    await cs.add("u", a)
    items = await cs.list("u")
    assert len(items) == 2
    assert sorted(i.provider for i in items) == ["mockwide", "proxy6"]
    merged = next(i for i in items if i.provider == "proxy6")
    assert merged.count == 2  # одинаковые провайдеры сливаются
