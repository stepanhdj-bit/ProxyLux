"""FX-конвертация валют поставщиков в базовую валюту магазина."""
from decimal import Decimal

import pytest

from app.utils.money import convert_to_base


def test_same_currency_noop():
    assert convert_to_base(Decimal("100"), "RUB", "RUB", {}) == Decimal("100")
    assert convert_to_base(Decimal("100"), None, "RUB", {}) == Decimal("100")


def test_usd_to_rub():
    # 1.5 USD × 90 = 135 RUB
    assert convert_to_base(Decimal("1.5"), "USD", "RUB", {"USD": "90"}) == Decimal("135")


def test_currency_case_insensitive():
    assert convert_to_base(Decimal("2"), "usd", "RUB", {"USD": 90}) == Decimal("180")


def test_missing_rate_raises():
    with pytest.raises(ValueError):
        convert_to_base(Decimal("1"), "EUR", "RUB", {})


async def test_checkout_usd_provider_converts_to_base(session, user):
    """USD-провайдер: себестоимость и цена клиента — в RUB после FX."""
    from app.integrations.providers.mock import MockProvider
    from app.integrations.providers.registry import reset_providers, set_provider
    from app.services.cart import CartItem
    from app.services.catalog import sync_catalog
    from app.services.checkout import checkout_from_cart

    class UsdProvider(MockProvider):
        name = "usd"
        currency = "USD"

    provider = UsdProvider()
    set_provider("usd", provider)
    try:
        await sync_catalog(session, [provider])
        await session.commit()

        order = await checkout_from_cart(
            session, provider=provider, user=user,
            cart_items=[CartItem(product_key="ipv4", country_code="r4", type="ipv4",
                                 period_days=30, count=1, protocol="https", provider="usd")],
        )
        await session.commit()

        # 119 USD × 90 = 10710.00 RUB себестоимость; +30% наценка = 13923.00 RUB
        assert order.base_cost == Decimal("10710.00")
        assert order.total_amount == Decimal("13923.00")
    finally:
        reset_providers()
