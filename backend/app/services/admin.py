"""Админ-сервисы: dashboard, пользователи, заказы, цены, промокоды, поставщик."""
from __future__ import annotations

import uuid
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import (
    Admin,
    BalanceTransaction,
    Country,
    Order,
    OrderItem,
    Payment,
    PriceOverride,
    PricingRule,
    Product,
    PromoCode,
    ProviderOrder,
    User,
)
from app.models.enums import AdminRole, BalanceTxType, OrderStatus, PaymentStatus
from app.services.analytics import funnel_counts
from app.services.balance import change_balance
from app.services.errors import ServiceError
from app.services.orders import transition
from app.utils.money import round_money, to_decimal

PAID_STATUSES = ["paid", "processing", "purchasing", "completed"]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _day_start(offset_days: int = 0) -> datetime:
    today = _utcnow().date() - timedelta(days=offset_days)
    return datetime.combine(today, time.min, tzinfo=timezone.utc)


async def is_admin(session: AsyncSession, user: User) -> bool:
    if user.telegram_id in get_settings().admin_ids:
        return True
    return await session.scalar(select(Admin).where(Admin.user_id == user.id)) is not None


async def ensure_admin(session: AsyncSession, user: User) -> None:
    if not await is_admin(session, user):
        raise ServiceError("Forbidden")


# ---------------------------------------------------------------- dashboard

async def dashboard(session: AsyncSession) -> dict:
    now_start = _day_start(0)
    week_start = _day_start(6)
    month_start = _day_start(29)

    revenue_today = await _revenue_since(session, now_start)
    revenue_week = await _revenue_since(session, week_start)
    revenue_month = await _revenue_since(session, month_start)

    total_orders = await session.scalar(select(func.count()).select_from(Order))
    completed_orders = await session.scalar(
        select(func.count()).select_from(Order).where(Order.status == OrderStatus.COMPLETED)
    )
    total_users = await session.scalar(select(func.count()).select_from(User))

    # Прибыль/расходы за месяц
    row = (await session.execute(
        select(
            func.coalesce(func.sum(Order.total_amount), 0),
            func.coalesce(func.sum(Order.base_cost), 0),
        ).where(Order.status.in_(PAID_STATUSES))
    )).one()
    gross = to_decimal(row[0])
    cost = to_decimal(row[1])
    profit = round_money(gross - cost)
    margin = round_money((profit / gross * 100)) if gross > 0 else Decimal("0")

    avg_check = round_money(gross / completed_orders) if completed_orders else Decimal("0")

    funnel = await funnel_counts(session)
    top_products = await _top_products(session)
    top_countries = await _top_countries(session)
    provider = None
    try:
        from app.integrations.providers.registry import configured_providers

        balances = {}
        for p in configured_providers():
            balances[p.name] = {
                "balance": str(await p.get_balance()),
                "currency": getattr(p, "currency", None),
            }
        provider = balances
    except Exception:  # noqa: BLE001
        provider = None

    return {
        "revenue_today": str(revenue_today),
        "revenue_week": str(revenue_week),
        "revenue_month": str(revenue_month),
        "orders_count": int(total_orders or 0),
        "completed_orders": int(completed_orders or 0),
        "users_count": int(total_users or 0),
        "avg_check": str(avg_check),
        "profit": str(profit),
        "expenses": str(cost),
        "margin": str(margin),
        "provider_balance": provider,
        "funnel": funnel,
        "top_products": top_products,
        "top_countries": top_countries,
    }


async def _revenue_since(session: AsyncSession, since: datetime) -> Decimal:
    value = await session.scalar(
        select(func.coalesce(func.sum(Order.total_amount), 0)).where(
            Order.status.in_(PAID_STATUSES), Order.created_at >= since
        )
    )
    return round_money(value or 0)


async def _top_products(session: AsyncSession, limit: int = 5) -> list[dict]:
    rows = (await session.execute(
        select(Product.name, func.sum(OrderItem.count), func.sum(OrderItem.total_price))
        .join(OrderItem, OrderItem.product_id == Product.id)
        .group_by(Product.name)
        .order_by(func.sum(OrderItem.count).desc())
        .limit(limit)
    )).all()
    return [{"name": r[0], "count": int(r[1] or 0), "revenue": str(round_money(r[2] or 0))} for r in rows]


async def _top_countries(session: AsyncSession, limit: int = 5) -> list[dict]:
    rows = (await session.execute(
        select(Country.name, func.sum(OrderItem.count))
        .join(OrderItem, OrderItem.country_id == Country.id)
        .group_by(Country.name)
        .order_by(func.sum(OrderItem.count).desc())
        .limit(limit)
    )).all()
    return [{"name": r[0], "count": int(r[1] or 0)} for r in rows]


# ---------------------------------------------------------------- users

async def list_users(session: AsyncSession, limit: int = 50, offset: int = 0) -> dict:
    total = await session.scalar(select(func.count()).select_from(User))
    users = (await session.scalars(
        select(User).order_by(User.created_at.desc()).limit(limit).offset(offset)
    )).all()
    return {
        "total": int(total or 0),
        "users": [
            {
                "id": str(u.id), "telegram_id": u.telegram_id, "username": u.username,
                "first_name": u.first_name, "balance": str(u.balance),
                "is_banned": u.is_banned, "referrer_id": str(u.referrer_id) if u.referrer_id else None,
                "created_at": u.created_at.isoformat() if u.created_at else None,
            }
            for u in users
        ],
    }


async def set_user_ban(session: AsyncSession, user_id: uuid.UUID, banned: bool, reason: str | None = None) -> None:
    user = await session.get(User, user_id)
    if user is None:
        raise ServiceError("User not found")
    user.is_banned = banned
    user.banned_reason = reason if banned else None
    await session.flush()


async def adjust_user_balance(
    session: AsyncSession, user_id: uuid.UUID, amount: Decimal, description: str, admin: User
) -> BalanceTransaction:
    return await change_balance(
        session, user_id=user_id, amount=amount, tx_type=BalanceTxType.ADMIN_ADJUSTMENT,
        idempotency_key=f"admin:{user_id}:{uuid.uuid4().hex[:12]}",
        description=description or "Ручная корректировка администратором",
    )


async def grant_admin(session: AsyncSession, user_id: uuid.UUID, role: str = "admin") -> Admin:
    existing = await session.scalar(select(Admin).where(Admin.user_id == user_id))
    if existing is not None:
        existing.role = AdminRole(role)
        return existing
    admin = Admin(user_id=user_id, role=AdminRole(role))
    session.add(admin)
    await session.flush()
    return admin


# ---------------------------------------------------------------- orders

async def list_orders(session: AsyncSession, limit: int = 50, offset: int = 0,
                      status: str | None = None) -> dict:
    stmt = select(Order)
    if status:
        stmt = stmt.where(Order.status == status)
    total = await session.scalar(select(func.count()).select_from(Order))
    orders = (await session.scalars(
        stmt.order_by(Order.created_at.desc()).limit(limit).offset(offset)
    )).all()
    return {
        "total": int(total or 0),
        "orders": [
            {
                "id": str(o.id), "user_id": str(o.user_id), "status": o.status.value,
                "total_amount": str(o.total_amount), "base_cost": str(o.base_cost),
                "discount_amount": str(o.discount_amount), "currency": o.currency,
                "failure_reason": o.failure_reason,
                "created_at": o.created_at.isoformat() if o.created_at else None,
                "completed_at": o.completed_at.isoformat() if o.completed_at else None,
            }
            for o in orders
        ],
    }


async def retry_order(session: AsyncSession, order_id: uuid.UUID) -> bool:
    """Повторная обработка FAILED-заказа."""
    ok = await transition(session, order_id,
                          from_statuses={OrderStatus.FAILED, OrderStatus.PAID},
                          to_status=OrderStatus.PROCESSING)
    return bool(ok)


async def refund_order(session: AsyncSession, order_id: uuid.UUID, payment_provider=None) -> bool:
    """Возврат: оплата → refund у провайдера, баланс клиента, статус заказа."""
    order = await session.get(Order, order_id)
    if order is None or order.status in (OrderStatus.REFUNDED, OrderStatus.CANCELLED):
        return False
    refundable = {
        OrderStatus.PAID, OrderStatus.PROCESSING, OrderStatus.PURCHASING,
        OrderStatus.COMPLETED, OrderStatus.FAILED,
    }
    await transition(session, order.id, from_statuses=refundable,
                     to_status=OrderStatus.REFUND_PENDING)

    payment = await session.scalar(select(Payment).where(Payment.order_id == order.id))
    if payment is not None and payment.status == PaymentStatus.SUCCEEDED and payment_provider is not None:
        await payment_provider.refund_payment(payment, amount=order.total_amount)
        payment.status = PaymentStatus.REFUNDED

    await change_balance(
        session, user_id=order.user_id, amount=order.total_amount,
        tx_type=BalanceTxType.REFUND, idempotency_key=f"refund:{order.id}",
        description=f"Возврат по заказу #{order.id.hex[:8]}", order_id=order.id,
    )
    await transition(session, order.id, from_statuses={OrderStatus.REFUND_PENDING},
                     to_status=OrderStatus.REFUNDED)
    order.status = OrderStatus.REFUNDED
    await session.flush()
    return True


async def stuck_provider_orders(session: AsyncSession, older_than_seconds: int = 300) -> list[dict]:
    threshold = _utcnow() - timedelta(seconds=older_than_seconds)
    rows = (await session.scalars(
        select(ProviderOrder).where(
            ProviderOrder.status == "buying", ProviderOrder.created_at < threshold
        )
    )).all()
    return [
        {
            "id": str(po.id), "order_id": str(po.order_id), "order_item_id": str(po.order_item_id),
            "provider": po.provider, "status": po.status,
            "created_at": po.created_at.isoformat() if po.created_at else None,
        }
        for po in rows
    ]


async def failed_orders(session: AsyncSession, limit: int = 50) -> list[dict]:
    orders = (await session.scalars(
        select(Order).where(Order.status == OrderStatus.FAILED)
        .order_by(Order.created_at.desc()).limit(limit)
    )).all()
    return [
        {"id": str(o.id), "failure_reason": o.failure_reason,
         "created_at": o.created_at.isoformat() if o.created_at else None}
        for o in orders
    ]


# ---------------------------------------------------------------- pricing

async def pricing_overview(session: AsyncSession) -> dict:
    rules = (await session.scalars(select(PricingRule).order_by(PricingRule.scope))).all()
    overrides = (await session.scalars(select(PriceOverride))).all()
    products = (await session.scalars(select(Product))).all()
    countries = (await session.scalars(select(Country))).all()

    return {
        "global": {
            "rule_type": "percent_markup",
            "value": str(get_settings().default_markup_percent),
        },
        "rules": [
            {
                "id": str(r.id), "scope": r.scope, "rule_type": r.rule_type, "value": str(r.value),
                "product_id": str(r.product_id) if r.product_id else None,
                "country_id": str(r.country_id) if r.country_id else None,
                "priority": r.priority, "is_active": r.is_active,
            }
            for r in rules
        ],
        "overrides": [
            {
                "id": str(o.id), "product_id": str(o.product_id) if o.product_id else None,
                "country_id": str(o.country_id) if o.country_id else None,
                "period_days": o.period_days, "customer_price": str(o.customer_price),
                "is_active": o.is_active,
            }
            for o in overrides
        ],
        "products": [
            {"id": str(p.id), "key": p.provider_key, "name": p.name} for p in products
        ],
        "countries": [
            {"id": str(c.id), "code": c.provider_code, "name": c.name,
             "proxy_type": c.proxy_type.value, "available": c.available}
            for c in countries
        ],
    }


async def upsert_rule(
    session: AsyncSession,
    *,
    scope: str,
    rule_type: str,
    value: Decimal,
    product_id: uuid.UUID | None = None,
    country_id: uuid.UUID | None = None,
    priority: int = 0,
) -> PricingRule:
    rule = await session.scalar(
        select(PricingRule).where(
            PricingRule.scope == scope,
            PricingRule.product_id == product_id,
            PricingRule.country_id == country_id,
        )
    )
    if rule is None:
        rule = PricingRule(scope=scope, rule_type=rule_type, value=value,
                           product_id=product_id, country_id=country_id, priority=priority)
        session.add(rule)
    else:
        rule.rule_type = rule_type
        rule.value = value
        rule.priority = priority
    await session.flush()
    return rule


async def set_rule_active(session: AsyncSession, rule_id: uuid.UUID, active: bool) -> None:
    await session.execute(update(PricingRule).where(PricingRule.id == rule_id).values(is_active=active))


async def delete_rule(session: AsyncSession, rule_id: uuid.UUID) -> None:
    rule = await session.get(PricingRule, rule_id)
    if rule is not None:
        await session.delete(rule)
        await session.flush()


async def upsert_override(
    session: AsyncSession,
    *,
    product_id: uuid.UUID | None,
    country_id: uuid.UUID | None,
    period_days: int | None,
    customer_price: Decimal,
) -> PriceOverride:
    override = await session.scalar(
        select(PriceOverride).where(
            PriceOverride.product_id == product_id,
            PriceOverride.country_id == country_id,
            PriceOverride.period_days == period_days,
        )
    )
    if override is None:
        override = PriceOverride(product_id=product_id, country_id=country_id,
                                 period_days=period_days, customer_price=customer_price)
        session.add(override)
    else:
        override.customer_price = customer_price
    await session.flush()
    return override


async def delete_override(session: AsyncSession, override_id: uuid.UUID) -> None:
    override = await session.get(PriceOverride, override_id)
    if override is not None:
        await session.delete(override)
        await session.flush()


# ---------------------------------------------------------------- promocodes

async def list_promocodes(session: AsyncSession) -> list[dict]:
    promos = (await session.scalars(select(PromoCode).order_by(PromoCode.created_at.desc()))).all()
    return [
        {
            "id": str(p.id), "code": p.code, "discount_type": p.discount_type.value,
            "value": str(p.value), "min_order_amount": str(p.min_order_amount),
            "max_uses": p.max_uses, "used_count": p.used_count,
            "expires_at": p.expires_at.isoformat() if p.expires_at else None,
            "scope": p.scope, "is_active": p.is_active,
        }
        for p in promos
    ]


async def set_promo_active(session: AsyncSession, promo_id: uuid.UUID, active: bool) -> None:
    await session.execute(update(PromoCode).where(PromoCode.id == promo_id).values(is_active=active))


async def delete_promo(session: AsyncSession, promo_id: uuid.UUID) -> None:
    promo = await session.get(PromoCode, promo_id)
    if promo is not None:
        await session.delete(promo)
        await session.flush()


# ---------------------------------------------------------------- settings

async def get_settings_dict(session: AsyncSession) -> dict:
    from app.models import Setting

    rows = (await session.scalars(select(Setting))).all()
    return {r.key: r.value for r in rows}


async def set_setting(session: AsyncSession, key: str, value: dict) -> None:
    from app.models import Setting

    row = await session.get(Setting, key)
    if row is None:
        session.add(Setting(key=key, value=value, updated_at=_utcnow()))
    else:
        row.value = value
        row.updated_at = _utcnow()
    await session.flush()
