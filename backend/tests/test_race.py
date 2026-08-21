"""Race conditions: конкурентная двойная закупка и двойной webhook.

Используется файловая SQLite с WAL + отдельные соединения (NullPool) —
это позволяет реально параллельным сессиям конкурировать за один заказ.
Гарантия «одна закупка» обеспечивается слоями в fulfillment (CAS-статус +
unique(order_item_id) placeholder + UNIQUE(provider, provider_order_id)).
"""
import asyncio
import os
import tempfile
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.database.base import Base
from app.integrations.providers.errors import ProviderTemporaryError
from app.integrations.providers.mock import MockProvider
from app.integrations.providers.registry import reset_providers, set_provider
from app.models import Order, ProviderOrder, ProxyAccount
from app.models.enums import BalanceTxType, OrderStatus
from app.payments.mock import MockPaymentProvider
from app.payments.registry import reset_payment_provider, set_payment_provider
from app.services.balance import change_balance
from app.services.cart import CartItem
from app.services.catalog import sync_catalog
from app.services.checkout import checkout_from_cart, checkout_with_balance
from app.services.fulfillment import fulfill_order
from app.services.notifications import LogNotifier
from app.services.payments import confirm_payment, create_payment
from app.services.users import get_or_create_user


def _item(count: int = 5) -> CartItem:
    return CartItem(product_key="ipv4", country_code="r4", type="ipv4",
                    period_days=30, count=count, protocol="https")


async def _file_sessionmaker():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path}", poolclass=NullPool, connect_args={"timeout": 30}
    )
    async with engine.begin() as conn:
        await conn.exec_driver_sql("PRAGMA journal_mode=WAL")
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, expire_on_commit=False)
    return engine, sm, path


async def _register_global_sessionmaker(sm):
    import app.database.session as session_module

    session_module._sessionmaker = sm
    return sm


async def test_concurrent_fulfillment_buys_once():
    engine, sm, path = await _file_sessionmaker()
    await _register_global_sessionmaker(sm)
    provider = MockProvider()
    set_provider("mock", provider)
    try:
        async with sm() as s:
            await sync_catalog(s, provider)
            user, _ = await get_or_create_user(s, telegram_id=1, language_code="ru")
            await change_balance(s, user_id=user.id, amount=Decimal("100000"),
                                 tx_type=BalanceTxType.DEPOSIT, idempotency_key="race:dep")
            await s.commit()
            order = await checkout_with_balance(s, provider=provider, user=user,
                                                cart_items=[_item(5)])
            await s.commit()
            order_id = order.id

        # Медленный buy, чтобы worker'ы реально пересеклись
        original_buy = provider.buy

        async def slow_buy(*args, **kwargs):
            await asyncio.sleep(0.1)
            return await original_buy(*args, **kwargs)

        provider.buy = slow_buy

        async def run():
            async with sm() as s:
                try:
                    await fulfill_order(s, provider, order_id, LogNotifier())
                    await s.commit()
                except (ProviderTemporaryError, Exception):
                    await s.rollback()

        await asyncio.gather(run(), run(), run())

        async with sm() as s:
            po = (await s.scalars(select(ProviderOrder).where(ProviderOrder.order_id == order_id))).all()
            accounts = (await s.scalars(select(ProxyAccount).where(ProxyAccount.order_id == order_id))).all()
            final_order = await s.get(Order, order_id)

        assert len(po) == 1
        assert len(provider._proxies) == 1
        assert len(accounts) == 5
        assert final_order.status == OrderStatus.COMPLETED
    finally:
        reset_providers()
        await engine.dispose()
        if os.path.exists(path):
            os.remove(path)
        import app.database.session as session_module

        session_module._sessionmaker = None


async def test_payment_double_confirm_no_double_credit():
    engine, sm, path = await _file_sessionmaker()
    await _register_global_sessionmaker(sm)
    provider = MockProvider()
    pay_provider = MockPaymentProvider()
    set_provider("mock", provider)
    set_payment_provider(pay_provider)
    try:
        async with sm() as s:
            await sync_catalog(s, provider)
            user, _ = await get_or_create_user(s, telegram_id=2, language_code="ru")
            await s.commit()
            order = await checkout_from_cart(s, provider=provider, user=user, cart_items=[_item(1)])
            payment, intent = await create_payment(s, user=user, order=order, provider=pay_provider)
            await s.commit()
            order_id = order.id
            pid = intent.provider_payment_id

        pay_provider.mark_succeeded(pid)

        async def confirm():
            async with sm() as s:
                try:
                    await confirm_payment(s, provider=pay_provider, provider_payment_id=pid)
                    await s.commit()
                except Exception:
                    await s.rollback()

        await asyncio.gather(confirm(), confirm(), confirm())

        async with sm() as s:
            final_order = await s.get(Order, order_id)
        assert final_order.status == OrderStatus.PAID
    finally:
        reset_providers()
        reset_payment_provider()
        await engine.dispose()
        if os.path.exists(path):
            os.remove(path)
        import app.database.session as session_module

        session_module._sessionmaker = None
