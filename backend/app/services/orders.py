"""Заказы: создание из корзины, FSM-переходы (compare-and-swap)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Country, Order, OrderItem, Product, User
from app.models.enums import OrderStatus, ProtocolType
from app.services.errors import CartEmptyError
from app.utils.money import round_money


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class ResolvedItem:
    product: Product
    country: Country
    period_days: int
    count: int
    protocol: str
    unit_cost: Decimal
    unit_price: Decimal
    provider: str = "proxymania"

    @property
    def total_cost(self) -> Decimal:
        return round_money(self.unit_cost * self.count)

    @property
    def total_price(self) -> Decimal:
        return round_money(self.unit_price * self.count)


async def transition(
    session: AsyncSession,
    order_id: uuid.UUID,
    *,
    from_statuses: set[OrderStatus] | list[OrderStatus],
    to_status: OrderStatus,
) -> bool:
    """CAS-переход статуса. Возвращает True, если переход выполнен."""
    result = await session.execute(
        update(Order)
        .where(Order.id == order_id, Order.status.in_([s for s in from_statuses]))
        .values(status=to_status)
    )
    return bool(result.rowcount)


async def create_order(
    session: AsyncSession,
    *,
    user: User,
    items: list[ResolvedItem],
    promo_code_id: uuid.UUID | None = None,
    discount_amount: Decimal = Decimal("0"),
) -> Order:
    if not items:
        raise CartEmptyError()

    base_cost = round_money(sum(i.total_cost for i in items))
    total_price = round_money(sum(i.total_price for i in items))
    order = Order(
        user_id=user.id,
        status=OrderStatus.CREATED,
        base_cost=base_cost,
        total_amount=total_price - discount_amount,
        discount_amount=discount_amount,
        currency=user.currency,
        promo_code_id=promo_code_id,
    )
    session.add(order)
    await session.flush()

    order_items = []
    for item in items:
        order_items.append(OrderItem(
            order_id=order.id,
            product_id=item.product.id,
            country_id=item.country.id,
            provider=item.provider,
            period_days=item.period_days,
            count=item.count,
            protocol=ProtocolType(item.protocol),
            unit_cost=item.unit_cost,
            unit_price=item.unit_price,
            total_cost=item.total_cost,
            total_price=item.total_price,
        ))
    session.add_all(order_items)
    await session.flush()
    # Асинхронно загружаем items в память (lazy-load в async недоступен)
    await order.awaitable_attrs.items
    return order


async def get_order(session: AsyncSession, order_id: uuid.UUID) -> Order | None:
    return await session.scalar(
        select(Order).options(selectinload(Order.items)).where(Order.id == order_id)
    )


async def mark_paid(session: AsyncSession, order_id: uuid.UUID) -> bool:
    """PENDING_PAYMENT → PAID (CAS). Повторный вызов — False."""
    if not await transition(session, order_id, from_statuses={OrderStatus.PENDING_PAYMENT}, to_status=OrderStatus.PAID):
        return False
    order = await session.get(Order, order_id)
    order.paid_at = _utcnow()
    await session.flush()
    return True


async def list_user_orders(session: AsyncSession, user_id: uuid.UUID, limit: int = 50) -> list[Order]:
    return (
        await session.scalars(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.user_id == user_id)
            .order_by(Order.created_at.desc())
            .limit(limit)
        )
    ).all()
