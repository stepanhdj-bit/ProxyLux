"""REST API: Mini App + webhooks. Все endpoints требуют initData (кроме webhook'ов)."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.session import get_session, get_sessionmaker
from app.integrations.providers.registry import configured_providers, get_provider
from app.models import Order, ProxyAccount, User
from app.payments.registry import get_payment_provider
from app.services.cart import CartItem
from app.services.catalog import get_catalog, sync_catalog
from app.services.checkout import checkout_from_cart, checkout_with_balance
from app.services.dispatch import dispatch_fulfillment
from app.services.errors import (
    CartEmptyError,
    InsufficientBalanceError,
    ItemUnavailableError,
    PromoError,
    ServiceError,
)
from app.services.orders import get_order, list_user_orders
from app.services.payments import confirm_payment, create_payment, create_topup_payment
from app.services.proxies import list_user_proxies, renew_proxy
from app.services.referrals import referral_stats
from app.utils.crypto import SecretCipher
from app.utils.money import round_money

from .deps import current_user, rate_limit, require_admin

router = APIRouter()
v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(rate_limit)])


# ---------------------------------------------------------------- schemas

class CartItemIn(BaseModel):
    product_key: str
    country_code: str
    type: str
    period_days: int
    count: int = Field(ge=1, le=10000)
    protocol: str = "https"
    # Поставщик позиции (мультипровайдер); None = определить автоматически
    provider: str | None = None


class OrderCreateIn(BaseModel):
    items: list[CartItemIn]
    promo_code: str | None = None
    method: str = "card"  # card | balance


class TopupIn(BaseModel):
    amount: Decimal = Field(gt=0)


class LanguageIn(BaseModel):
    language_code: str = Field(pattern="^(ru|en)$")


class RenewIn(BaseModel):
    period_days: int = Field(ge=30, le=360)


class CartSetIn(BaseModel):
    items: list[CartItemIn] = []


def _to_cart_items(items: list[CartItemIn]) -> list[CartItem]:
    return [
        CartItem(
            product_key=i.product_key, country_code=i.country_code, type=i.type,
            period_days=i.period_days, count=i.count, protocol=i.protocol,
            provider=i.provider,
        )
        for i in items
    ]


# ---------------------------------------------------------------- me

@v1.get("/me")
async def me(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from app.services.admin import is_admin

    admin = await is_admin(session, user)
    return {
        "id": str(user.id),
        "telegram_id": user.telegram_id,
        "username": user.username,
        "first_name": user.first_name,
        "balance": str(user.balance),
        "currency": user.currency,
        "language_code": user.language_code,
        "referral_code": user.referral_code,
        "is_admin": admin,
    }


@v1.post("/me/language")
async def set_language(
    body: LanguageIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    user.language_code = body.language_code
    await session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- catalog

@v1.get("/catalog")
async def catalog(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from app.models import Country

    provider = get_provider()
    # Ленивая синхронизация каталога при первом обращении
    if (await session.scalar(select(Country).limit(1))) is None:
        await sync_catalog(session, configured_providers())
        await session.commit()
    data = await get_catalog(session, provider)
    return {
        "products": [
            {
                "id": p.product_id, "key": p.key, "name": p.name, "icon": p.icon,
                "proxy_type": p.proxy_type, "provider": p.provider,
                "countries": [
                    {
                        "id": c.country_id, "code": c.code, "name": c.name,
                        "iso2": c.iso2, "is_shared": c.is_shared,
                        "available": c.availability, "provider": c.provider,
                    }
                    for c in p.countries
                ],
            }
            for p in data
        ]
    }


# ---------------------------------------------------------------- pricing

@v1.post("/pricing/preview")
async def pricing_preview(
    body: OrderCreateIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    provider = get_provider()
    try:
        from app.services.checkout import resolve_items

        items = await resolve_items(session, provider, _to_cart_items(body.items))
        subtotal = round_money(sum(i.total_price for i in items))
        discount = "0"
        promo_ok = False
        if body.promo_code:
            try:
                from app.services.promo import validate_and_compute

                proxy_types = {i.product.proxy_type.value for i in items}
                promo, d = await validate_and_compute(
                    session, code=body.promo_code, user=user,
                    subtotal=subtotal, proxy_types=proxy_types,
                )
                discount = str(d)
                promo_ok = True
            except PromoError as exc:
                raise HTTPException(status_code=400, detail=exc.user_message)
        return {
            "items": [
                {
                    "product_key": i.product.provider_key,
                    "country_code": i.country.provider_code,
                    "count": i.count,
                    "period_days": i.period_days,
                    "protocol": i.protocol,
                    "unit_cost": str(i.unit_cost),
                    "unit_price": str(i.unit_price),
                    "total": str(i.total_price),
                }
                for i in items
            ],
            "subtotal": str(subtotal),
            "discount": discount,
            "total": str(round_money(Decimal(subtotal) - Decimal(discount))),
            "promo_ok": promo_ok,
        }
    except ServiceError as exc:
        raise HTTPException(status_code=400, detail=exc.user_message)


# ---------------------------------------------------------------- cart

@v1.get("/cart")
async def get_cart(user: User = Depends(current_user)) -> dict:
    from app.services.cart import get_cart_service

    items = await get_cart_service().list(str(user.id))
    return {"items": [i.__dict__ for i in items]}


@v1.post("/cart")
async def set_cart(body: CartSetIn, user: User = Depends(current_user)) -> dict:
    from app.services.cart import get_cart_service

    await get_cart_service().store.set(
        str(user.id), [i.model_dump() for i in body.items]
    )
    return {"ok": True}


# ---------------------------------------------------------------- orders

@v1.post("/orders")
async def create_order_endpoint(
    body: OrderCreateIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from app.models import Country

    provider = get_provider()
    # Ленивая синхронизация каталога (как и в GET /catalog)
    if (await session.scalar(select(Country).limit(1))) is None:
        await sync_catalog(session, configured_providers())
        await session.commit()
    cart_items = _to_cart_items(body.items)
    try:
        if body.method == "balance":
            order = await checkout_with_balance(
                session, provider, user=user, cart_items=cart_items, promo_code=body.promo_code
            )
            await session.commit()
            await dispatch_fulfillment(str(order.id))
            return {"order_id": str(order.id), "status": order.status.value, "payment": None}
        else:
            order = await checkout_from_cart(
                session, provider, user=user, cart_items=cart_items, promo_code=body.promo_code
            )
            payment_provider = get_payment_provider()
            payment, intent = await create_payment(
                session, user=user, order=order, provider=payment_provider
            )
            await session.commit()
            return {
                "order_id": str(order.id),
                "status": order.status.value,
                "payment": {"id": str(payment.id), "confirmation_url": intent.confirmation_url},
            }
    except (CartEmptyError, ItemUnavailableError, InsufficientBalanceError, PromoError) as exc:
        raise HTTPException(status_code=400, detail=exc.user_message)
    except ServiceError as exc:
        raise HTTPException(status_code=400, detail=exc.user_message)


@v1.get("/orders")
async def orders_list(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    orders = await list_user_orders(session, user.id)
    return {
        "orders": [
            {
                "id": str(o.id),
                "status": o.status.value,
                "total_amount": str(o.total_amount),
                "currency": o.currency,
                "created_at": o.created_at.isoformat() if o.created_at else None,
                "items_count": len(o.items),
            }
            for o in orders
        ]
    }


@v1.get("/orders/{order_id}")
async def order_detail(
    order_id: str,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from uuid import UUID

    order = await get_order(session, UUID(order_id))
    if order is None or order.user_id != user.id:
        raise HTTPException(status_code=404, detail="Not found")
    return {
        "id": str(order.id),
        "status": order.status.value,
        "total_amount": str(order.total_amount),
        "base_cost": str(order.base_cost),
        "discount_amount": str(order.discount_amount),
        "currency": order.currency,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "items": [
            {
                "product_key": None, "country_id": str(i.country_id),
                "count": i.count, "period_days": i.period_days, "protocol": i.protocol.value,
                "unit_price": str(i.unit_price), "total_price": str(i.total_price),
            }
            for i in order.items
        ],
    }


# ---------------------------------------------------------------- proxies

@v1.get("/proxies")
async def proxies_list(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    cipher = SecretCipher(get_settings().app_encryption_key)
    return {"proxies": await list_user_proxies(session, user.id, cipher)}


@v1.post("/proxies/{proxy_id}/renew")
async def proxy_renew(
    proxy_id: str,
    body: RenewIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from uuid import UUID

    provider = get_provider()
    account = await session.get(ProxyAccount, UUID(proxy_id))
    if account is None or account.user_id != user.id:
        raise HTTPException(status_code=404, detail="Not found")
    try:
        result = await renew_proxy(session, provider, user=user,
                                   proxy_account=account, period_days=body.period_days)
        await session.commit()
        return result
    except InsufficientBalanceError as exc:
        raise HTTPException(status_code=400, detail=exc.user_message)


# ---------------------------------------------------------------- balance

@v1.get("/balance/transactions")
async def balance_transactions(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from app.models import BalanceTransaction

    rows = (
        await session.scalars(
            select(BalanceTransaction)
            .where(BalanceTransaction.user_id == user.id)
            .order_by(BalanceTransaction.created_at.desc())
            .limit(100)
        )
    ).all()
    return {
        "transactions": [
            {
                "id": str(tx.id), "type": tx.type.value, "amount": str(tx.amount),
                "balance_after": str(tx.balance_after),
                "description": tx.description,
                "created_at": tx.created_at.isoformat() if tx.created_at else None,
            }
            for tx in rows
        ]
    }


@v1.post("/balance/topup")
async def balance_topup(
    body: TopupIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    provider = get_payment_provider()
    payment, intent = await create_topup_payment(
        session, user=user, amount=round_money(body.amount), provider=provider
    )
    await session.commit()
    return {"payment_id": str(payment.id), "confirmation_url": intent.confirmation_url}


# ---------------------------------------------------------------- referrals

@v1.get("/referrals")
async def referrals(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    stats = await referral_stats(session, user.id)
    return {
        "referral_link": f"https://t.me/{get_settings().bot_username}?start=ref_{user.referral_code}",
        "code": user.referral_code,
        "invited": stats["invited"],
        "earned": str(stats["earned"]),
    }


# ---------------------------------------------------------------- admin

@v1.get("/admin/stats")
async def admin_stats(
    user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from datetime import datetime, time, timedelta, timezone

    from sqlalchemy import func

    from app.models import User as UserModel

    today = datetime.now(timezone.utc).date()
    start = datetime.combine(today, time.min, tzinfo=timezone.utc)
    week_start = start - timedelta(days=6)

    revenue_today = await session.scalar(
        select(func.coalesce(func.sum(Order.total_amount), 0)).where(
            Order.status.in_(["paid", "processing", "purchasing", "completed"]),
            Order.created_at >= start,
        )
    )
    revenue_week = await session.scalar(
        select(func.coalesce(func.sum(Order.total_amount), 0)).where(
            Order.status.in_(["paid", "processing", "purchasing", "completed"]),
            Order.created_at >= week_start,
        )
    )
    orders_count = await session.scalar(select(func.count()).select_from(Order))
    users_count = await session.scalar(select(func.count()).select_from(UserModel))

    try:
        provider_balance = str(await get_provider().get_balance())
    except Exception:  # noqa: BLE001
        provider_balance = None

    return {
        "revenue_today": str(round_money(revenue_today or 0)),
        "revenue_week": str(round_money(revenue_week or 0)),
        "orders_count": int(orders_count or 0),
        "users_count": int(users_count or 0),
        "provider_balance": provider_balance,
    }


# ---------------------------------------------------------------- webhooks

@router.post("/payments/{provider_name}")
async def payment_webhook(provider_name: str, request: Request) -> dict:
    """Webhook оплаты: только серверное подтверждение через check_payment."""
    payload = await request.json()
    provider = get_payment_provider(provider_name)

    async with get_sessionmaker()() as session:
        webhook = await provider.parse_webhook(payload, dict(request.headers))
        if not webhook.provider_payment_id:
            return {"ok": True}
        try:
            payment, order, confirmed = await confirm_payment(
                session, provider=provider, provider_payment_id=webhook.provider_payment_id
            )
            await session.commit()
            if confirmed and order is not None:
                await dispatch_fulfillment(str(order.id))
            return {"ok": True}
        except Exception:  # noqa: BLE001
            await session.rollback()
            raise


# ---------------------------------------------------------------- telegram

router.include_router(v1)


@router.post("/telegram/webhook/{token}")
async def telegram_webhook(token: str, request: Request) -> dict:
    if token != get_settings().bot_token.split(":")[0]:
        raise HTTPException(status_code=403, detail="Invalid token")
    from aiogram.types import Update

    from app.bot import build_dispatcher

    dp = build_dispatcher()
    update = Update.model_validate(await request.json())
    await dp.feed_update(update)
    return {"ok": True}
