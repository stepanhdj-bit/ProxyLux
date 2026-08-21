"""Middleware: сессия БД и провайдер в data обработчика."""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.database.session import get_sessionmaker
from app.integrations.providers.registry import get_provider
from app.services.cart import CartService, MemoryCartStore, RedisCartStore


class DBSessionMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        sessionmaker = get_sessionmaker()
        async with sessionmaker() as session:
            data["session"] = session
            data["provider"] = get_provider()
            try:
                result = await handler(event, data)
                await session.commit()
                return result
            except Exception:
                await session.rollback()
                raise


def get_cart_service() -> CartService:
    from app.core.config import get_settings

    if get_settings().app_env in ("development", "test"):
        return CartService(MemoryCartStore())
    return CartService(RedisCartStore())
