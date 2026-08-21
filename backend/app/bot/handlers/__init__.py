"""Сборка роутера бота."""
from aiogram import Router

from app.bot.handlers.account import router as account_router
from app.bot.handlers.admin import router as admin_router
from app.bot.handlers.catalog import router as catalog_router
from app.bot.handlers.common import router as common_router


def register_handlers(router: Router) -> None:
    router.include_router(common_router)
    router.include_router(catalog_router)
    router.include_router(account_router)
    router.include_router(admin_router)
