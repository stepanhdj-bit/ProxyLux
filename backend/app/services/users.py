"""Пользователи и реферальные связи."""
from __future__ import annotations

import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Referral, User


def generate_referral_code() -> str:
    return secrets.token_hex(4)  # 8 символов


async def get_or_create_user(
    session: AsyncSession,
    *,
    telegram_id: int,
    username: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    language_code: str | None = None,
    referrer_code: str | None = None,
) -> tuple[User, bool]:
    """Возвращает (user, created). Привязка реферала — только при создании."""
    user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
    if user is not None:
        # Актуализируем профиль
        if username is not None:
            user.username = username
        if first_name is not None:
            user.first_name = first_name
        if last_name is not None:
            user.last_name = last_name
        if language_code:
            user.language_code = language_code
        return user, False

    user = User(
        telegram_id=telegram_id,
        username=username,
        first_name=first_name,
        last_name=last_name,
        language_code=language_code or "ru",
        referral_code=generate_referral_code(),
    )
    session.add(user)
    await session.flush()  # получаем user.id

    if referrer_code:
        referrer = await session.scalar(
            select(User).where(User.referral_code == referrer_code, User.id != user.id)
        )
        if referrer is not None:
            user.referrer_id = referrer.id
            session.add(Referral(
                referrer_id=referrer.id,
                referred_id=user.id,
                reward_percent=str(get_settings().referral_reward_percent),
            ))
    await session.flush()
    return user, True
