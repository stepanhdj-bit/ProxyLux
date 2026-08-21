"""Telegram-бот (aiogram 3).

Полный бот: меню, каталог (FSM), корзина, оплата (баланс/карта),
«Мои прокси», баланс, история, рефералы, админ-статистика.
"""
from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher

from app.core.config import get_settings
from app.services.cart import CartService, MemoryCartStore, RedisCartStore

log = logging.getLogger("app.bot")


def create_bot() -> tuple:
    """Возвращает (Bot, Dispatcher) с зарегистрированными хендлерами."""
    from aiogram.client.default import DefaultBotProperties
    from aiogram.enums import ParseMode

    settings = get_settings()
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is not set")

    bot = Bot(token=settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = build_dispatcher()
    return bot, dp


def build_dispatcher():
    from app.bot.handlers import register_handlers
    from app.bot.middlewares import DBSessionMiddleware

    dp = Dispatcher()
    dp.message.middleware(DBSessionMiddleware())
    dp.callback_query.middleware(DBSessionMiddleware())

    register_handlers(dp)

    def cart_provider():
        if get_settings().app_env in ("development", "test"):
            return CartService(MemoryCartStore())
        return CartService(RedisCartStore())

    dp["cart"] = None  # заменяется в middleware ниже

    # Встраиваем cart-сервис в data на каждый апдейт
    from aiogram import BaseMiddleware

    class CartMiddleware(BaseMiddleware):
        async def __call__(self, handler, event, data):
            data["cart"] = cart_provider()
            return await handler(event, data)

    dp.message.middleware(CartMiddleware())
    dp.callback_query.middleware(CartMiddleware())
    return dp


async def run_polling() -> None:
    """Локальный запуск бота (long polling).

    timeout=20 — короткий long-poll: в средах, где idle-соединения рвутся
    прокси/файрволом, короткий таймаут заставляет getUpdates возвращаться
    каждые ~20 сек (пустым), а не обрываться с ошибкой таймаута.
    """
    from app.core.logging import setup_logging

    setup_logging()
    bot, dp = create_bot()
    await bot.delete_webhook(drop_pending_updates=True)
    log.info("bot polling started (timeout=20s)")
    await dp.start_polling(bot, timeout=20)


if __name__ == "__main__":
    import asyncio

    asyncio.run(run_polling())
