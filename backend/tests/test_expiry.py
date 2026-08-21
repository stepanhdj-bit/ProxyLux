"""Продление даты, авто-истечение, предупреждения."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.models import ProxyAccount
from app.models.enums import BalanceTxType, ProxyAccountStatus
from app.services.balance import change_balance
from app.services.cart import CartItem
from app.services.checkout import checkout_with_balance
from app.services.fulfillment import fulfill_order
from app.services.notifications import LogNotifier
from app.services.proxies import (
    mark_expired_proxies,
    notify_expiring_proxies,
    renew_proxy,
)


async def _buy_one(seeded, session, user, provider, notifier) -> ProxyAccount:
    await change_balance(session, user_id=user.id, amount=Decimal("100000"),
                         tx_type=BalanceTxType.DEPOSIT, idempotency_key=f"dep:{user.id}:exp")
    await session.commit()
    order = await checkout_with_balance(
        session, provider=seeded, user=user,
        cart_items=[CartItem(product_key="ipv4", country_code="r4", type="ipv4",
                             period_days=30, count=1, protocol="https")],
    )
    await session.commit()
    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()
    return (await session.scalars(
        select(ProxyAccount).where(ProxyAccount.order_id == order.id)
    )).first()


async def test_renew_extends_expire(seeded, session, user, provider, notifier):
    account = await _buy_one(seeded, session, user, provider, notifier)
    assert account.expire_at is None  # mock не отдаёт expire

    await renew_proxy(session, provider, user=user, proxy_account=account, period_days=90)
    await session.commit()

    account = await session.get(ProxyAccount, account.id)
    assert account.expire_at is not None
    # продление на ~90 дней вперёд
    assert account.expire_at >= datetime.now(timezone.utc) + timedelta(days=89)


async def test_mark_expired_proxies(seeded, session, user, provider, notifier):
    account = await _buy_one(seeded, session, user, provider, notifier)
    account.expire_at = datetime.now(timezone.utc) - timedelta(days=1)
    await session.commit()

    count = await mark_expired_proxies(session)
    await session.commit()

    assert count == 1
    account = await session.get(ProxyAccount, account.id)
    assert account.status == ProxyAccountStatus.EXPIRED


async def test_mark_expired_skips_future(seeded, session, user, provider, notifier):
    account = await _buy_one(seeded, session, user, provider, notifier)
    account.expire_at = datetime.now(timezone.utc) + timedelta(days=30)
    await session.commit()

    count = await mark_expired_proxies(session)
    await session.commit()

    assert count == 0
    account = await session.get(ProxyAccount, account.id)
    assert account.status == ProxyAccountStatus.ACTIVE


async def test_notify_expiring_once(seeded, session, user, provider, notifier):
    account = await _buy_one(seeded, session, user, provider, notifier)
    account.expire_at = datetime.now(timezone.utc) + timedelta(days=1)
    await session.commit()

    n = LogNotifier()
    notified = await notify_expiring_proxies(session, n)
    await session.commit()

    assert notified == 1
    assert len(n.sent) == 1
    account = await session.get(ProxyAccount, account.id)
    assert account.expire_notified_at is not None

    # Повторный вызов — без дублей
    n2 = LogNotifier()
    notified2 = await notify_expiring_proxies(session, n2)
    await session.commit()
    assert notified2 == 0
    assert len(n2.sent) == 0


async def test_notify_expiring_skips_auto_renew(seeded, session, user, provider, notifier):
    account = await _buy_one(seeded, session, user, provider, notifier)
    account.expire_at = datetime.now(timezone.utc) + timedelta(days=1)
    account.auto_renew = True
    await session.commit()

    n = LogNotifier()
    notified = await notify_expiring_proxies(session, n)
    await session.commit()
    assert notified == 0  # автопродление обрабатывается отдельной задачей
