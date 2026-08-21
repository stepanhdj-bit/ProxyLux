"""События аналитики (конверсионная воронка)."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AnalyticsEvent


async def record_event(
    session: AsyncSession,
    *,
    event_name: str,
    user_id: uuid.UUID | None = None,
    properties: dict | None = None,
) -> AnalyticsEvent:
    event = AnalyticsEvent(
        user_id=user_id,
        event_name=event_name,
        properties=properties or {},
    )
    session.add(event)
    await session.flush()
    return event


async def funnel_counts(session: AsyncSession) -> dict[str, int]:
    """Счётчики ключевых событий воронки."""
    from sqlalchemy import func

    rows = await session.execute(
        select(AnalyticsEvent.event_name, func.count()).group_by(AnalyticsEvent.event_name)
    )
    counts = {name: n for name, n in rows}
    return {
        "user_started": counts.get("user_started", 0),
        "catalog_opened": counts.get("catalog_opened", 0),
        "checkout_started": counts.get("checkout_started", 0),
        "payment_success": counts.get("payment_success", 0),
        "proxy_delivered": counts.get("proxy_delivered", 0),
        "order_failed": counts.get("order_failed", 0),
    }
