"""Админ-сервисы: dashboard, RBAC, цены, промокоды, возврат."""
import uuid
from decimal import Decimal

from sqlalchemy import select

from app.models import Order
from app.models.enums import BalanceTxType, OrderStatus
from app.services import admin as admin_service
from app.services.balance import change_balance
from app.services.cart import CartItem
from app.services.checkout import checkout_with_balance
from app.services.fulfillment import fulfill_order


def _item(count: int = 1) -> CartItem:
    return CartItem(product_key="ipv4", country_code="r4", type="ipv4",
                    period_days=30, count=count, protocol="https")


async def _paid(seeded, session, user, count=1) -> Order:
    await change_balance(session, user_id=user.id, amount=Decimal("100000"),
                         tx_type=BalanceTxType.DEPOSIT, idempotency_key=f"dep:{user.id}:{count}")
    await session.commit()
    order = await checkout_with_balance(session, provider=seeded, user=user,
                                        cart_items=[_item(count)])
    await session.commit()
    return order


async def test_admin_detected_by_settings(seeded, session, user):
    # user.telegram_id=111, ADMIN_IDS=[1] из env → не админ
    assert not await admin_service.is_admin(session, user)


async def test_dashboard_metrics(seeded, session, user, provider, notifier):
    order = await _paid(seeded, session, user, count=2)
    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()

    d = await admin_service.dashboard(session)
    assert Decimal(d["revenue_today"]) > 0
    assert d["completed_orders"] == 1
    assert d["users_count"] == 1
    assert Decimal(d["profit"]) > 0
    assert d["funnel"]["proxy_delivered"] == 1
    assert d["top_products"][0]["count"] == 2
    assert d["top_countries"][0]["count"] == 2


async def test_upsert_country_rule_and_override(seeded, session):
    from app.models import Country, Product

    product = await session.scalar(select(Product).where(Product.provider_key == "ipv4"))
    country = await session.scalar(select(Country).where(Country.provider_code == "r4"))

    rule = await admin_service.upsert_rule(
        session, scope="country", rule_type="percent_markup",
        value=Decimal("40"), country_id=country.id, priority=10,
    )
    await session.commit()
    assert rule.id is not None

    override = await admin_service.upsert_override(
        session, product_id=product.id, country_id=country.id,
        period_days=30, customer_price=Decimal("99"),
    )
    assert override.id is not None
    await session.commit()

    overview = await admin_service.pricing_overview(session)
    assert len(overview["rules"]) == 1
    assert overview["rules"][0]["value"] == "40"
    assert len(overview["overrides"]) == 1

    # override реально применяется
    from app.services.pricing import resolve_customer_price

    price = await resolve_customer_price(session, product=product, country=country,
                                         period_days=30, unit_cost=Decimal("119"))
    assert price == Decimal("99")

    # удаляем override → снова правило
    await admin_service.delete_override(session, uuid.UUID(overview["overrides"][0]["id"]))
    await session.commit()
    price = await resolve_customer_price(session, product=product, country=country,
                                         period_days=30, unit_cost=Decimal("119"))
    assert price == Decimal("166.60")  # 119 × 1.40 = 166.6


async def test_refund_order_credits_balance(seeded, session, user):
    order = await _paid(seeded, session, user, count=1)
    balance_before = user.balance

    ok = await admin_service.refund_order(session, order.id)
    await session.commit()
    assert ok is True
    order = await session.get(Order, order.id)
    assert order.status == OrderStatus.REFUNDED
    assert user.balance == balance_before + order.total_amount


async def test_refund_twice_returns_false(seeded, session, user):
    order = await _paid(seeded, session, user, count=1)
    assert await admin_service.refund_order(session, order.id) is True
    await session.commit()
    assert await admin_service.refund_order(session, order.id) is False


async def test_promo_crud(seeded, session):
    from app.services.promo import create_promo_code

    promo = await create_promo_code(session, code="ADMIN10", discount_type="percent",
                                    value=Decimal("10"), max_uses=5)
    await session.commit()
    promos = await admin_service.list_promocodes(session)
    assert promos[0]["code"] == "ADMIN10"
    assert promos[0]["used_count"] == 0

    await admin_service.set_promo_active(session, promo.id, False)
    await session.commit()
    assert (await admin_service.list_promocodes(session))[0]["is_active"] is False

    await admin_service.delete_promo(session, promo.id)
    await session.commit()
    assert await admin_service.list_promocodes(session) == []


async def test_stuck_provider_orders_detected(seeded, session, user):
    from app.models import ProviderOrder

    order = await _paid(seeded, session, user, count=1)
    item = order.items[0]
    session.add(ProviderOrder(order_id=order.id, order_item_id=item.id,
                              provider="mock", status="buying"))
    await session.commit()

    stuck = await admin_service.stuck_provider_orders(session, older_than_seconds=0)
    assert len(stuck) == 1
