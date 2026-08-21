"""Зависимости FastAPI: аутентификация initData, RBAC, rate limiting."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import validate_init_data
from app.database.session import get_session
from app.models import Admin, User
from app.services.users import get_or_create_user


def _extract_init_data(request: Request) -> str:
    header = request.headers.get("X-Init-Data") or ""
    if not header:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            header = auth[7:]
    return header


async def current_user(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> User:
    data = validate_init_data(_extract_init_data(request), get_settings().bot_token)
    if not data or not data.get("id"):
        raise HTTPException(status_code=401, detail="Invalid initData")
    user, _ = await get_or_create_user(
        session,
        telegram_id=int(data["id"]),
        username=data.get("username"),
        first_name=data.get("first_name"),
        last_name=data.get("last_name"),
        language_code=data.get("language_code"),
    )
    await session.commit()
    return user


async def require_admin(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> User:
    settings = get_settings()
    if user.telegram_id in settings.admin_ids:
        return user
    admin = await session.scalar(select(Admin).where(Admin.user_id == user.id))
    if admin is None:
        raise HTTPException(status_code=403, detail="Forbidden")
    return user


async def rate_limit(request: Request) -> None:
    """Простой limiter на Redis (fallback — пропуск)."""
    try:
        from app.database.redis import get_redis

        r = get_redis()
        key = f"rl:{request.client.host if request.client else 'unknown'}"
        n = await r.incr(key)
        if n == 1:
            await r.expire(key, 60)
        if n > 120:
            raise HTTPException(status_code=429, detail="Too many requests")
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 — Redis недоступен, не блокируем
        return
