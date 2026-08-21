"""API-тесты: initData-аутентификация, каталог, заказ, webhook (идемпотентность)."""
from __future__ import annotations

import pytest_asyncio
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database.base import Base
from app.database.session import get_session
from app.main import app


@pytest_asyncio.fixture
async def api_client(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:",
                                 poolclass=__import__("sqlalchemy.pool", fromlist=["StaticPool"]).StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session():
        async with sessionmaker() as s:
            yield s

    app.dependency_overrides[get_session] = override_session

    # Webhook-роут и dispatch используют get_sessionmaker/dispatch_fulfillment
    import app.api.routes as routes

    monkeypatch.setattr(routes, "get_sessionmaker", lambda: sessionmaker)

    async def noop_dispatch(order_id: str) -> None:
        return None

    monkeypatch.setattr(routes, "dispatch_fulfillment", noop_dispatch)

    client = TestClient(app)
    yield client, sessionmaker
    app.dependency_overrides.clear()


def _headers(init_data: str) -> dict:
    return {"X-Init-Data": init_data}


async def test_health_and_root(api_client):
    client, _ = api_client
    assert client.get("/health").status_code == 200
    assert client.get("/").json()["status"] == "running"


async def test_me_with_valid_initdata(api_client):
    from tests.test_initdata import make_init_data

    client, _ = api_client
    r = client.get("/api/v1/me", headers=_headers(make_init_data(777)))
    assert r.status_code == 200
    assert r.json()["telegram_id"] == 777


async def test_me_with_invalid_initdata_rejected(api_client):
    client, _ = api_client
    r = client.get("/api/v1/me", headers=_headers("auth_date=1&user=%7B%7D&hash=bad"))
    assert r.status_code == 401


async def test_catalog_returns_products(api_client):
    from tests.test_initdata import make_init_data

    client, _ = api_client
    r = client.get("/api/v1/catalog", headers=_headers(make_init_data(777)))
    assert r.status_code == 200
    products = r.json()["products"]
    assert {p["key"] for p in products} >= {"ipv4", "ipv6"}
    ipv4 = next(p for p in products if p["key"] == "ipv4")
    assert any(c["code"] == "r4" for c in ipv4["countries"])


async def test_create_order_balance(api_client):
    from tests.test_initdata import make_init_data

    client, _ = api_client
    init_data = make_init_data(888)
    # пополним баланс напрямую
    from app.models.enums import BalanceTxType

    _, sessionmaker = api_client
    async with sessionmaker() as s:
        from app.services.users import get_or_create_user
        from app.services.balance import change_balance
        from decimal import Decimal

        u, _ = await get_or_create_user(s, telegram_id=888, language_code="ru")
        await change_balance(s, user_id=u.id, amount=Decimal("10000"),
                             tx_type=BalanceTxType.DEPOSIT, idempotency_key="api:dep")
        await s.commit()

    r = client.post("/api/v1/orders", headers=_headers(init_data), json={
        "items": [{"product_key": "ipv4", "country_code": "r4", "type": "ipv4",
                   "period_days": 30, "count": 2, "protocol": "https"}],
        "method": "balance",
    })
    assert r.status_code == 200
    assert r.json()["status"] == "paid"

    # заказ виден в списке
    r2 = client.get("/api/v1/orders", headers=_headers(init_data))
    assert r2.status_code == 200
    assert len(r2.json()["orders"]) == 1


async def test_webhook_double_dispatch_processed_once(api_client):
    client, sessionmaker = api_client

    from app.integrations.providers.mock import MockProvider
    from app.integrations.providers.registry import set_provider
    from app.payments.mock import MockPaymentProvider
    from app.payments.registry import set_payment_provider

    provider = MockProvider()
    pay_provider = MockPaymentProvider()
    set_provider("mock", provider)
    set_payment_provider(pay_provider)

    async with sessionmaker() as s:
        from app.services.users import get_or_create_user
        from app.services.catalog import sync_catalog
        from app.services.cart import CartItem
        from app.services.checkout import checkout_from_cart
        from app.services.payments import create_payment

        u, _ = await get_or_create_user(s, telegram_id=999, language_code="ru")
        await sync_catalog(s, provider)
        await s.commit()
        order = await checkout_from_cart(s, provider, user=u, cart_items=[
            CartItem(product_key="ipv4", country_code="r4", type="ipv4",
                     period_days=30, count=1, protocol="https"),
        ])
        payment, intent = await create_payment(s, user=u, order=order, provider=pay_provider)
        await s.commit()
        pid = intent.provider_payment_id

    pay_provider.mark_succeeded(pid)
    payload = {"event": "payment.succeeded", "object": {"id": pid}}

    r1 = client.post("/payments/mock", json=payload)
    assert r1.status_code == 200

    from app.models import Order
    from sqlalchemy import select

    async with sessionmaker() as s:
        o = await s.scalar(select(Order))
        assert o.status.value == "paid"

    # Повторный webhook — не ломает состояние
    r2 = client.post("/payments/mock", json=payload)
    assert r2.status_code == 200
    async with sessionmaker() as s:
        from app.models import Payment

        payments = (await s.scalars(select(Payment))).all()
        assert len(payments) == 1
        assert payments[0].status.value == "succeeded"


async def test_admin_endpoints_rbac(api_client):
    from tests.test_initdata import make_init_data

    client, _ = api_client

    # Не-админ (telegram_id 777) → 403
    r = client.get("/api/v1/admin/dashboard", headers=_headers(make_init_data(777)))
    assert r.status_code == 403

    # Админ (telegram_id 1 — из ADMIN_IDS=[1] в env) → 200
    r = client.get("/api/v1/admin/dashboard", headers=_headers(make_init_data(1)))
    assert r.status_code == 200
    body = r.json()
    assert "revenue_today" in body
    assert "funnel" in body
    assert "top_products" in body

    # pricing / promocodes / provider доступны админу
    assert client.get("/api/v1/admin/pricing", headers=_headers(make_init_data(1))).status_code == 200
    assert client.get("/api/v1/admin/promocodes", headers=_headers(make_init_data(1))).status_code == 200
    assert client.get("/api/v1/admin/provider", headers=_headers(make_init_data(1))).status_code == 200
