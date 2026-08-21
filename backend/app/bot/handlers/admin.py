"""Админ-хендлеры."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message
from sqlalchemy import func, select

from app.bot.deps import ensure_user, lang
from app.bot.keyboards import main_menu
from app.bot.texts import t
from app.core.config import get_settings
from app.models import Order, User

router = Router()


async def _is_admin(user: User, session) -> bool:
    if user.telegram_id in get_settings().admin_ids:
        return True
    from app.models import Admin

    return await session.scalar(select(Admin).where(Admin.user_id == user.id)) is not None


async def _stats(session) -> dict:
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
    orders = await session.scalar(select(func.count()).select_from(Order))
    users = await session.scalar(select(func.count()).select_from(User))
    try:
        from app.integrations.providers.registry import configured_providers

        balances = []
        for p in configured_providers():
            balances.append(f"{p.name}: {await p.get_balance()} {p.currency}")
        provider_balance = " · ".join(balances)
    except Exception:  # noqa: BLE001
        provider_balance = "—"
    return {
        "revenue_today": revenue_today or 0, "revenue_week": revenue_week or 0,
        "orders": orders or 0, "users": users or 0, "provider_balance": provider_balance,
    }


@router.message(Command("admin"))
async def cmd_admin(message: Message, **data) -> None:
    user = await ensure_user(data)
    session = data["session"]
    if not await _is_admin(user, session):
        return
    stats = await _stats(session)
    l = lang(user)
    await message.answer(t(l, "admin_stats", **stats), reply_markup=main_menu(l))


@router.callback_query(F.data == "admin")
async def cb_admin(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    session = data["session"]
    if not await _is_admin(user, session):
        await callback.answer("⛔️")
        return
    stats = await _stats(session)
    l = lang(user)
    await callback.message.edit_text(t(l, "admin_stats", **stats), reply_markup=main_menu(l))
    await callback.answer()


@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message, command: CommandObject, **data) -> None:
    """Рассылка сообщения всем пользователям (админ): /broadcast текст."""
    user = await ensure_user(data)
    session = data["session"]
    if not await _is_admin(user, session):
        return
    text = (command.args or "").strip()
    if not text:
        await message.answer("Использование: /broadcast Текст сообщения")
        return

    from app.models import User as UserModel

    users = (await session.scalars(select(UserModel))).all()
    bot = data["bot"]
    sent = 0
    for u in users:
        try:
            await bot.send_message(u.telegram_id, text)
            sent += 1
        except Exception:  # noqa: BLE001 — пользователь мог заблокировать бота
            pass
        await asyncio.sleep(0.05)  # анти-flood
    await message.answer(f"✅ Рассылка выполнена: {sent}/{len(users)}")


@router.message(Command("promo"))
async def cmd_promo(message: Message, command: CommandObject, **data) -> None:
    """Создание промокода (админ): /promo CODE 20 [max_uses] → скидка %."""
    user = await ensure_user(data)
    session = data["session"]
    if not await _is_admin(user, session):
        return
    parts = (command.args or "").split()
    if len(parts) < 2:
        await message.answer("Использование: /promo КОД 20 [лимит]\n"
                             "Пример: /promo SALE20 20 100")
        return
    code, value = parts[0].upper(), Decimal(parts[1])
    max_uses = int(parts[2]) if len(parts) > 2 else None
    if value <= 0 or value > 100:
        await message.answer("Скидка должна быть 1–100%.")
        return

    from app.services.promo import create_promo_code

    promo = await create_promo_code(session, code=code, discount_type="percent",
                                    value=value, max_uses=max_uses)
    await session.commit()
    await message.answer(
        f"✅ Промокод <b>{promo.code}</b> создан: −{value}%"
        f"{' · лимит ' + str(max_uses) if max_uses else ''}"
    )


@router.message(Command("provider"))
async def cmd_provider(message: Message, command: CommandObject, **data) -> None:
    """Ресинк каталога из ВСЕХ сконфигурированных поставщиков (админ): /provider."""
    user = await ensure_user(data)
    session = data["session"]
    if not await _is_admin(user, session):
        return

    from app.integrations.providers.registry import configured_providers
    from app.services.catalog import sync_catalog

    providers = configured_providers()
    await sync_catalog(session, providers)
    await session.commit()
    names = ", ".join(p.name for p in providers)
    await message.answer(
        f"✅ Каталог синхронизирован из провайдеров: <b>{names}</b>\n"
        f"Настройка — в env <code>PROVIDERS</code> (мультипровайдер)."
    )


@router.message(Command("give"))
async def cmd_give(message: Message, command: CommandObject, **data) -> None:
    """Тестовое пополнение внутреннего баланса (только админ, ledger-запись)."""
    user = await ensure_user(data)
    session = data["session"]
    if not await _is_admin(user, session):
        return
    try:
        amount = Decimal((command.args or "").strip().replace(",", "."))
        if amount <= 0:
            raise ValueError
    except Exception:  # noqa: BLE001
        await message.answer("Использование: /give 100")
        return

    from app.models.enums import BalanceTxType
    from app.services.balance import change_balance

    await change_balance(
        session, user_id=user.id, amount=amount,
        tx_type=BalanceTxType.ADMIN_ADJUSTMENT,
        idempotency_key=f"give:{user.id}:{uuid.uuid4().hex[:12]}",
        description="Тестовое пополнение (/give)",
    )
    await session.commit()
    await message.answer(f"✅ Баланс пополнен на {amount} ₽. Текущий баланс: {user.balance} ₽")
