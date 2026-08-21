"""Каталог, корзина, оформление заказа."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.bot.deps import cart_service, ensure_user, lang
from app.bot.keyboards import (
    checkout_menu,
    countries_menu,
    count_menu,
    item_preview_menu,
    main_menu,
    periods_menu,
    protocol_menu,
    types_menu,
)
from app.bot.states import CatalogStates, CheckoutStates
from app.bot.texts import t
from app.integrations.providers.registry import configured_providers
from app.models import Country, Product
from app.models.enums import ProxyType
from app.payments.registry import get_payment_provider
from app.services.analytics import record_event
from app.services.cart import CartItem
from app.services.catalog import sync_catalog
from app.services.checkout import checkout_from_cart, checkout_with_balance, preview_checkout
from app.services.dispatch import dispatch_fulfillment
from app.services.errors import (
    CartEmptyError,
    InsufficientBalanceError,
    PromoError,
    ServiceError,
)
from app.services.payments import create_payment

router = Router()

PERIODS_BY_TYPE = {
    "ipv4": [30, 60, 90, 180],
    "ipv4_shared": [30, 60, 90, 180],
    "ipv6": [3, 7, 14, 30, 60, 90, 180],
}


async def _ensure_catalog(session, provider=None) -> None:
    if (await session.scalar(select(Country).limit(1))) is None:
        await sync_catalog(session, configured_providers())
        await session.commit()


async def _country_name(session, item: CartItem) -> str:
    where = [Country.provider_code == item.country_code]
    if item.provider:
        where.append(Country.provider == item.provider)
    if item.type in ("ipv4", "ipv4_shared", "ipv6"):
        where.append(Country.proxy_type == ProxyType(item.type))
    country = await session.scalar(select(Country).where(*where))
    return country.name if country else item.country_code


# ---------------------------------------------------------------- buy flow

@router.callback_query(F.data == "buy")
async def cb_buy(callback: CallbackQuery, state: FSMContext, **data) -> None:
    await state.clear()
    user = await ensure_user(data)
    session, provider = data["session"], data["provider"]

    # Если каталог ещё не синхронизирован — показываем статус (первый запуск
    # может занять несколько секунд), чтобы кнопка не выглядела «мёртвой».
    if (await session.scalar(select(Country).limit(1))) is None:
        status_msg = await callback.message.answer(t(lang(user), "loading_catalog"))
        await _ensure_catalog(session, provider)
        await session.commit()
        try:
            await status_msg.delete()
        except Exception:  # noqa: BLE001
            pass
    else:
        await _ensure_catalog(session, provider)

    products = (
        await session.scalars(select(Product).where(Product.is_active).order_by(Product.sort_order))
    ).all()
    # Дедупликация типов по ключу (один тип = все провайдеры)
    deduped: list[Product] = []
    seen_keys: set[str] = set()
    for p in products:
        if p.provider_key not in seen_keys:
            seen_keys.add(p.provider_key)
            deduped.append(p)
    await record_event(session, event_name="catalog_opened", user_id=user.id)
    l = lang(user)
    # Баннер каталога + выбор типа
    from aiogram.types import FSInputFile

    from app.bot.assets import BANNERS

    try:
        await callback.message.answer_photo(
            FSInputFile(str(BANNERS["catalog"])), caption=t(l, "choose_type"),
            reply_markup=types_menu(l, deduped),
        )
    except Exception:  # noqa: BLE001
        await callback.message.answer(t(l, "choose_type"), reply_markup=types_menu(l, deduped))
    await callback.answer()


@router.callback_query(F.data.startswith("type:"))
async def cb_type(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    session = data["session"]
    type_key = callback.data.split(":", 1)[1]
    await state.update_data(type_key=type_key)
    await state.set_state(CatalogStates.choosing_country)

    # Страны ВСЕХ провайдеров по выбранному типу (мультипровайдер)
    countries = (
        await session.scalars(
            select(Country).where(
                Country.is_active, Country.proxy_type == ProxyType(type_key)
            ).order_by(Country.name)
        )
    ).all()
    l = lang(user)
    await callback.message.answer(t(l, "choose_country"), reply_markup=countries_menu(l, countries))
    await callback.answer()


# ВАЖНО: обработчики шагов выбора НЕ фильтруются по FSM-состоянию —
# кнопки «Назад» из следующих шагов (count/protocol) должны работать
# независимо от текущего состояния. Каждый обработчик сам выставляет состояние.

@router.callback_query(F.data.startswith("country:"))
async def cb_country(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    # Формат: country:{provider}:{code} (новый) или country:{code} (старый)
    parts = callback.data.split(":")
    if len(parts) >= 3:
        provider_name, country_code = parts[1], parts[2]
    else:
        provider_name, country_code = None, parts[1]
    data_fsm = await state.get_data()
    type_key = data_fsm.get("type_key")
    await state.update_data(country_code=country_code, provider=provider_name)
    await state.set_state(CatalogStates.choosing_period)

    l = lang(user)
    periods = PERIODS_BY_TYPE.get(type_key, [30])
    await callback.message.edit_text(
        t(l, "choose_period"),
        reply_markup=periods_menu(l, periods, back=f"type:{type_key}"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("period:"))
async def cb_period(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    period = int(callback.data.split(":", 1)[1])
    await state.update_data(period=period)
    await state.set_state(CatalogStates.choosing_count)
    data_fsm = await state.get_data()
    l = lang(user)
    await callback.message.edit_text(
        t(l, "choose_count"),
        reply_markup=count_menu(l, back=f"type:{data_fsm.get('type_key')}"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("count:"))
async def cb_count(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    count = int(callback.data.split(":", 1)[1])
    await state.update_data(count=count)
    await state.set_state(CatalogStates.choosing_protocol)
    data_fsm = await state.get_data()
    l = lang(user)
    await callback.message.edit_text(
        t(l, "choose_protocol"),
        reply_markup=protocol_menu(l, back=f"period:{data_fsm.get('period')}"),
    )
    await callback.answer()


@router.message(CatalogStates.choosing_count)
async def custom_count(message: Message, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    l = lang(user)
    try:
        count = int(message.text.strip())
        if not (1 <= count <= 10000):
            raise ValueError
    except ValueError:
        await message.answer(t(l, "choose_count"))
        return
    await state.update_data(count=count)
    await state.set_state(CatalogStates.choosing_protocol)
    data_fsm = await state.get_data()
    await message.answer(
        t(l, "choose_protocol"),
        reply_markup=protocol_menu(l, back=f"period:{data_fsm.get('period')}"),
    )


@router.callback_query(CatalogStates.choosing_protocol, F.data.startswith("proto:"))
async def cb_protocol(callback: CallbackQuery, state: FSMContext, **data) -> None:
    protocol = callback.data.split(":", 1)[1]
    await state.update_data(protocol=protocol)
    await state.set_state(None)  # выходим из FSM, данные сохраняем
    await _show_preview(callback, state, **data)


async def _show_preview(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    session = data["session"]
    d = await state.get_data()
    type_key = d.get("type_key")
    country_code = d.get("country_code")
    provider_name = d.get("provider")
    period = int(d.get("period", 30))
    count = int(d.get("count", 1))
    protocol = d.get("protocol", "https")

    country = await session.scalar(
        select(Country).where(
            Country.provider == provider_name, Country.provider_code == country_code
        )
    ) if provider_name else await session.scalar(
        select(Country).where(Country.provider_code == country_code)
    )
    l = lang(user)
    if country is None:
        await callback.message.edit_text(t(l, "error"), reply_markup=main_menu(l))
        return

    item = CartItem(
        product_key=type_key, country_code=country_code, type=country.proxy_type.value,
        period_days=period, count=count, protocol=protocol, provider=country.provider,
    )
    try:
        preview = await preview_checkout(session, None, user=user, cart_items=[item])
    except ServiceError as exc:
        await callback.message.edit_text(f"⚠️ {exc.user_message}", reply_markup=main_menu(l))
        return

    price = preview["items"][0].total_price
    await state.update_data(draft={
        "product_key": type_key, "country_code": country_code, "type": country.proxy_type.value,
        "period_days": period, "count": count, "protocol": protocol, "provider": country.provider,
    })
    await record_event(session, event_name="product_viewed", user_id=user.id,
                       properties={"country": country_code, "type": type_key})
    await callback.message.edit_text(
        t(l, "item_preview", name=country.name, country=country.name,
          period=t(l, "period_days", n=period), count=count,
          protocol=protocol.upper(), price=price),
        reply_markup=item_preview_menu(l, back="buy"),
    )
    await callback.answer()


# ---------------------------------------------------------------- cart

async def _cart_view(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    session, provider = data["session"], data["provider"]
    cart = cart_service(data)
    l = lang(user)
    items = await cart.list(str(user.id))
    if not items:
        await callback.message.edit_text(t(l, "cart_empty"), reply_markup=main_menu(l))
        await callback.answer()
        return

    try:
        preview = await preview_checkout(session, provider, user=user, cart_items=items)
    except ServiceError:
        preview = None

    lines = []
    for i, item in enumerate(items, 1):
        name = await _country_name(session, item)
        price = str(preview["items"][i - 1].total_price) if preview else "—"
        lines.append(t(l, "cart_line", i=i, name=name, country=item.country_code,
                       count=item.count, period=t(l, "period_days", n=item.period_days), price=price))

    total = preview["total"] if preview else "—"
    b = InlineKeyboardBuilder()
    for i in range(len(items)):
        b.button(text="➖", callback_data=f"cart:dec:{i}")
        b.button(text="➕", callback_data=f"cart:inc:{i}")
        b.button(text="🗑", callback_data=f"cart:rm:{i}")
    b.button(text="🗑 Очистить", callback_data="cart:clear")
    b.button(text=t(l, "pay_card"), callback_data="pay:card")
    b.button(text=t(l, "pay_balance"), callback_data="pay:balance")
    b.button(text=t(l, "promo"), callback_data="promo:enter")
    b.button(text=t(l, "back"), callback_data="buy")
    b.adjust(3, 2, 2, 1)

    await callback.message.edit_text(
        t(l, "cart", items="\n".join(lines), total=total), reply_markup=b.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data == "cart:view")
async def cb_cart_view(callback: CallbackQuery, **data) -> None:
    await _cart_view(callback, **data)


@router.callback_query(F.data.startswith("cart:inc:"))
async def cb_cart_inc(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    cart = cart_service(data)
    i = int(callback.data.rsplit(":", 1)[1])
    items = await cart.list(str(user.id))
    if 0 <= i < len(items):
        await cart.update_count(str(user.id), i, items[i].count + 1)
    await _cart_view(callback, **data)


@router.callback_query(F.data.startswith("cart:dec:"))
async def cb_cart_dec(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    cart = cart_service(data)
    i = int(callback.data.rsplit(":", 1)[1])
    items = await cart.list(str(user.id))
    if 0 <= i < len(items):
        await cart.update_count(str(user.id), i, items[i].count - 1)
    await _cart_view(callback, **data)


@router.callback_query(F.data.startswith("cart:rm:"))
async def cb_cart_rm(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    i = int(callback.data.rsplit(":", 1)[1])
    await cart_service(data).remove(str(user.id), i)
    await _cart_view(callback, **data)


@router.callback_query(F.data == "cart:clear")
async def cb_cart_clear(callback: CallbackQuery, **data) -> None:
    user = await ensure_user(data)
    await cart_service(data).clear(str(user.id))
    await _cart_view(callback, **data)


@router.callback_query(F.data == "cart:add")
async def cb_cart_add(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    d = await state.get_data()
    if "draft" in d:
        await cart_service(data).add(str(user.id), CartItem(**d["draft"]))
        await record_event(data["session"], event_name="added_to_cart", user_id=user.id)
    await state.clear()
    await _cart_view(callback, **data)


@router.callback_query(F.data == "cart:buynow")
async def cb_cart_buynow(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    d = await state.get_data()
    if "draft" in d:
        await cart_service(data).add(str(user.id), CartItem(**d["draft"]))
    await state.clear()
    await _checkout_view(callback, state, **data)


# ---------------------------------------------------------------- checkout

async def _checkout_view(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    session, provider = data["session"], data["provider"]
    cart = cart_service(data)
    l = lang(user)
    items = await cart.list(str(user.id))
    if not items:
        await callback.message.edit_text(t(l, "cart_empty"), reply_markup=main_menu(l))
        await callback.answer()
        return

    d = await state.get_data()
    promo_code = d.get("promo_code")
    try:
        preview = await preview_checkout(session, provider, user=user, cart_items=items, promo_code=promo_code)
    except PromoError as exc:
        await callback.message.edit_text(
            t(l, "promo_fail", msg=exc.user_message), reply_markup=checkout_menu(l)
        )
        await callback.answer()
        return
    except ServiceError as exc:
        await callback.message.edit_text(f"⚠️ {exc.user_message}", reply_markup=main_menu(l))
        await callback.answer()
        return

    summary_lines = []
    for i, item in enumerate(items, 1):
        name = await _country_name(session, item)
        summary_lines.append(
            t(l, "cart_line", i=i, name=name, country=item.country_code, count=item.count,
              period=t(l, "period_days", n=item.period_days), price=str(preview["items"][i - 1].total_price))
        )
    await record_event(session, event_name="checkout_started", user_id=user.id)
    await callback.message.edit_text(
        t(l, "checkout", summary="\n".join(summary_lines),
          discount=preview["discount"], total=preview["total"]),
        reply_markup=checkout_menu(l),
    )
    await callback.answer()


@router.callback_query(F.data == "cart:checkout")
async def cb_cart_checkout(callback: CallbackQuery, state: FSMContext, **data) -> None:
    await _checkout_view(callback, state, **data)


@router.callback_query(F.data == "promo:enter")
async def cb_promo_enter(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    await state.set_state(CheckoutStates.promo)
    await callback.message.edit_text(t(lang(user), "promo_prompt"))
    await callback.answer()


@router.message(CheckoutStates.promo)
async def promo_input(message: Message, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    session, provider = data["session"], data["provider"]
    cart = cart_service(data)
    l = lang(user)
    code = message.text.strip()
    items = await cart.list(str(user.id))
    try:
        await preview_checkout(session, provider, user=user, cart_items=items, promo_code=code)
    except PromoError as exc:
        await message.answer(t(l, "promo_fail", msg=exc.user_message))
        return  # остаёмся в состоянии promo — ждём корректный код

    await state.update_data(promo_code=code)
    await state.set_state(None)  # сохраняем данные, выходим из FSM
    await message.answer(t(l, "promo_ok", discount="—"))
    # Перерисовываем чекаут новым сообщением
    fake = type("FakeCb", (), {"message": message, "answer": lambda *a, **k: None})()
    await _checkout_view(fake, state, **data)


@router.callback_query(F.data == "pay:balance")
async def cb_pay_balance(callback: CallbackQuery, state: FSMContext, **data) -> None:
    user = await ensure_user(data)
    session, provider = data["session"], data["provider"]
    cart = cart_service(data)
    l = lang(user)
    items = await cart.list(str(user.id))
    d = await state.get_data()
    promo_code = d.get("promo_code")
    try:
        order = await checkout_with_balance(
            session, provider, user=user, cart_items=items, promo_code=promo_code
        )
    except (InsufficientBalanceError, CartEmptyError) as exc:
        await callback.message.edit_text(f"❌ {exc.user_message}", reply_markup=main_menu(l))
        await callback.answer()
        return
    except ServiceError as exc:
        await callback.message.edit_text(f"⚠️ {exc.user_message}", reply_markup=main_menu(l))
        await callback.answer()
        return

    await cart.clear(str(user.id))
    await state.clear()
    await session.commit()

    # Прогресс: ракета-стикер + одно редактируемое сообщение статуса
    try:
        from app.bot.assets import STICKERS

        await callback.message.answer_sticker(STICKERS["rocket"])
    except Exception:  # noqa: BLE001
        pass
    status_msg = await callback.message.answer("⏳ Проверяем наличие…")

    async def on_progress(text: str) -> None:
        try:
            await status_msg.edit_text(text)
        except Exception:  # noqa: BLE001
            pass

    from app.bot.deps import notifier as make_notifier

    await dispatch_fulfillment(str(order.id), notifier=make_notifier(data), on_progress=on_progress)
    await callback.answer()


async def _pay_via_provider(
    callback: CallbackQuery, state: FSMContext, provider_name: str, pay_label: str, **data
) -> None:
    """Общий флоу оплаты через внешний провайдер (ЮKassa / CryptoBot)."""
    user = await ensure_user(data)
    session, provider = data["session"], data["provider"]
    cart = cart_service(data)
    l = lang(user)
    items = await cart.list(str(user.id))
    d = await state.get_data()
    promo_code = d.get("promo_code")
    try:
        order = await checkout_from_cart(
            session, provider, user=user, cart_items=items, promo_code=promo_code
        )
        payment_provider = get_payment_provider(provider_name)
        payment, intent = await create_payment(
            session, user=user, order=order, provider=payment_provider
        )
    except ServiceError as exc:
        await callback.message.edit_text(f"⚠️ {exc.user_message}", reply_markup=main_menu(l))
        await callback.answer()
        return

    await cart.clear(str(user.id))
    await state.clear()
    await session.commit()

    b = InlineKeyboardBuilder()
    if intent.confirmation_url:
        b.button(text=pay_label, url=intent.confirmation_url)
    await callback.message.edit_text(t(l, "payment_link"), reply_markup=b.as_markup())
    await callback.answer()


@router.callback_query(F.data == "pay:card")
async def cb_pay_card(callback: CallbackQuery, state: FSMContext, **data) -> None:
    await _pay_via_provider(callback, state, "yookassa", "💳 Оплатить картой", **data)


@router.callback_query(F.data == "pay:crypto")
async def cb_pay_crypto(callback: CallbackQuery, state: FSMContext, **data) -> None:
    await _pay_via_provider(callback, state, "cryptobot", "🪙 Оплатить криптой", **data)
