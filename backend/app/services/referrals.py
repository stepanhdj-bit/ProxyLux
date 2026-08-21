"""Реферальная программа: начисление вознаграждений (логируется)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order, Referral, ReferralTransaction, User
from app.models.enums import BalanceTxType
from app.services.balance import change_balance
from app.utils.money import round_money, to_decimal


async def award_referral(session: AsyncSession, order: Order) -> ReferralTransaction | None:
    """Начисляет рефереру вознаграждение за выполненный заказ (идемпотентно)."""
    # Один заказ — одно начисление
    existing = await session.scalar(
        select(ReferralTransaction).where(ReferralTransaction.order_id == order.id)
    )
    if existing is not None:
        return existing

    user = await session.get(User, order.user_id)
    if user is None or user.referrer_id is None:
        return None

    referral = await session.scalar(
        select(Referral).where(
            Referral.referrer_id == user.referrer_id,
            Referral.referred_id == user.id,
            Referral.status == "active",
        )
    )
    if referral is None:
        return None

    amount = round_money(order.total_amount * to_decimal(referral.reward_percent) / Decimal("100"))
    if amount <= 0:
        return None

    tx = ReferralTransaction(
        referral_id=referral.id,
        order_id=order.id,
        amount=amount,
        status="pending",
        created_at=datetime.now(timezone.utc),
    )
    session.add(tx)
    await session.flush()

    await change_balance(
        session,
        user_id=referral.referrer_id,
        amount=amount,
        tx_type=BalanceTxType.REFERRAL_REWARD,
        idempotency_key=f"ref:{order.id}",
        description=f"Реферальное вознаграждение за заказ {str(order.id)[:8]}",
        order_id=order.id,
        referral_transaction_id=tx.id,
    )
    tx.status = "credited"
    tx.credited_at = datetime.now(timezone.utc)
    await session.flush()
    return tx


async def referral_stats(session: AsyncSession, user_id: uuid.UUID) -> dict:
    from sqlalchemy import func

    invited = await session.scalar(
        select(func.count()).select_from(Referral).where(
            Referral.referrer_id == user_id, Referral.status == "active"
        )
    )
    earned = await session.scalar(
        select(func.coalesce(func.sum(ReferralTransaction.amount), 0)).where(
            ReferralTransaction.referral_id.in_(
                select(Referral.id).where(Referral.referrer_id == user_id)
            ),
            ReferralTransaction.status == "credited",
        )
    )
    return {"invited": int(invited or 0), "earned": round_money(earned or 0)}
