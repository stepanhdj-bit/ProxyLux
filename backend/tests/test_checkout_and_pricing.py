"""Интеграция: каталог, наценка, создание заказа, скидки, промокод."""
from decimal import Decimal

import pytest

from app.models.enums import OrderStatus
from app.services.cart import CartItem
from app.services.catalog import get_unit_cost
from app.services.checkout import checkout_from_cart, preview_checkout
from app.services.pricing import resolve_customer_price


def _cart_item() -> CartItem:
    return CartItem(product_key="ipv4", country_code="r4", type="ipv4",
                    period_days=30, count=10, protocol="https")


async def test_unit_cost_and_default_markup(seeded, session):
    from app.models import Country, Product
    from sqlalchemy import select

    product = await session.scalar(select(Product).where(Product.provider_key == "ipv4"))
    country = await session.scalar(select(Country).where(Country.provider_code == "r4"))
    # 10 прокси r4 → тир 1–99 → 119 ₽/мес
    unit_cost = await get_unit_cost(session, product_id=product.id, country_id=country.id,
                                    count=10, period_days=30)
    assert unit_cost == Decimal("119")

    price = await resolve_customer_price(session, product=product, country=country,
                                         period_days=30, unit_cost=unit_cost)
    # 119 × 1.30 = 154.70 (наценка 30% из конфига)
    assert price == Decimal("154.70")


async def test_order_snapshot_and_totals(seeded, session, user):
    order = await checkout_from_cart(session, provider=seeded, user=user,
                                     cart_items=[_cart_item()])
    assert order.status == OrderStatus.PENDING_PAYMENT
    assert order.base_cost == Decimal("1190.00")            # 119 × 10
    assert order.total_amount == Decimal("1547.00")         # 154.70 × 10
    assert len(order.items) == 1
    assert order.items[0].unit_price == Decimal("154.70")


async def test_percent_and_fixed_rules(seeded, session):
    from app.models import Country, PricingRule, Product
    from sqlalchemy import select

    product = await session.scalar(select(Product).where(Product.provider_key == "ipv4"))
    country = await session.scalar(select(Country).where(Country.provider_code == "r4"))

    # Правило страны (выше приоритетом) — фиксированная наценка +10
    session.add(PricingRule(scope="country", country_id=country.id,
                            rule_type="fixed_markup", value=Decimal("10"), priority=10))
    await session.commit()

    price = await resolve_customer_price(session, product=product, country=country,
                                         period_days=30, unit_cost=Decimal("119"))
    assert price == Decimal("129.00")  # 119 + 10


async def test_price_override_wins(seeded, session):
    from app.models import Country, PriceOverride, Product
    from sqlalchemy import select

    product = await session.scalar(select(Product).where(Product.provider_key == "ipv4"))
    country = await session.scalar(select(Country).where(Country.provider_code == "r4"))
    session.add(PriceOverride(product_id=product.id, country_id=country.id,
                              customer_price=Decimal("99")))
    await session.commit()

    price = await resolve_customer_price(session, product=product, country=country,
                                         period_days=30, unit_cost=Decimal("119"))
    assert price == Decimal("99")


async def test_promo_code_discount(seeded, session, user):
    from app.models import PromoCode
    from app.models.enums import DiscountType

    promo = PromoCode(code="PROMO10", discount_type=DiscountType.PERCENT, value=Decimal("10"))
    session.add(promo)
    await session.commit()

    order = await checkout_from_cart(session, provider=seeded, user=user,
                                     cart_items=[_cart_item()], promo_code="promo10")
    # 1547 × 0.90 = 1392.30
    assert order.total_amount == Decimal("1392.30")
    assert order.discount_amount == Decimal("154.70")
    assert order.promo_code_id == promo.id
    await session.commit()


async def test_promo_code_min_order(seeded, session, user):
    from app.models import PromoCode
    from app.models.enums import DiscountType
    from app.services.errors import PromoError

    session.add(PromoCode(code="BIG", discount_type=DiscountType.PERCENT,
                          value=Decimal("50"), min_order_amount=Decimal("100000")))
    await session.commit()

    with pytest.raises(PromoError):
        await checkout_from_cart(session, provider=seeded, user=user,
                                 cart_items=[_cart_item()], promo_code="big")


async def test_preview_matches_checkout(seeded, session, user):
    preview = await preview_checkout(session, seeded, user=user, cart_items=[_cart_item()])
    assert preview["subtotal"] == Decimal("1547.00")
    assert preview["total"] == Decimal("1547.00")
    assert preview["discount"] == Decimal("0")


async def test_empty_cart_rejected(seeded, session, user):
    from app.services.errors import CartEmptyError

    with pytest.raises(CartEmptyError):
        await checkout_from_cart(session, provider=seeded, user=user, cart_items=[])
