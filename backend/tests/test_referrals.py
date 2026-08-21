"""Реферальная программа."""
from decimal import Decimal

from sqlalchemy import select

from app.models import Referral, ReferralTransaction
from app.models.enums import BalanceTxType
from app.services.balance import change_balance
from app.services.cart import CartItem
from app.services.checkout import checkout_with_balance
from app.services.fulfillment import fulfill_order


async def _make_referral(session, referrer, referred):
    referred.referrer_id = referrer.id
    session.add(Referral(referrer_id=referrer.id, referred_id=referred.id,
                         reward_percent=Decimal("10")))
    await session.commit()


async def test_referral_reward_on_completed_order(seeded, session, user, referrer, provider, notifier):
    await _make_referral(session, referrer, user)

    await change_balance(session, user_id=user.id, amount=Decimal("10000"),
                         tx_type=BalanceTxType.DEPOSIT, idempotency_key="dep:1")
    await session.commit()

    item = CartItem(product_key="ipv4", country_code="r4", type="ipv4",
                    period_days=30, count=1, protocol="https")
    order = await checkout_with_balance(session, provider=seeded, user=user, cart_items=[item])
    await session.commit()

    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()

    # Реферер получил 10% от 154.70 = 15.47
    txs = (await session.scalars(
        select(ReferralTransaction).where(ReferralTransaction.order_id == order.id)
    )).all()
    assert len(txs) == 1
    assert txs[0].amount == Decimal("15.47")
    assert txs[0].status == "credited"
    assert referrer.balance == Decimal("15.47")


async def test_referral_reward_idempotent(seeded, session, user, referrer, provider, notifier):
    await _make_referral(session, referrer, user)
    await change_balance(session, user_id=user.id, amount=Decimal("10000"),
                         tx_type=BalanceTxType.DEPOSIT, idempotency_key="dep:2")
    await session.commit()

    item = CartItem(product_key="ipv4", country_code="r4", type="ipv4",
                    period_days=30, count=1, protocol="https")
    order = await checkout_with_balance(session, provider=seeded, user=user, cart_items=[item])
    await session.commit()

    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()
    await fulfill_order(session, provider, order.id, notifier)  # повторно
    await session.commit()

    txs = (await session.scalars(
        select(ReferralTransaction).where(ReferralTransaction.order_id == order.id)
    )).all()
    assert len(txs) == 1
    assert referrer.balance == Decimal("15.47")  # начислено один раз
