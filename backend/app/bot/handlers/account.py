"""Мои прокси, баланс, история заказов, рефералы."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.bot.deps import edit_or_answer, ensure_user, lang
from app.bot.keyboards import main_menu
from app.bot.states import TopupStates
from app.bot.texts import t
from app.core.config import get_settings
from app.models import ProxyAccount
from app.payments.registry import get_payment_provider
from app.services.balance import list_transactions
from app.services.errors import InsufficientBalanceError
from app.services.orders import get_order, list_user_orders
from app.services.payments import create_topup_payment
from app.services.proxies import renew_all_proxies, renew_proxy
from app.services.referrals import referral_stats
from app.utils.crypto import SecretCipher
from app.utils.money import round_money

router = Router()

PAGE = 5


def _status_label(status: str, l: str) -> str:
    labels = {
        "ru": {"created": "создан", "pending_payment": "ждёт оплаты", "paid": "оплачен",
               "processing": "обрабатывается", "purchasing": "закупается", "completed": "выполнен",
               "failed": "ошибка", "refund_pending": "возврат", "refunded": "возвращён", "cancelled": "отменён"},
        "en": {"created": "created", "pending_payment": "pending", "paid": "paid",
               "processing": "processing", "purchasing": "purchasing", "completed": "completed",
               "failed": "failed", "refund_pending": "refund", "refunded": "refunded", "cancelled": "cancelled"},
    }
    return labels.get(l, labels["ru"]).get(status, status)


# ---------------------------------------------------------------- my proxies

async def _proxies_view(callback: CallbackQuery, offset: int = 0, **data) -> None:
    user = await ensure_user(data)
    session = data["session"]
    l = lang(user)
    cipher = SecretCipher(get_settings().app_encryption_key)
    accounts = (
        await session.scalars(
            select(ProxyAccount).where(ProxyAccount.user_id == user.id)
            .order_by(ProxyAccount.created_at.desc()).limit(PAGE + 1).offset(offset)
        )
    ).all()
    has_more = len(accounts) > PAGE
    accounts = accounts[:PAGE]

    if not accounts:
        await edit_or_answer(callback, t(l, "no_proxies"), main_menu(l))
        await callback.answer()
        return

    lines = []
    for account in accounts:
        password = None
        if account.password_enc:
            try:
                password = cipher.decrypt(account.password_enc)
            except ValueError:
                password = None
        conn = _conn(account, password) or account.ip or "—"
        expire = account.expire_at.strftime("%Y-%m-%d") if account.expire_at else "—"
        lines.append(t(l, "proxy_line", conn=conn, country=account.country or "—",
                       type=account.proxy_type, expire=expire))

    b = InlineKeyboardBuilder()
    for i, account in enumerate(accounts):
        b.button(text=f"ℹ️ #{i + 1}", callback_data=f"proxy:detail:{str(account.id)}")
    b.button(text=t(l, "renew_all"), callback_data="proxies:renew_all")
    b.button(text=t(l, "export"), callback_data="proxies:export")
    if has_more:
        b.button(text="➡️", callback_data=f"proxies:offset:{offset + PAGE}")
    b.button(text=t(l, "back"), callback_data="menu")
    b.adjust(5, 2, 2, 1)
    await edit_or_answer(
        callback,
        t(l, "my_proxies_title") + "\n\n" + "\n\n".join(lines),
        b.as_markup(),
    )
    await callback.answer()


def _conn(account: ProxyAccount, password: str | None) -> str | None:
    if not account.ip:
        return None
    scheme = "socks5" if account.protocol.value == "socks5" else "http"
    if account.username:
        return f"{scheme}://{account.username}:{password}@{account.ip}:{account.port}"
    return f"{account.ip}:{account.port}"


@router.callback_query(F.data == "my_proxies")
async def cb_my_proxies(callback: CallbackQuery, **data) -> None:
    await _proxies_view(callback, 0, **data)


@router.callback_query(F.data.startswith("proxies:offset:"))
async def cb_proxies_page(callback: CallbackQuery, **data) -> None:
    offset = int(callback.data.rsplit(":", 1)[1])
    await _proxies_view(callback, offset, **data)


@router.callback_query(F.data == "proxies:renew_all")
async def cb_proxies_renew_all(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    session, provider = data["session"], data["provider"]
    l = lang(user)
    try:
        result = await renew_all_proxies(session, provider, user=user, period_days=30)
    except InsufficientBalanceError as exc:
        await edit_or_answer(callback, f"❌ {exc.user_message}", main_menu(l))
        await callback.answer()
        return
    await session.commit()
    if result["renewed"] == 0:
        await edit_or_answer(callback, t(l, "renew_all_empty"), main_menu(l))
    else:
        await edit_or_answer(
            callback,
            t(l, "renew_all_done", count=result["renewed"], total=result["total_charged"]),
            main_menu(l),
        )
    await callback.answer()


@router.callback_query(F.data == "proxies:export")
async def cb_proxies_export(callback: CallbackQuery, **data) -> None:
    from aiogram.types import BufferedInputFile

    user = await ensure_user(data)
    session = data["session"]
    cipher = SecretCipher(get_settings().app_encryption_key)
    accounts = (
        await session.scalars(
            select(ProxyAccount).where(ProxyAccount.user_id == user.id)
            .order_by(ProxyAccount.created_at.desc())
        )
    ).all()
    if not accounts:
        await callback.answer("Нет прокси для экспорта")
        return

    lines = []
    for account in accounts:
        password = None
        if account.password_enc:
            try:
                password = cipher.decrypt(account.password_enc)
            except ValueError:
                password = None
        conn = _conn(account, password)
        if conn is None:
            conn = f"{account.username}:{password}" if account.username else (account.ip or "—")
        lines.append(f"{conn}  # {account.country} {account.proxy_type}")

    text = "\n".join(lines)
    await callback.message.answer_document(
        BufferedInputFile(text.encode("utf-8"), filename="proxies.txt"),
        caption=f"📄 {len(accounts)} прокси",
    )
    await callback.answer()


async def _proxy_detail_view(callback: CallbackQuery, account_id: str, **data) -> None:
    import uuid

    user = await ensure_user(data)
    session = data["session"]
    l = lang(user)
    account = await session.get(ProxyAccount, uuid.UUID(account_id))
    if account is None or account.user_id != user.id:
        await callback.answer("⚠️")
        return

    cipher = SecretCipher(get_settings().app_encryption_key)
    password = None
    if account.password_enc:
        try:
            password = cipher.decrypt(account.password_enc)
        except ValueError:
            password = None

    ar_label = t(l, "autorenew_on") if account.auto_renew else t(l, "autorenew_off")
    lines = [
        f"IP: <code>{account.ip}</code>",
        f"Port: <code>{account.port}</code>",
        f"Login: <code>{account.username}</code>",
        f"Password: <code>{password}</code>",
        f"Тип: {account.proxy_type} · Страна: {account.country}",
        f"Протокол: {account.protocol.value.upper()}",
        f"До: {account.expire_at.strftime('%Y-%m-%d') if account.expire_at else '—'}",
    ]
    b = InlineKeyboardBuilder()
    b.button(text="📋 Копировать", callback_data=f"proxy:copy:{str(account.id)}")
    b.button(text=ar_label, callback_data=f"proxy:autorenew:{str(account.id)}")
    for p in (30, 90, 180):
        b.button(text=t(l, "period_days", n=p), callback_data=f"proxy:renew:{str(account.id)}:{p}")
    b.button(text=t(l, "back"), callback_data="my_proxies")
    b.adjust(2, 3, 1)
    await edit_or_answer(callback, "\n".join(lines), b.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("proxy:detail:"))
async def cb_proxy_detail(callback: CallbackQuery, **data) -> None:
    account_id = callback.data.rsplit(":", 1)[1]
    await _proxy_detail_view(callback, account_id, **data)


@router.callback_query(F.data.startswith("proxy:autorenew:"))
async def cb_proxy_autorenew(callback: CallbackQuery, **data) -> None:
    import uuid

    user = await ensure_user(data)
    session = data["session"]
    account_id = callback.data.rsplit(":", 1)[1]
    account = await session.get(ProxyAccount, uuid.UUID(account_id))
    if account is None or account.user_id != user.id:
        await callback.answer("⚠️")
        return
    account.auto_renew = not account.auto_renew
    await session.commit()
    await _proxy_detail_view(callback, account_id, **data)


@router.callback_query(F.data.startswith("proxy:copy:"))
async def cb_proxy_copy(callback: CallbackQuery, **data) -> None:
    import uuid

    user = await ensure_user(data)
    session = data["session"]
    account = await session.get(ProxyAccount, uuid.UUID(callback.data.rsplit(":", 1)[1]))
    if account is None or account.user_id != user.id:
        await callback.answer("⚠️")
        return
    cipher = SecretCipher(get_settings().app_encryption_key)
    password = None
    if account.password_enc:
        try:
            password = cipher.decrypt(account.password_enc)
        except ValueError:
            password = None
    conn = _conn(account, password) or f"{account.username}:{password}"
    await callback.message.answer(f"<code>{conn}</code>")
    await callback.answer()


@router.callback_query(F.data.startswith("proxy:renew:"))
async def cb_proxy_renew(callback: CallbackQuery, **data) -> None:
    import uuid

    user = await ensure_user(data)
    session, provider = data["session"], data["provider"]
    l = lang(user)
    _, _, proxy_id, period = callback.data.rsplit(":", 3)
    account = await session.get(ProxyAccount, uuid.UUID(proxy_id))
    if account is None or account.user_id != user.id:
        await callback.answer("⚠️")
        return
    try:
        result = await renew_proxy(session, provider, user=user,
                                   proxy_account=account, period_days=int(period))
    except InsufficientBalanceError as exc:
        await callback.message.edit_text(f"❌ {exc.user_message}", reply_markup=main_menu(l))
        await callback.answer()
        return
    await session.commit()
    await callback.message.edit_text(
        f"🔄 Прокси продлён на {period} дн. Стоимость: {result['charged']} ₽",
        reply_markup=main_menu(l),
    )
    await callback.answer()


# ---------------------------------------------------------------- balance

@router.callback_query(F.data == "balance")
async def cb_balance(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    l = lang(user)
    b = InlineKeyboardBuilder()
    b.button(text="💳 " + t(l, "topup"), callback_data="topup:card")
    b.button(text="🪙 Крипта", callback_data="topup:crypto")
    b.button(text=t(l, "history"), callback_data="balance:history")
    b.button(text=t(l, "back"), callback_data="menu")
    b.adjust(2, 1, 1)
    await edit_or_answer(
        callback, t(l, "balance_title", balance=user.balance), b.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data == "balance:history")
async def cb_balance_history(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    session = data["session"]
    l = lang(user)
    txs = await list_transactions(session, user.id, limit=15)
    if not txs:
        await edit_or_answer(callback, t(l, "tx_empty"), main_menu(l))
        await callback.answer()
        return
    lines = [
        t(l, "tx_line", date=tx.created_at.strftime("%Y-%m-%d %H:%M") if tx.created_at else "—",
          type=_tx_label(tx.type.value, l), amount=tx.amount)
        for tx in txs
    ]
    b = InlineKeyboardBuilder()
    b.button(text=t(l, "back"), callback_data="balance")
    await edit_or_answer(callback, t(l, "tx_history") + "\n\n" + "\n".join(lines), b.as_markup())
    await callback.answer()


def _tx_label(tx_type: str, l: str) -> str:
    labels = {
        "ru": {"deposit": "Пополнение", "purchase": "Покупка", "refund": "Возврат",
               "referral_reward": "Реферал", "auto_renew": "Автопродление",
               "admin_adjustment": "Корректировка"},
        "en": {"deposit": "Top-up", "purchase": "Purchase", "refund": "Refund",
               "referral_reward": "Referral", "auto_renew": "Auto-renew",
               "admin_adjustment": "Adjustment"},
    }
    return labels.get(l, labels["ru"]).get(tx_type, tx_type)


@router.callback_query(F.data == "topup:card")
async def cb_topup_card(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    await state.update_data(topup_method="yookassa")
    await state.set_state(TopupStates.amount)
    await callback.message.edit_text(t(lang(user), "topup_prompt"))
    await callback.answer()


@router.callback_query(F.data == "topup:crypto")
async def cb_topup_crypto(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    await state.update_data(topup_method="cryptobot")
    await state.set_state(TopupStates.amount)
    await callback.message.edit_text(t(lang(user), "topup_prompt"))
    await callback.answer()


@router.callback_query(F.data == "topup:enter")  # совместимость со старыми кнопками
async def cb_topup(callback: CallbackQuery, state: FSMContext, **data) -> None:
    await cb_topup_card(callback, state, **data)


@router.message(TopupStates.amount)
async def topup_amount(message: Message, state: FSMContext, **data) -> None:
    from decimal import Decimal

    user = await ensure_user(data)
    session = data["session"]
    l = lang(user)
    try:
        amount = Decimal(message.text.strip().replace(",", "."))
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer(t(l, "topup_prompt"))
        return
    method = (await state.get_data()).get("topup_method", "yookassa")
    await state.clear()

    provider = get_payment_provider(method)
    payment, intent = await create_topup_payment(
        session, user=user, amount=round_money(amount), provider=provider
    )
    await session.commit()

    label = "🪙 Оплатить криптой" if method == "cryptobot" else "💳 Оплатить картой"
    b = InlineKeyboardBuilder()
    if intent.confirmation_url:
        b.button(text=label, url=intent.confirmation_url)
    await message.answer(t(l, "topup_created"), reply_markup=b.as_markup())


# ---------------------------------------------------------------- orders

@router.callback_query(F.data == "orders")
async def cb_orders(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    session = data["session"]
    l = lang(user)
    orders = await list_user_orders(session, user.id, limit=10)
    if not orders:
        await edit_or_answer(callback, t(l, "no_orders"), main_menu(l))
        await callback.answer()
        return
    lines = [
        t(l, "order_line", oid=o.id.hex[:8], status=_status_label(o.status.value, l),
          total=o.total_amount, date=o.created_at.strftime("%Y-%m-%d") if o.created_at else "—")
        for o in orders
    ]
    b = InlineKeyboardBuilder()
    for o in orders:
        b.button(text=f"#{o.id.hex[:8]} · {o.total_amount} ₽", callback_data=f"order:detail:{str(o.id)}")
    b.button(text=t(l, "back"), callback_data="menu")
    b.adjust(1)
    await edit_or_answer(
        callback, t(l, "orders_title") + "\n\n" + "\n".join(lines), b.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("order:detail:"))
async def cb_order_detail(callback: CallbackQuery, **data) -> None:
    import uuid

    user = await ensure_user(data)
    session = data["session"]
    l = lang(user)
    order = await get_order(session, uuid.UUID(callback.data.rsplit(":", 1)[1]))
    if order is None or order.user_id != user.id:
        await callback.answer("⚠️")
        return

    items_text = ""
    if order.items:
        item_lines = [
            t(l, "order_item_line", count=i.count, period=i.period_days,
              protocol=i.protocol.value.upper(), price=i.total_price)
            for i in order.items
        ]
        items_text = t(l, "order_items_title") + "\n".join(item_lines)

    reason_text = t(l, "order_reason", reason=order.failure_reason) if order.failure_reason else ""

    b = InlineKeyboardBuilder()
    b.button(text=t(l, "back"), callback_data="orders")
    await edit_or_answer(
        callback,
        t(l, "order_detail", oid=order.id.hex[:8],
          status=_status_label(order.status.value, l),
          total=order.total_amount, discount=order.discount_amount,
          date=order.created_at.strftime("%Y-%m-%d %H:%M") if order.created_at else "—",
          items=items_text, reason=reason_text),
        b.as_markup(),
    )
    await callback.answer()


# ---------------------------------------------------------------- referrals

@router.callback_query(F.data == "referrals")
async def cb_referrals(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    session = data["session"]
    l = lang(user)
    stats = await referral_stats(session, user.id)
    link = f"https://t.me/{get_settings().bot_username}?start=ref_{user.referral_code}"
    await edit_or_answer(
        callback,
        t(l, "referrals_title", link=link, invited=stats["invited"], earned=stats["earned"]),
        main_menu(l),
    )
    await callback.answer()
