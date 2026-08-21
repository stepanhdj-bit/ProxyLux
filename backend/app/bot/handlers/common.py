"""Общие хендлеры: /start, меню, поддержка, настройки."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message
from sqlalchemy import func, select

from app.bot.assets import BANNERS, STICKERS
from app.bot.deps import edit_or_answer, ensure_user, lang
from app.bot.keyboards import main_menu
from app.bot.texts import t
from app.core.config import get_settings
from app.models import Referral, User as UserModel
from app.services.analytics import record_event
from app.services.users import get_or_create_user

router = Router()


async def _send_welcome(message: Message, user, **data) -> None:
    """Стикер → баннер с приветствием → меню (красивое оформление)."""
    l = lang(user)
    settings = get_settings()
    name = user.first_name or user.username or "друг"
    caption = t(l, "welcome", name=name, brand=settings.app_name,
                ref=str(settings.referral_reward_percent))

    # 1. Приветственный стикер (не критично, если не отправится)
    try:
        await message.answer_sticker(STICKERS["hello"])
    except Exception:  # noqa: BLE001
        pass

    # 2. Баннер с приветствием и меню
    try:
        await message.answer_photo(
            FSInputFile(str(BANNERS["welcome"])), caption=caption, reply_markup=main_menu(l)
        )
    except Exception:  # noqa: BLE001 — фолбэк на текст
        await message.answer(caption, reply_markup=main_menu(l))


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext, **data) -> None:
    await state.clear()
    session = data["session"]
    from_user = data["event_from_user"]
    user, created = await get_or_create_user(
        session,
        telegram_id=from_user.id,
        username=from_user.username,
        first_name=from_user.first_name,
        last_name=from_user.last_name,
        language_code=from_user.language_code,
    )

    # Реферальная ссылка: /start ref_XXXX
    if command.args and command.args.startswith("ref_"):
        referrer_code = command.args[4:]
        ref_user = await session.scalar(
            select(UserModel).where(UserModel.referral_code == referrer_code)
        )
        if ref_user is not None and ref_user.id != user.id and user.referrer_id is None:
            user.referrer_id = ref_user.id
            exists = await session.scalar(
                select(Referral).where(
                    Referral.referrer_id == ref_user.id, Referral.referred_id == user.id
                )
            )
            if exists is None:
                session.add(Referral(
                    referrer_id=ref_user.id, referred_id=user.id,
                    reward_percent=str(get_settings().referral_reward_percent),
                ))

    await record_event(session, event_name="user_started", user_id=user.id)

    # Оповещение админа о новом пользователе
    if created:
        from app.bot.deps import notifier as make_notifier

        await session.commit()
        total = await session.scalar(select(func.count()).select_from(UserModel))
        notifier = make_notifier(data)
        await notifier.notify_admins(
            t(lang(user), "new_user_admin",
              telegram_id=user.telegram_id,
              name=user.first_name or "—",
              username=user.username or "—",
              total=int(total or 0))
        )

    await _send_welcome(message, user, **data)


@router.message(Command("menu"))
async def cmd_menu(message: Message, **data) -> None:
    user = await ensure_user(data)
    await message.answer(t(lang(user), "menu"), reply_markup=main_menu(lang(user)))


@router.message(Command("help"))
async def cmd_help(message: Message, **data) -> None:
    user = await ensure_user(data)
    await message.answer(t(lang(user), "help"))


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    await state.clear()
    await message.answer(t(lang(user), "cancel"), reply_markup=main_menu(lang(user)))


@router.callback_query(F.data == "menu")
async def cb_menu(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    await edit_or_answer(callback, t(lang(user), "menu"), main_menu(lang(user)))
    await callback.answer()


@router.callback_query(F.data == "support")
async def cb_support(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    l = lang(user)
    await edit_or_answer(
        callback, t(l, "support_text", contact="@proxyshop_support"), main_menu(l)
    )
    await callback.answer()


@router.callback_query(F.data == "settings")
async def cb_settings(callback: CallbackQuery, **data) -> None:
    from aiogram.utils.keyboard import InlineKeyboardBuilder

    user = await ensure_user(data)
    l = lang(user)
    b = InlineKeyboardBuilder()
    b.button(text=t(l, "lang_ru"), callback_data="lang:ru")
    b.button(text=t(l, "lang_en"), callback_data="lang:en")
    b.button(text=t(l, "back"), callback_data="menu")
    b.adjust(2)
    current = "🇷🇺 Русский" if l == "ru" else "🇬🇧 English"
    await edit_or_answer(
        callback, t(l, "settings_title", language=current), b.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("lang:"))
async def cb_lang(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    new_lang = callback.data.split(":", 1)[1]
    user.language_code = new_lang
    data["session"].add(user)
    await callback.message.edit_text(t(new_lang, "settings_title", language=new_lang.upper()),
                                     reply_markup=main_menu(new_lang))
    await callback.answer()
