"""Платежи: отделены от логики магазина за PaymentProviderInterface.

Оплата считается подтверждённой ТОЛЬКО после серверной проверки:
webhook (с проверкой подписи) или check_payment по API провайдера.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order, Payment, User
from app.models.enums import PaymentStatus
from app.payments.base import PaymentProviderInterface
from app.services.analytics import record_event
from app.services.errors import PaymentNotFoundError
from app.services.orders import mark_paid


@dataclass
class PaymentIntent:
    provider: str
    provider_payment_id: str
    confirmation_url: str | None
    amount: Decimal
    currency: str


async def create_payment(
    session: AsyncSession,
    *,
    user: User,
    order: Order,
    provider: PaymentProviderInterface,
) -> tuple[Payment, PaymentIntent]:
    payment = Payment(
        user_id=user.id,
        order_id=order.id,
        provider=provider.name,
        idempotency_key=f"pm_{order.id}",  # один платёж на заказ
        amount=order.total_amount,
        currency=order.currency,
        status=PaymentStatus.PENDING,
    )
    session.add(payment)
    await session.flush()

    intent = await provider.create_payment(payment=payment, order=order, user=user)
    payment.provider_payment_id = intent.provider_payment_id
    await session.flush()
    await record_event(session, event_name="payment_created", user_id=user.id,
                       properties={"order_id": str(order.id), "provider": provider.name})
    return payment, intent


async def confirm_payment(
    session: AsyncSession,
    *,
    provider: PaymentProviderInterface,
    provider_payment_id: str,
) -> tuple[Payment | None, Order | None, bool]:
    """Идемпотентное подтверждение оплаты.

    Возвращает (payment, order, newly_confirmed). При повторном вызове
    (повторный webhook) возвращает уже существующий платёж без повторной
    обработки — заказ НЕ обрабатывается дважды.
    """
    payment = await session.scalar(
        select(Payment).where(
            Payment.provider == provider.name,
            Payment.provider_payment_id == provider_payment_id,
        )
    )
    if payment is None:
        raise PaymentNotFoundError(f"payment {provider_payment_id} not found")

    order = await session.get(Order, payment.order_id) if payment.order_id else None

    if payment.status == PaymentStatus.SUCCEEDED:
        return payment, order, False  # повторный webhook → no-op

    status = await provider.check_payment(provider_payment_id)
    if status != "succeeded":
        if status == "canceled":
            payment.status = PaymentStatus.CANCELED
            await session.flush()
        return payment, order, False

    payment.status = PaymentStatus.SUCCEEDED
    await session.flush()

    # Пополнение баланса (order_id is NULL)
    if payment.order_id is None:
        await _credit_topup(session, payment)
        await record_event(session, event_name="payment_success", user_id=payment.user_id,
                           properties={"topup": str(payment.amount)})
        return payment, None, True

    paid = await mark_paid(session, order.id)
    if not paid:
        return payment, order, False

    await record_event(session, event_name="payment_success", user_id=payment.user_id,
                       properties={"order_id": str(order.id)})
    return payment, order, True


async def _credit_topup(session: AsyncSession, payment: Payment) -> None:
    from app.models.enums import BalanceTxType

    from app.services.balance import change_balance

    await change_balance(
        session,
        user_id=payment.user_id,
        amount=payment.amount,
        tx_type=BalanceTxType.DEPOSIT,
        idempotency_key=f"topup:{payment.id}",
        description="Пополнение баланса",
        payment_id=payment.id,
    )


async def create_topup_payment(
    session: AsyncSession,
    *,
    user: User,
    amount: Decimal,
    provider: PaymentProviderInterface,
) -> tuple[Payment, PaymentIntent]:
    payment = Payment(
        user_id=user.id,
        order_id=None,
        provider=provider.name,
        idempotency_key=f"topup_{uuid.uuid4().hex[:16]}",
        amount=amount,
        currency=user.currency,
        status=PaymentStatus.PENDING,
    )
    session.add(payment)
    await session.flush()

    intent = await provider.create_payment(payment=payment, order=None, user=user)
    payment.provider_payment_id = intent.provider_payment_id
    await session.flush()
    return payment, intent


async def refund_payment(
    session: AsyncSession,
    *,
    payment: Payment,
    provider: PaymentProviderInterface,
    amount: Decimal | None = None,
) -> bool:
    result = await provider.refund_payment(payment, amount=amount)
    if result:
        payment.status = PaymentStatus.REFUNDED
        await session.flush()
    return result
