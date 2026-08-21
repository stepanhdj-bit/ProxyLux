"""Ценообразование: себестоимость → цена клиента по правилам наценки.

Приоритет: override (точная цена товара) > правило страны > правило товара >
правило global > дефолтная наценка из конфига.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Country, PricingRule, PriceOverride, Product
from app.utils.money import (
    apply_fixed_markup,
    apply_percent_markup,
    floor_price,
    round_up_money,
)

MIN_MARGIN = Decimal("0.01")


async def resolve_customer_price(
    session: AsyncSession,
    *,
    product: Product,
    country: Country,
    period_days: int,
    unit_cost: Decimal,
) -> Decimal:
    """Цена клиента за 1 прокси с учётом override/правил/дефолта."""
    # 1. Индивидуальная цена товара (побеждает всё)
    override = await session.scalar(
        select(PriceOverride).where(
            PriceOverride.is_active.is_(True),
            PriceOverride.product_id == product.id,
            PriceOverride.country_id == country.id,
            (PriceOverride.period_days.is_(None)) | (PriceOverride.period_days == period_days),
        )
    )
    if override is not None:
        return override.customer_price

    # 2. Правила наценки (специфичнее — выше)
    rule = await _pick_rule(session, product, country)
    if rule is not None:
        if rule.rule_type == "fixed_markup":
            price = apply_fixed_markup(unit_cost, rule.value)
        else:
            price = apply_percent_markup(unit_cost, rule.value)
    else:
        price = apply_percent_markup(unit_cost, get_settings().default_markup_percent)

    price = round_up_money(price)
    # Защита от отрицательной маржи
    return max(price, floor_price(unit_cost, MIN_MARGIN))


async def _pick_rule(session: AsyncSession, product: Product, country: Country) -> PricingRule | None:
    rules = (
        await session.scalars(
            select(PricingRule).where(
                PricingRule.is_active.is_(True),
                or_(
                    PricingRule.scope == "global",
                    (PricingRule.scope == "product") & (PricingRule.product_id == product.id),
                    (PricingRule.scope == "country") & (PricingRule.country_id == country.id),
                ),
            ).order_by(PricingRule.priority.desc())
        )
    ).all()

    def specificity(rule: PricingRule) -> int:
        if rule.scope == "country" and rule.country_id == country.id:
            return 3
        if rule.scope == "product" and rule.product_id == product.id:
            return 2
        return 1

    if not rules:
        return None
    return max(rules, key=lambda r: (specificity(r), r.priority))
