"""Платежи: идемпотентный webhook, оплата с баланса, топ-ап."""
from decimal import Decimal

import pytest

from app.models.enums import OrderStatus, PaymentStatus
from app.services.cart import CartItem
from app.services.checkout import checkout_from_cart, checkout_with_balance
from app.services.payments import confirm_payment, create_payment, create_topup_payment


def _item() -> CartItem:
    return CartItem(product_key="ipv4", country_code="r4", type="ipv4",
                    period_days=30, count=1, protocol="https")


async def test_card_payment_double_webhook_processed_once(seeded, session, user, payment_provider):
    order = await checkout_from_cart(session, provider=seeded, user=user, cart_items=[_item()])
    payment, intent = await create_payment(
        session, user=user, order=order, provider=payment_provider
    )
    await session.commit()
    assert payment.status == PaymentStatus.PENDING

    # Симулируем успех на стороне провайдера
    payment_provider.mark_succeeded(intent.provider_payment_id)

    p1, o1, confirmed1 = await confirm_payment(
        session, provider=payment_provider, provider_payment_id=intent.provider_payment_id
    )
    await session.commit()
    assert confirmed1 is True
    assert o1.status == OrderStatus.PAID

    # Повторный webhook → НЕ обрабатывается повторно
    p2, o2, confirmed2 = await confirm_payment(
        session, provider=payment_provider, provider_payment_id=intent.provider_payment_id
    )
    await session.commit()
    assert confirmed2 is False
    assert o2.status == OrderStatus.PAID
    assert p2.status == PaymentStatus.SUCCEEDED


async def test_payment_unknown_status_not_paid(seeded, session, user, payment_provider):
    order = await checkout_from_cart(session, provider=seeded, user=user, cart_items=[_item()])
    payment, intent = await create_payment(
        session, user=user, order=order, provider=payment_provider
    )
    await session.commit()
    # Статус ещё pending → подтверждения нет
    p, o, confirmed = await confirm_payment(
        session, provider=payment_provider, provider_payment_id=intent.provider_payment_id
    )
    await session.commit()
    assert confirmed is False
    assert o.status == OrderStatus.PENDING_PAYMENT


async def test_balance_checkout_debits_and_paid(seeded, session, user):
    # Пополним баланс
    from app.models.enums import BalanceTxType
    from app.services.balance import change_balance

    await change_balance(session, user_id=user.id, amount=Decimal("1000"),
                         tx_type=BalanceTxType.DEPOSIT, idempotency_key="topup:test")
    await session.commit()

    order = await checkout_with_balance(session, provider=seeded, user=user, cart_items=[_item()])
    await session.commit()
    assert order.status == OrderStatus.PAID
    # 154.70 (119 × 1.3) списано
    assert user.balance == Decimal("845.30")


async def test_balance_checkout_insufficient(seeded, session, user):
    from app.services.errors import InsufficientBalanceError

    with pytest.raises(InsufficientBalanceError):
        await checkout_with_balance(session, provider=seeded, user=user, cart_items=[_item()])
    await session.rollback()


async def test_topup_payment_credits_balance(seeded, session, user, payment_provider):
    payment, intent = await create_topup_payment(
        session, user=user, amount=Decimal("500"), provider=payment_provider
    )
    await session.commit()
    assert payment.order_id is None

    payment_provider.mark_succeeded(intent.provider_payment_id)
    p, o, confirmed = await confirm_payment(
        session, provider=payment_provider, provider_payment_id=intent.provider_payment_id
    )
    await session.commit()
    assert confirmed is True
    assert o is None  # для топ-апа заказа нет
    assert user.balance == Decimal("500")
