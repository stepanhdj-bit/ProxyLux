"""Checkout: общая логика оформления заказа (бот + Mini App)."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Country, Order, Product, User
from app.models.enums import BalanceTxType, OrderStatus
from app.services.analytics import record_event
from app.services.balance import change_balance
from app.services.cart import CartItem
from app.services.errors import CartEmptyError, InsufficientBalanceError, ItemUnavailableError
from app.services.orders import ResolvedItem, create_order, mark_paid, transition
from app.services.pricing import resolve_customer_price
from app.services.promo import register_usage, validate_and_compute
from app.utils.money import convert_to_base, round_money


async def resolve_items(
    session: AsyncSession,
    provider=None,
    cart_items: list[CartItem] | None = None,
) -> list[ResolvedItem]:
    if not cart_items:
        raise CartEmptyError()

    from app.integrations.providers.registry import get_provider
    from app.models.enums import ProxyType

    settings = get_settings()
    resolved: list[ResolvedItem] = []
    for item in cart_items:
        country_type = ProxyType(item.type) if item.type in ("ipv4", "ipv4_shared", "ipv6") else None
        # Разрешаем поставщика позиции: явный (item.provider) или автоматически.
        if item.provider:
            product = await session.scalar(
                select(Product).where(
                    Product.provider == item.provider,
                    Product.provider_key == item.product_key,
                    Product.is_active,
                )
            )
            country_query = select(Country).where(
                Country.provider == item.provider,
                Country.provider_code == item.country_code,
                Country.is_active,
            )
            if country_type is not None:
                country_query = country_query.where(Country.proxy_type == country_type)
            country = await session.scalar(country_query)
            provider_name = item.provider
        else:
            products = (await session.scalars(
                select(Product).where(Product.provider_key == item.product_key, Product.is_active)
            )).all()
            countries_query = select(Country).where(
                Country.provider_code == item.country_code, Country.is_active
            )
            if country_type is not None:
                countries_query = countries_query.where(Country.proxy_type == country_type)
            countries = (await session.scalars(countries_query)).all()
            matching = [
                (p, c) for p in products for c in countries
                if p.provider == c.provider and p.provider_key == item.product_key
            ]
            if len(matching) != 1:
                raise ItemUnavailableError()
            product, country = matching[0]
            provider_name = product.provider

        if product is None or country is None:
            raise ItemUnavailableError()
        item_provider = get_provider(provider_name)

        from app.integrations.providers.base import store_type_to_provider_type

        provider_type = store_type_to_provider_type(provider_name, country.proxy_type.value)

        # Наличие enforce'им только для IPv4/shared; IPv6 проверит buy.
        if country.proxy_type.value in ("ipv4", "ipv4_shared"):
            available = await item_provider.get_availability(country.provider_code, provider_type)
            if available < item.count:
                raise ItemUnavailableError()

        # Себестоимость — ЖИВАЯ цена партии от поставщика (учитывает объёмные
        # скидки), а не тир из БД (тир хранит цену «от»). Это гарантирует, что
        # снапшот себестоимости совпадает с реальной закупкой и ре-валидация
        # цены в fulfillment не даёт ложных срабатываний.
        est_total = await item_provider.estimate_price(
            country.provider_code, provider_type, item.count, item.period_days
        )
        # Конвертация валюты поставщика (например USD) в базовую (RUB)
        provider_currency = getattr(item_provider, "currency", None) or settings.default_currency
        est_total = convert_to_base(
            est_total, provider_currency, settings.default_currency, settings.provider_fx_rates
        )
        unit_cost = round_money(est_total / item.count, places=4)
        unit_price = await resolve_customer_price(
            session, product=product, country=country,
            period_days=item.period_days, unit_cost=unit_cost,
        )
        resolved.append(ResolvedItem(
            product=product, country=country,
            period_days=item.period_days, count=item.count,
            protocol=item.protocol, unit_cost=unit_cost, unit_price=unit_price,
            provider=item_provider.name,
        ))
    return resolved


async def preview_checkout(
    session: AsyncSession,
    provider,
    *,
    user: User,
    cart_items: list[CartItem],
    promo_code: str | None = None,
) -> dict:
    """Предварительный расчёт корзины без создания заказа."""
    items = await resolve_items(session, provider, cart_items)
    subtotal = round_money(sum(i.total_price for i in items))
    discount = Decimal("0")
    promo_ok = False
    if promo_code:
        proxy_types = {i.product.proxy_type.value for i in items}
        _, discount = await validate_and_compute(
            session, code=promo_code, user=user, subtotal=subtotal, proxy_types=proxy_types
        )
        promo_ok = True
    return {
        "items": items,
        "subtotal": subtotal,
        "discount": discount,
        "total": round_money(subtotal - discount),
        "promo_ok": promo_ok,
    }


async def checkout_from_cart(
    session: AsyncSession,
    provider,
    *,
    user: User,
    cart_items: list[CartItem],
    promo_code: str | None = None,
) -> Order:
    items = await resolve_items(session, provider, cart_items)
    subtotal = round_money(sum(i.total_price for i in items))

    promo = None
    discount = Decimal("0")
    if promo_code:
        proxy_types = {i.product.proxy_type.value for i in items}
        promo, discount = await validate_and_compute(
            session, code=promo_code, user=user, subtotal=subtotal, proxy_types=proxy_types
        )

    order = await create_order(
        session, user=user, items=items,
        promo_code_id=promo.id if promo else None,
        discount_amount=discount,
    )
    if promo is not None:
        await register_usage(
            session, promo=promo, user_id=user.id,
            order_id=order.id, discount_amount=discount,
        )
    await record_event(session, event_name="order_created", user_id=user.id,
                       properties={"order_id": str(order.id)})
    await transition(session, order.id, from_statuses={OrderStatus.CREATED},
                     to_status=OrderStatus.PENDING_PAYMENT)
    order.status = OrderStatus.PENDING_PAYMENT
    await session.flush()
    return order


async def checkout_with_balance(
    session: AsyncSession,
    provider,
    *,
    user: User,
    cart_items: list[CartItem],
    promo_code: str | None = None,
) -> Order:
    """Оплата с внутреннего баланса: списание + сразу PAID (закупка по dispatch)."""
    order = await checkout_from_cart(session, provider, user=user,
                                     cart_items=cart_items, promo_code=promo_code)
    if order.total_amount > user.balance:
        raise InsufficientBalanceError()

    await change_balance(
        session,
        user_id=user.id,
        amount=-order.total_amount,
        tx_type=BalanceTxType.PURCHASE,
        idempotency_key=f"purchase:{order.id}",
        description=f"Оплата заказа #{order.id.hex[:8]}",
        order_id=order.id,
    )
    await mark_paid(session, order.id)
    order.status = OrderStatus.PAID
    await record_event(session, event_name="checkout_started", user_id=user.id,
                       properties={"order_id": str(order.id), "method": "balance"})
    await session.flush()
    return order
