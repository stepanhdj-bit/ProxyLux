"""Диспетчеризация фоновых задач: arq при наличии Redis, иначе синхронно (dev)."""
from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable

from app.core.config import get_settings
from app.services.notifications import Notifier, build_notifier

log = logging.getLogger("app.dispatch")


async def dispatch_fulfillment(
    order_id: str,
    notifier: Notifier | None = None,
    on_progress: Callable[[str], Awaitable[None]] | None = None,
) -> None:
    """Ставит заказ на закупку. В dev/test (нет Redis) — выполняет синхронно.

    `notifier` передаётся из бота (Telegram-уведомления о завершении).
    `on_progress` — колбэк промежуточного прогресса (для анимации в чате).
    """
    settings = get_settings()
    try:
        from arq import create_pool
        from arq.connections import RedisSettings

        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        try:
            await pool.enqueue_job("fulfill_order", order_id)
        finally:
            await pool.aclose()
    except Exception as exc:  # noqa: BLE001 — Redis недоступен (dev) → синхронно
        log.warning("arq unavailable, fulfilling synchronously", extra={"error": str(exc)})
        await run_fulfillment_sync(order_id, notifier, on_progress)


async def run_fulfillment_sync(
    order_id: str,
    notifier: Notifier | None = None,
    on_progress: Callable[[str], Awaitable[None]] | None = None,
) -> None:
    """Синхронная закупка (dev/test): отдельная сессия, своя транзакция."""
    from app.database.session import get_sessionmaker
    from app.integrations.providers.registry import get_provider
    from app.services.fulfillment import fulfill_order

    provider = get_provider()
    notifier = notifier or build_notifier()
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        try:
            await fulfill_order(session, provider, uuid.UUID(order_id), notifier, on_progress)
            await session.commit()
        except Exception:
            await session.rollback()
            raise
