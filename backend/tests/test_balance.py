"""Ledger: идемпотентность и корректность."""
from decimal import Decimal

import pytest

from app.models import BalanceTransaction
from app.models.enums import BalanceTxType
from app.services.balance import change_balance
from app.services.errors import InsufficientBalanceError
from sqlalchemy import select


async def test_change_balance_credits(session, user):
    tx = await change_balance(session, user_id=user.id, amount=Decimal("100"),
                              tx_type=BalanceTxType.DEPOSIT, idempotency_key="k1")
    await session.commit()
    assert tx.balance_after == Decimal("100")
    assert user.balance == Decimal("100")


async def test_idempotency_same_key_applied_once(session, user):
    await change_balance(session, user_id=user.id, amount=Decimal("50"),
                         tx_type=BalanceTxType.DEPOSIT, idempotency_key="k2")
    await session.commit()
    # Повторный вызов с тем же ключом — НЕ меняет баланс
    await change_balance(session, user_id=user.id, amount=Decimal("50"),
                         tx_type=BalanceTxType.DEPOSIT, idempotency_key="k2")
    await session.commit()
    assert user.balance == Decimal("50")
    count = len((await session.scalars(select(BalanceTransaction).where(
        BalanceTransaction.idempotency_key == "k2"))).all())
    assert count == 1


async def test_insufficient_balance_rejected(session, user):
    with pytest.raises(InsufficientBalanceError):
        await change_balance(session, user_id=user.id, amount=Decimal("-1"),
                             tx_type=BalanceTxType.PURCHASE, idempotency_key="k3")
    await session.rollback()
    await session.refresh(user)
    assert user.balance == Decimal("0")
