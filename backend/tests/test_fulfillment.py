"""Автовыдача: одна закупка на заказ, retry, отказы по цене/наличию."""
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import Order, ProviderOrder, ProxyAccount
from app.models.enums import BalanceTxType, OrderStatus
from app.services.balance import change_balance
from app.services.cart import CartItem
from app.services.checkout import checkout_with_balance
from app.services.fulfillment import fulfill_order
from app.integrations.providers.errors import ProviderTemporaryError


def _item(count: int = 3) -> CartItem:
    return CartItem(product_key="ipv4", country_code="r4", type="ipv4",
                    period_days=30, count=count, protocol="https")


async def _paid_order(seeded, session, user, count: int = 3) -> Order:
    await change_balance(session, user_id=user.id, amount=Decimal("100000"),
                         tx_type=BalanceTxType.DEPOSIT, idempotency_key=f"topup:{user.id}:{count}")
    await session.commit()
    order = await checkout_with_balance(session, provider=seeded, user=user,
                                        cart_items=[_item(count)])
    await session.commit()
    return order


async def test_fulfillment_buys_once_and_delivers(seeded, session, user, provider, notifier):
    order = await _paid_order(seeded, session, user, count=3)

    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()

    order = await session.get(Order, order.id)
    assert order.status == OrderStatus.COMPLETED

    accounts = (await session.scalars(select(ProxyAccount).where(ProxyAccount.order_id == order.id))).all()
    assert len(accounts) == 3
    # Пароли зашифрованы, не в открытом виде
    assert all(a.password_enc and a.password_enc != "mockpass" for a in accounts)

    # Ровно одна закупка у поставщика
    assert len(provider._proxies) == 1
    po = (await session.scalars(select(ProviderOrder).where(ProviderOrder.order_id == order.id))).all()
    assert len(po) == 1


async def test_double_fulfillment_no_double_buy(seeded, session, user, provider, notifier):
    order = await _paid_order(seeded, session, user, count=2)

    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()
    # Второй вызов (например, повторный job) — no-op
    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()

    assert len(provider._proxies) == 1  # куплено один раз
    accounts = (await session.scalars(select(ProxyAccount).where(ProxyAccount.order_id == order.id))).all()
    assert len(accounts) == 2


async def test_retry_after_transient_buy_failure(seeded, session, user, provider, notifier):
    order = await _paid_order(seeded, session, user, count=1)
    provider.fail_next["buy"] = 1

    with pytest.raises(ProviderTemporaryError):
        await fulfill_order(session, provider, order.id, notifier)
    await session.rollback()

    # Статус — PURCHASING (закупка не завершена)
    order = await session.get(Order, order.id)
    assert order.status == OrderStatus.PURCHASING

    # Повторный запуск (retry) — resume, дозакупка, успех
    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()

    order = await session.get(Order, order.id)
    assert order.status == OrderStatus.COMPLETED
    assert len(provider._proxies) == 1  # только одна успешная покупка


async def test_price_change_above_tolerance_fails_order(seeded, session, user, provider, notifier):
    order = await _paid_order(seeded, session, user, count=1)

    # Резко меняем цену поставщика после снапшота
    info = provider._catalog[("ipv4", "r4")]
    provider._catalog[("ipv4", "r4")] = info.__class__(
        code=info.code, name=info.name, type=info.type, tier_edges=info.tier_edges,
        prices=tuple(p * 2 for p in info.prices),
    )

    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()

    order = await session.get(Order, order.id)
    assert order.status == OrderStatus.FAILED
    assert "Цена поставщика изменилась" in (order.failure_reason or "")
    # Ничего не куплено
    assert len(provider._proxies) == 0
    # Админ уведомлён (LogNotifier не падает; проверяем сообщение пользователю)
    assert any("платёж в безопасности" in text for _, text in notifier.sent)


async def test_insufficient_provider_funds_fails_order(seeded, session, user, provider, notifier):
    provider._balance = Decimal("0")
    order = await _paid_order(seeded, session, user, count=1)

    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()

    order = await session.get(Order, order.id)
    assert order.status == OrderStatus.FAILED
    assert len(provider._proxies) == 0


async def test_fulfillment_reports_progress(seeded, session, user, provider, notifier):
    order = await _paid_order(seeded, session, user, count=2)
    steps: list[str] = []

    async def on_progress(text: str) -> None:
        steps.append(text)

    await fulfill_order(session, provider, order.id, notifier, on_progress)
    await session.commit()

    joined = " | ".join(steps)
    assert "Проверяем цену" in joined
    assert "Оформляем заказ" in joined
    assert "Получаем прокси" in joined
    assert "Готово" in joined


async def test_auto_renew_flag_on_proxy_account(seeded, session, user, provider, notifier):
    from app.models import ProxyAccount

    order = await _paid_order(seeded, session, user, count=1)
    await fulfill_order(session, provider, order.id, notifier)
    await session.commit()

    account = (await session.scalars(
        select(ProxyAccount).where(ProxyAccount.order_id == order.id)
    )).first()
    assert account is not None
    assert account.auto_renew is False

    account.auto_renew = True
    account.auto_renew_period_days = 30
    await session.commit()

    account = await session.get(ProxyAccount, account.id)
    assert account.auto_renew is True
    assert account.auto_renew_period_days == 30
