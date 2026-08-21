"""История операций и оповещение админа о новых пользователях."""
import asyncio
from decimal import Decimal

from app.models.enums import BalanceTxType
from app.services.balance import change_balance, list_transactions
from app.services.users import get_or_create_user


async def test_list_transactions_order_desc(session, user):
    await change_balance(session, user_id=user.id, amount=Decimal("100"),
                         tx_type=BalanceTxType.DEPOSIT, idempotency_key="h1")
    await session.commit()
    # SQLite хранит секунды — гарантируем разное время записей
    await asyncio.sleep(1.05)
    await change_balance(session, user_id=user.id, amount=Decimal("-30"),
                         tx_type=BalanceTxType.PURCHASE, idempotency_key="h2")
    await session.commit()

    txs = await list_transactions(session, user.id, limit=10)
    assert len(txs) == 2
    # Первой — последняя операция (покупка)
    assert txs[0].type == BalanceTxType.PURCHASE
    assert txs[1].type == BalanceTxType.DEPOSIT


async def test_get_or_create_user_flags_created(session):
    user, created = await get_or_create_user(session, telegram_id=555, language_code="ru")
    assert created is True
    same, created2 = await get_or_create_user(session, telegram_id=555, language_code="ru")
    assert created2 is False
    assert same.id == user.id
