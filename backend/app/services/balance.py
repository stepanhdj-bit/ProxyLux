"""Ledger: все операции с балансом — только через change_balance."""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BalanceTransaction, User
from app.models.enums import BalanceTxType
from app.services.errors import InsufficientBalanceError


async def change_balance(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    amount: Decimal,
    tx_type: BalanceTxType,
    idempotency_key: str,
    description: str | None = None,
    order_id: uuid.UUID | None = None,
    payment_id: uuid.UUID | None = None,
    referral_transaction_id: uuid.UUID | None = None,
) -> BalanceTransaction:
    """Атомарно меняет баланс и пишет ledger-запись.

    Идемпотентность: повторный вызов с тем же idempotency_key возвращает
    существующую запись без повторного изменения баланса.
    """
    existing = await session.scalar(
        select(BalanceTransaction).where(BalanceTransaction.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing

    try:
        async with session.begin_nested():
            user = await session.scalar(
                select(User).where(User.id == user_id).with_for_update()
            )
            if user is None:
                raise ValueError("user not found")
            new_balance = user.balance + amount
            if new_balance < 0:
                raise InsufficientBalanceError()
            user.balance = new_balance
            tx = BalanceTransaction(
                user_id=user_id,
                type=tx_type,
                amount=amount,
                balance_after=new_balance,
                order_id=order_id,
                payment_id=payment_id,
                referral_transaction_id=referral_transaction_id,
                description=description,
                idempotency_key=idempotency_key,
            )
            session.add(tx)
            await session.flush()
        return tx
    except IntegrityError:
        # Гонка: тот же idempotency_key закоммичен параллельно
        existing = await session.scalar(
            select(BalanceTransaction).where(BalanceTransaction.idempotency_key == idempotency_key)
        )
        if existing is not None:
            return existing
        raise


async def get_balance(session: AsyncSession, user_id: uuid.UUID) -> Decimal:
    user = await session.get(User, user_id)
    return user.balance if user else Decimal("0")


async def list_transactions(
    session: AsyncSession, user_id: uuid.UUID, limit: int = 20
) -> list[BalanceTransaction]:
    """История операций пользователя (последние первыми)."""
    return (
        await session.scalars(
            select(BalanceTransaction)
            .where(BalanceTransaction.user_id == user_id)
            .order_by(BalanceTransaction.created_at.desc())
            .limit(limit)
        )
    ).all()
