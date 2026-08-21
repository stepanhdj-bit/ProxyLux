"""Продление: все прокси, проверка баланса."""
from decimal import Decimal

import pytest

from app.models.enums import BalanceTxType
from app.services.balance import change_balance
from app.services.cart import CartItem
from app.services.checkout import checkout_with_balance
from app.services.errors import InsufficientBalanceError
from app.services.fulfillment import fulfill_order
from app.services.proxies import renew_all_proxies


async def _paid(seeded, session, user, count=2, bal="100000", key="dep"):
    await change_balance(session, user_id=user.id, amount=Decimal(bal),
                         tx_type=BalanceTxType.DEPOSIT, idempotency_key=f"{key}:{user.id}")
    await session.commit()
    order = await checkout_with_balance(
        session, provider=seeded, user=user,
        cart_items=[CartItem(product_key="ipv4", country_code="r4", type="ipv4",
                             period_days=30, count=count, protocol="https")],
    )
    await session.commit()
    return order


async def test_renew_all_proxies(seeded, session, user, provider, notifier):
    order = await _paid(seeded, session, user, count=2)
    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()

    balance_before = user.balance
    result = await renew_all_proxies(session, provider, user=user, period_days=30)
    await session.commit()

    assert result["renewed"] == 2
    assert result["total_charged"] > 0
    assert user.balance == balance_before - result["total_charged"]


async def test_renew_all_insufficient_balance_no_partial(seeded, session, user, provider, notifier):
    order = await _paid(seeded, session, user, count=2)
    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()

    # Обнуляем баланс → должно упасть ДО продления у поставщика
    await change_balance(session, user_id=user.id, amount=-user.balance,
                         tx_type=BalanceTxType.ADMIN_ADJUSTMENT, idempotency_key="zero")
    await session.commit()

    with pytest.raises(InsufficientBalanceError):
        await renew_all_proxies(session, provider, user=user, period_days=30)
    await session.rollback()
