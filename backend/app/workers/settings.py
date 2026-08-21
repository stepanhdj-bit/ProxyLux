"""arq worker: фоновые задачи + cron."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from arq.connections import RedisSettings
from arq.cron import cron
from sqlalchemy import select

from app.core.config import get_settings
from app.database.session import get_sessionmaker

log = logging.getLogger("app.workers")


async def fulfill_order(ctx, order_id: str) -> None:
    """Закупка и выдача прокси. Временные ошибки → arq повторяет с backoff."""
    from app.integrations.providers.registry import get_provider
    from app.services.fulfillment import fulfill_order
    from app.services.notifications import build_notifier

    provider = get_provider()
    notifier = build_notifier()
    async with get_sessionmaker()() as session:
        try:
            await fulfill_order(session, provider, uuid.UUID(order_id), notifier)
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def sync_catalog(ctx) -> None:
    """Периодическая синхронизация каталога/цен из API всех поставщиков."""
    from app.integrations.providers.registry import configured_providers
    from app.services.catalog import sync_catalog as _sync

    async with get_sessionmaker()() as session:
        try:
            await _sync(session, configured_providers())
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def auto_renew(ctx) -> None:
    """Автопродление прокси с включённым флагом, чей срок истекает ≤ 3 дн.

    Использует сервис renew_proxy: единая логика ценообразования, ledger,
    идемпотентность и продление даты окончания.
    """
    from app.integrations.providers.registry import get_provider
    from app.models import ProxyAccount, User
    from app.services.notifications import build_notifier
    from app.services.proxies import renew_proxy

    provider = get_provider()
    notifier = build_notifier()
    threshold = datetime.now(timezone.utc) + timedelta(days=3)

    async with get_sessionmaker()() as session:
        accounts = (
            await session.scalars(
                select(ProxyAccount).where(
                    ProxyAccount.auto_renew.is_(True),
                    ProxyAccount.status == "active",
                    ProxyAccount.expire_at.is_not(None),
                    ProxyAccount.expire_at <= threshold,
                )
            )
        ).all()
        for account in accounts:
            user = await session.get(User, account.user_id)
            if user is None:
                continue
            try:
                period = account.auto_renew_period_days or 30
                result = await renew_proxy(session, provider, user=user,
                                           proxy_account=account, period_days=period)
                await session.commit()
                await notifier.send(
                    user.telegram_id,
                    f"🔄 Прокси #{account.provider_proxy_id} продлён на {period} дн. "
                    f"Стоимость: {result['charged']} ₽",
                )
            except Exception as exc:  # noqa: BLE001 — следующий цикл повторит
                await session.rollback()
                log.warning("auto_renew failed", extra={
                    "proxy_id": account.provider_proxy_id, "error": str(exc),
                })


async def expire_proxies(ctx) -> None:
    """Помечает прокси с истёкшим сроком как EXPIRED."""
    from app.services.proxies import mark_expired_proxies

    async with get_sessionmaker()() as session:
        count = await mark_expired_proxies(session)
        await session.commit()
        if count:
            log.info("expired proxies marked", extra={"count": count})


async def notify_expiring(ctx) -> None:
    """Предупреждает пользователей о прокси, истекающих ≤ 2 дн (один раз)."""
    from app.services.notifications import build_notifier
    from app.services.proxies import notify_expiring_proxies

    notifier = build_notifier()
    async with get_sessionmaker()() as session:
        await notify_expiring_proxies(session, notifier)
        await session.commit()


class WorkerSettings:
    functions = [fulfill_order, sync_catalog, auto_renew, expire_proxies, notify_expiring]
    cron_jobs = [
        # Каждые 10 минут — синхронизация каталога
        cron(sync_catalog, minute=set(range(0, 60, 10)), run_at_startup=True),
        # Ежечасно — автопродление
        cron(auto_renew, minute={0}),
        # Ежечасно — пометка истёкших
        cron(expire_proxies, minute={15}),
        # Ежедневно в 09:00 UTC — предупреждения об истечении
        cron(notify_expiring, hour={9}, minute={0}),
    ]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_tries = 7
    retry_jitter = 2.0
    job_timeout = 120
