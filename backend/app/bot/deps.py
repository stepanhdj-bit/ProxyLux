"""Хелперы для хендлеров."""
from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest

from app.models import User
from app.services.cart import CartService
from app.services.users import get_or_create_user


async def ensure_user(data: dict) -> User:
    """Upsert пользователя из Telegram-объекта."""
    session = data["session"]
    from_user = data["event_from_user"]
    user, _ = await get_or_create_user(
        session,
        telegram_id=from_user.id,
        username=from_user.username,
        first_name=from_user.first_name,
        last_name=from_user.last_name,
        language_code=from_user.language_code,
    )
    return user


def lang(user: User) -> str:
    return user.language_code if user.language_code in ("ru", "en") else "ru"


def cart_service(data: dict) -> CartService:
    return data["cart"]


def notifier(data: dict):
    from app.services.notifications import TelegramNotifier

    return TelegramNotifier(data["bot"])


async def edit_or_answer(callback, text: str, reply_markup=None) -> None:
    """Редактирует текстовое сообщение; если это фото/нельзя — шлёт новое.

    Нужно, т.к. главное меню теперь прикреплено к фото-баннеру: у фото нет
    текста для edit_text, поэтому фолбэк на answer().
    """
    try:
        await callback.message.edit_text(text, reply_markup=reply_markup)
    except TelegramBadRequest:
        await callback.message.answer(text, reply_markup=reply_markup)
