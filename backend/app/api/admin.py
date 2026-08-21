"""Админ-эндпоинты (RBAC: require_admin)."""
from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.database.session import get_session
from app.models import User
from app.services import admin as admin_service

router = APIRouter(prefix="/api/v1/admin", dependencies=[Depends(require_admin)])


# ---------------------------------------------------------------- schemas

class BanIn(BaseModel):
    banned: bool
    reason: str | None = None


class BalanceAdjustIn(BaseModel):
    amount: Decimal
    description: str | None = None


class GrantIn(BaseModel):
    role: str = Field(pattern="^(owner|admin|manager|support)$")


class RuleIn(BaseModel):
    scope: str = Field(pattern="^(global|product|country)$")
    rule_type: str = Field(pattern="^(percent_markup|fixed_markup)$")
    value: Decimal
    product_id: uuid.UUID | None = None
    country_id: uuid.UUID | None = None
    priority: int = 0


class OverrideIn(BaseModel):
    product_id: uuid.UUID | None = None
    country_id: uuid.UUID | None = None
    period_days: int | None = None
    customer_price: Decimal = Field(gt=0)


class PromoIn(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    discount_type: str = Field(pattern="^(percent|fixed)$")
    value: Decimal = Field(gt=0)
    max_uses: int | None = None
    min_order_amount: Decimal = Decimal("0")
    expires_at: str | None = None
    scope: dict | None = None


class ActiveIn(BaseModel):
    active: bool


class SettingIn(BaseModel):
    key: str
    value: dict


# ---------------------------------------------------------------- dashboard

@router.get("/dashboard")
async def dashboard(session: AsyncSession = Depends(get_session)) -> dict:
    return await admin_service.dashboard(session)


# ---------------------------------------------------------------- users

@router.get("/users")
async def users(
    limit: int = Query(50, le=500), offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await admin_service.list_users(session, limit, offset)


@router.post("/users/{user_id}/ban")
async def ban_user(user_id: uuid.UUID, body: BanIn,
                   session: AsyncSession = Depends(get_session)) -> dict:
    await admin_service.set_user_ban(session, user_id, body.banned, body.reason)
    await session.commit()
    return {"ok": True}


@router.post("/users/{user_id}/balance")
async def adjust_balance(user_id: uuid.UUID, body: BalanceAdjustIn,
                         admin: User = Depends(require_admin),
                         session: AsyncSession = Depends(get_session)) -> dict:
    tx = await admin_service.adjust_user_balance(
        session, user_id, body.amount, body.description or "", admin
    )
    await session.commit()
    return {"ok": True, "balance_after": str(tx.balance_after)}


@router.post("/users/{user_id}/grant")
async def grant(user_id: uuid.UUID, body: GrantIn,
                session: AsyncSession = Depends(get_session)) -> dict:
    await admin_service.grant_admin(session, user_id, body.role)
    await session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- orders

@router.get("/orders")
async def orders(
    limit: int = Query(50, le=500), offset: int = Query(0, ge=0),
    status: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await admin_service.list_orders(session, limit, offset, status)


@router.post("/orders/{order_id}/retry")
async def retry(order_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> dict:
    ok = await admin_service.retry_order(session, order_id)
    await session.commit()
    if ok:
        from app.services.dispatch import dispatch_fulfillment

        await dispatch_fulfillment(str(order_id))
        return {"ok": True}
    raise HTTPException(status_code=409, detail="Order not in retryable state")


@router.post("/orders/{order_id}/refund")
async def refund(order_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> dict:
    from app.payments.registry import get_payment_provider

    try:
        provider = get_payment_provider()
    except Exception:  # noqa: BLE001 — mock-провайдер доступен всегда
        provider = None
    ok = await admin_service.refund_order(session, order_id, provider)
    await session.commit()
    if ok:
        return {"ok": True}
    raise HTTPException(status_code=409, detail="Order already refunded/cancelled")


# ---------------------------------------------------------------- errors

@router.get("/errors")
async def errors(session: AsyncSession = Depends(get_session)) -> dict:
    return {
        "failed_orders": await admin_service.failed_orders(session),
        "stuck_provider_orders": await admin_service.stuck_provider_orders(session),
    }


# ---------------------------------------------------------------- pricing

@router.get("/pricing")
async def pricing(session: AsyncSession = Depends(get_session)) -> dict:
    return await admin_service.pricing_overview(session)


@router.put("/pricing/rule")
async def upsert_rule(body: RuleIn, session: AsyncSession = Depends(get_session)) -> dict:
    rule = await admin_service.upsert_rule(
        session, scope=body.scope, rule_type=body.rule_type, value=body.value,
        product_id=body.product_id, country_id=body.country_id, priority=body.priority,
    )
    await session.commit()
    return {"ok": True, "id": str(rule.id)}


@router.post("/pricing/rule/{rule_id}/active")
async def rule_active(rule_id: uuid.UUID, body: ActiveIn,
                      session: AsyncSession = Depends(get_session)) -> dict:
    await admin_service.set_rule_active(session, rule_id, body.active)
    await session.commit()
    return {"ok": True}


@router.delete("/pricing/rule/{rule_id}")
async def delete_rule(rule_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> dict:
    await admin_service.delete_rule(session, rule_id)
    await session.commit()
    return {"ok": True}


@router.put("/pricing/override")
async def upsert_override(body: OverrideIn, session: AsyncSession = Depends(get_session)) -> dict:
    override = await admin_service.upsert_override(
        session, product_id=body.product_id, country_id=body.country_id,
        period_days=body.period_days, customer_price=body.customer_price,
    )
    await session.commit()
    return {"ok": True, "id": str(override.id)}


@router.delete("/pricing/override/{override_id}")
async def delete_override(override_id: uuid.UUID,
                          session: AsyncSession = Depends(get_session)) -> dict:
    await admin_service.delete_override(session, override_id)
    await session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- promocodes

@router.get("/promocodes")
async def promocodes(session: AsyncSession = Depends(get_session)) -> dict:
    return {"promocodes": await admin_service.list_promocodes(session)}


@router.post("/promocodes")
async def create_promo(body: PromoIn, session: AsyncSession = Depends(get_session)) -> dict:
    from app.services.promo import create_promo_code

    expires_at = None
    if body.expires_at:
        from datetime import datetime

        expires_at = datetime.fromisoformat(body.expires_at.replace("Z", "+00:00"))
    promo = await create_promo_code(
        session, code=body.code, discount_type=body.discount_type, value=body.value,
        max_uses=body.max_uses, min_order_amount=body.min_order_amount,
        expires_at=expires_at, scope=body.scope,
    )
    await session.commit()
    return {"ok": True, "id": str(promo.id)}


@router.post("/promocodes/{promo_id}/active")
async def promo_active(promo_id: uuid.UUID, body: ActiveIn,
                       session: AsyncSession = Depends(get_session)) -> dict:
    await admin_service.set_promo_active(session, promo_id, body.active)
    await session.commit()
    return {"ok": True}


@router.delete("/promocodes/{promo_id}")
async def delete_promo(promo_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> dict:
    await admin_service.delete_promo(session, promo_id)
    await session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- settings

@router.get("/settings")
async def get_settings_list(session: AsyncSession = Depends(get_session)) -> dict:
    return {"settings": await admin_service.get_settings_dict(session)}


@router.put("/settings")
async def put_setting(body: SettingIn, session: AsyncSession = Depends(get_session)) -> dict:
    await admin_service.set_setting(session, body.key, body.value)
    await session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- provider

@router.get("/provider")
async def provider(session: AsyncSession = Depends(get_session)) -> dict:
    from app.integrations.providers.registry import configured_providers

    providers = []
    for p in configured_providers():
        entry = {"name": p.name, "balance": None}
        try:
            entry["balance"] = str(await p.get_balance())
        except Exception as exc:  # noqa: BLE001
            entry["error"] = str(exc)
        providers.append(entry)
    return {"providers": providers}
