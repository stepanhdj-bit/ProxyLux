"""Автоматическая закупка и выдача прокси (идемпотентно).

Защита от двойной покупки (слои, от сильного к слабому):
1. CAS-переходы статуса заказа — только один worker проходит PAID→PROCESSING.
2. Строка provider_orders создаётся ДО вызова buy (unique order_item_id) —
   повторный вход не выполнит buy для той же позиции.
3. UNIQUE (provider, provider_order_id) — глобальный backstop в БД.
4. Проверка уже выданных proxy_accounts перед закупкой (retry-safe).

Retry-стратегия: временные ошибки пробрасываются как ProviderTemporaryError →
arq повторяет с exponential backoff; перманентные → заказ FAILED + уведомления.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.integrations.providers.base import store_type_to_provider_type
from app.integrations.providers.errors import (
    ProviderPermanentError,
    ProviderTemporaryError,
)
from app.models import Country, Order, OrderItem, ProviderOrder, ProxyAccount, User
from app.models.enums import OrderStatus
from app.services.analytics import record_event
from app.services.notifications import LogNotifier, Notifier
from app.services.orders import transition
from app.services.referrals import award_referral
from app.utils.crypto import SecretCipher
from app.utils.money import convert_to_base

log = logging.getLogger("app.fulfillment")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _provider_type(provider_name: str, country_proxy_type: str) -> str:
    return store_type_to_provider_type(provider_name, country_proxy_type)


def _cipher() -> SecretCipher:
    return SecretCipher(get_settings().app_encryption_key)


async def fulfill_order(
    session: AsyncSession,
    provider,
    order_id: uuid.UUID,
    notifier: Notifier | None = None,
    on_progress: Callable[[str], Awaitable[None]] | None = None,
) -> Order:
    notifier = notifier or LogNotifier()

    async def progress(text: str) -> None:
        if on_progress is not None:
            try:
                await on_progress(text)
            except Exception:  # noqa: BLE001 — прогресс не критичен
                pass

    order = await session.scalar(
        select(Order).options(selectinload(Order.items)).where(Order.id == order_id)
    )
    if order is None:
        raise ValueError(f"order {order_id} not found")

    if order.status in (OrderStatus.COMPLETED, OrderStatus.REFUNDED, OrderStatus.CANCELLED):
        return order

    user = await session.get(User, order.user_id)

    # --- 1. Вход: единственная точка захвата — CAS PAID → PROCESSING ---------
    # Повторный вход (после краша/retry) в состояниях PROCESSING/PURCHASING —
    # это resume; защиту от двойной закупки обеспечивает unique(order_item_id)
    # в provider_orders (placeholder создаётся ДО buy).
    if order.status == OrderStatus.PAID:
        if not await transition(session, order.id, from_statuses={OrderStatus.PAID},
                                to_status=OrderStatus.PROCESSING):
            refreshed = await session.get(Order, order.id)
            if refreshed and refreshed.status == OrderStatus.COMPLETED:
                return refreshed
            raise ProviderTemporaryError(
                f"order {order_id} busy ({refreshed.status if refreshed else '?'})"
            )
    elif order.status not in (OrderStatus.PROCESSING, OrderStatus.PURCHASING):
        raise ProviderPermanentError(
            f"order {order_id} in non-fulfillable state {order.status}"
        )

    # --- 2. Ревалидация цены и наличия (актуальные данные поставщика) -------
    settings = get_settings()
    tolerance = Decimal(str(settings.price_change_tolerance_percent))
    await progress("🔎 Проверяем цену и наличие…")

    from app.integrations.providers.registry import get_provider

    for item in order.items:
        country = await session.get(Country, item.country_id)
        item_provider = get_provider(item.provider or provider.name)
        provider_type = _provider_type(item_provider.name, country.proxy_type.value)

        est_total = await item_provider.estimate_price(
            country.provider_code, provider_type, item.count, item.period_days
        )
        # Конвертация валюты поставщика в базовую валюту магазина
        provider_currency = getattr(item_provider, "currency", None) or settings.default_currency
        est_total = convert_to_base(
            est_total, provider_currency, settings.default_currency, settings.provider_fx_rates
        )
        if item.total_cost > 0:
            diff_pct = abs(est_total - item.total_cost) / item.total_cost * Decimal("100")
            if diff_pct > tolerance:
                await _fail_order(session, notifier, order, user,
                                  f"Цена поставщика изменилась ({est_total} vs {item.total_cost})")
                return order

        # Наличие enforce'им только для IPv4/shared; IPv6 проверит buy.
        if provider_type in ("ipv4", "ipv4_shared"):
            available = await item_provider.get_availability(country.provider_code, provider_type)
            if available < item.count:
                await _fail_order(session, notifier, order, user,
                                  f"Недостаточно прокси: доступно {available}, нужно {item.count}")
                return order

    # --- 3. PROCESSING → PURCHASING (если ещё не) ---------------------------
    if order.status != OrderStatus.PURCHASING:
        await transition(session, order.id, from_statuses={OrderStatus.PROCESSING},
                         to_status=OrderStatus.PURCHASING)
        order.status = OrderStatus.PURCHASING

    # --- 4. Закупка и выдача по каждой позиции -----------------------------
    await progress("🛒 Оформляем заказ у поставщика…")
    try:
        for item in order.items:
            await _fulfill_item(session, provider, order, item, progress)
    except ProviderPermanentError as exc:
        await _fail_order(session, notifier, order, user, str(exc))
        return order

    await progress("✅ Готово!")

    # --- 5. PURCHASING → COMPLETED -----------------------------------------
    if not await transition(session, order.id, from_statuses={OrderStatus.PURCHASING},
                            to_status=OrderStatus.COMPLETED):
        raise ProviderTemporaryError(f"order {order_id} status changed during fulfillment")
    order.status = OrderStatus.COMPLETED
    order.completed_at = _utcnow()
    await session.flush()

    # --- 6. Реферальное вознаграждение -------------------------------------
    await award_referral(session, order)

    # --- 7. События и уведомления ------------------------------------------
    await record_event(session, event_name="proxy_delivered", user_id=order.user_id,
                       properties={"order_id": str(order.id)})
    if user is not None:
        try:
            from app.bot.assets import STICKERS

            await notifier.send_sticker(user.telegram_id, STICKERS["success"])
        except Exception:  # noqa: BLE001
            pass
        await notifier.send(
            user.telegram_id,
            f"🎉 <b>Заказ #{order.id.hex[:8]} выполнен!</b>\n"
            f"Прокси доступны в разделе «📦 Мои прокси».",
        )
    return order


async def _fulfill_item(
    session: AsyncSession, provider, order: Order, item: OrderItem,
    progress: Callable[[str], Awaitable[None]] | None = None,
) -> None:
    from app.integrations.providers.registry import get_provider

    # Позиция выполняется своим поставщиком (item.provider — снапшот из заказа)
    item_provider = get_provider(item.provider or provider.name)
    country = await session.get(Country, item.country_id)
    provider_type = _provider_type(item_provider.name, country.proxy_type.value)

    # Уже выдано? (retry-safe)
    existing_accounts = (
        await session.scalars(select(ProxyAccount).where(ProxyAccount.order_item_id == item.id))
    ).all()
    if len(existing_accounts) >= item.count:
        return

    # Buy or resume
    po = await session.scalar(
        select(ProviderOrder).where(ProviderOrder.order_item_id == item.id)
    )
    purchase_id: str | None = None
    if po is not None and po.status == "purchased" and po.provider_order_id:
        purchase_id = po.provider_order_id
    else:
        if po is None:
            po = ProviderOrder(
                order_id=order.id, order_item_id=item.id,
                provider=item_provider.name, status="buying",
            )
            session.add(po)
            try:
                await session.flush()
            except IntegrityError:
                # Другой worker уже закупает эту позицию — отступаем и повторяем позже
                raise ProviderTemporaryError(
                    f"order_item {item.id} is being purchased concurrently"
                ) from None
            # Outbox: фиксируем placeholder ДО вызова buy — после краша
            # повторный вход увидит 'buying' и не купит повторно без проверки.
            await session.commit()

        # Best-effort восстановление после краша между buy и сохранением
        if po.provider_order_id is None:
            recovered = await item_provider.list_proxies(filter=f"order:{order.id}")
            if recovered:
                po.provider_order_id = f"recovered:{len(recovered)}"
                po.status = "purchased"
                await session.flush()
                purchase_id = po.provider_order_id
                await _store_proxies(session, order, item, recovered, provider_type)
                await session.commit()
                return

        result = await item_provider.buy(
            country=country.provider_code,
            type=provider_type,
            count=item.count,
            period=item.period_days,
            protocol=item.protocol.value,
        )
        po.provider_order_id = result.purchase_id
        po.status = "purchased"
        po.sum = result.sum
        await session.flush()
        await session.commit()  # фиксируем purchase_id сразу после buy
        purchase_id = result.purchase_id

    # Получение прокси (IPv4 — сразу, IPv6 — polling)
    if progress is not None:
        await progress("⚡ Получаем прокси…")
    proxies = []
    for attempt in range(1, 8):
        proxies = await item_provider.list_proxies(filter=purchase_id, extended=True)
        if len(proxies) >= item.count:
            break
        await asyncio.sleep(min(2 ** attempt, 20))

    if len(proxies) < item.count:
        raise ProviderTemporaryError(
            f"proxies for purchase {purchase_id} not fully delivered ({len(proxies)}/{item.count})"
        )

    await _store_proxies(session, order, item, proxies, provider_type)
    await _tag_proxies(session, item_provider, proxies, provider_type, order.id)
    await session.commit()


async def _store_proxies(
    session: AsyncSession, order: Order, item: OrderItem, proxies, provider_type: str
) -> None:
    cipher = _cipher()
    for px in proxies:
        session.add(ProxyAccount(
            order_id=order.id,
            order_item_id=item.id,
            user_id=order.user_id,
            provider=item.provider or "proxymania",
            provider_proxy_id=px.id,
            ip=px.ip,
            port=_extract_port(px, item.protocol.value),
            username=px.username,
            password_enc=cipher.encrypt(px.password) if px.password else None,
            protocol=item.protocol.value,
            proxy_type=provider_type,
            country=px.country or "",
            comment=px.comment,
            expire_at=_parse_expire(px.expire),
        ))
    await session.flush()


async def _tag_proxies(session, provider, proxies, provider_type: str, order_id) -> None:
    """Метка «order:{id}» для восстановления после сбоев."""
    ids = [px.id for px in proxies]
    if not ids:
        return
    try:
        await provider.set_comment(ids, type=provider_type, comment=f"order:{order_id}")
    except Exception as exc:  # noqa: BLE001 — некритично, не ломаем выдачу
        log.warning("failed to tag proxies", extra={"error": str(exc), "order_id": str(order_id)})


def _extract_port(px, protocol: str) -> str | None:
    endpoint = px.socks if protocol == "socks5" else px.http
    if endpoint and ":" in endpoint:
        return endpoint.rsplit(":", 1)[1]
    return None


def _parse_expire(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace(" ", "T"))
    except ValueError:
        return None


async def _fail_order(session, notifier, order: Order, user, reason: str) -> None:
    await transition(session, order.id, from_statuses={OrderStatus.PROCESSING, OrderStatus.PURCHASING},
                     to_status=OrderStatus.FAILED)
    order.failure_reason = reason
    await session.flush()
    await record_event(session, event_name="order_failed", user_id=order.user_id,
                       properties={"order_id": str(order.id), "reason": reason})
    if user is not None:
        try:
            from app.bot.assets import STICKERS

            await notifier.send_sticker(user.telegram_id, STICKERS["error"])
        except Exception:  # noqa: BLE001
            pass
        await notifier.send(
            user.telegram_id,
            "⚠️ <b>Не удалось автоматически получить прокси.</b>\n"
            "Ваш платёж в безопасности — мы уже обрабатываем заказ.",
        )
    await notifier.notify_admins(f"🚨 Заказ #{order.id.hex[:8]} провален: {reason}")
