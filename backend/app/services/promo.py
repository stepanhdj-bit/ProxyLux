"""Промокоды."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PromoCode, PromoUsage, User
from app.models.enums import DiscountType
from app.services.errors import PromoError
from app.utils.money import round_money, to_decimal


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def validate_and_compute(
    session: AsyncSession,
    *,
    code: str,
    user: User,
    subtotal: Decimal,
    proxy_types: set[str],
) -> tuple[PromoCode, Decimal]:
    """Проверяет промокод и возвращает (promo, скидка)."""
    promo = await session.scalar(select(PromoCode).where(PromoCode.code == code.strip().upper()))
    if promo is None or not promo.is_active:
        raise PromoError("Промокод не найден или неактивен.")
    if promo.expires_at is not None and promo.expires_at < _utcnow():
        raise PromoError("Срок действия промокода истёк.")
    if promo.max_uses is not None and promo.used_count >= promo.max_uses:
        raise PromoError("Лимит использований промокода исчерпан.")
    if subtotal < promo.min_order_amount:
        raise PromoError(
            f"Промокод действует от {promo.min_order_amount} {get_currency(promo, user)}."
        )

    scope = promo.scope or {}
    allowed_types = scope.get("proxy_types")
    if allowed_types and not proxy_types.issubset(set(allowed_types)):
        raise PromoError("Промокод не действует на выбранные категории.")

    if promo.discount_type == DiscountType.PERCENT:
        discount = subtotal * promo.value / Decimal("100")
    else:
        discount = promo.value
    discount = round_money(min(discount, subtotal))
    return promo, discount


def get_currency(promo: PromoCode, user: User) -> str:
    return user.currency


async def register_usage(
    session: AsyncSession,
    *,
    promo: PromoCode,
    user_id,
    order_id,
    discount_amount: Decimal,
) -> PromoUsage:
    usage = PromoUsage(
        promo_code_id=promo.id,
        user_id=user_id,
        order_id=order_id,
        discount_amount=discount_amount,
        created_at=_utcnow(),
    )
    session.add(usage)
    promo.used_count = (promo.used_count or 0) + 1
    await session.flush()
    return usage


async def create_promo_code(
    session: AsyncSession,
    *,
    code: str,
    discount_type: str,
    value: Decimal,
    max_uses: int | None = None,
    min_order_amount: Decimal = Decimal("0"),
    expires_at: datetime | None = None,
    scope: dict | None = None,
) -> PromoCode:
    promo = PromoCode(
        code=code.strip().upper(),
        discount_type=DiscountType(discount_type),
        value=to_decimal(value),
        max_uses=max_uses,
        min_order_amount=to_decimal(min_order_amount),
        expires_at=expires_at,
        scope=scope,
    )
    session.add(promo)
    await session.flush()
    return promo
