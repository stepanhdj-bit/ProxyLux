"""Купленные прокси и заказы поставщику."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPkMixin, json_type
from app.models.enums import (
    PROTOCOL_TYPE,
    PROXY_ACCOUNT_STATUS,
    PROXY_TYPE,
    ProtocolType,
    ProxyAccountStatus,
    ProxyType,
)


class ProxyAccount(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "proxy_accounts"

    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    order_item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("order_items.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # Поставщик, у которого куплен прокси (для корректного продления).
    provider: Mapped[str] = mapped_column(String(32), default="proxymania", nullable=False)
    provider_proxy_id: Mapped[str] = mapped_column(String(32), index=True)
    ip: Mapped[str | None] = mapped_column(String(64))
    port: Mapped[str | None] = mapped_column(String(8))
    username: Mapped[str | None] = mapped_column(String(64))
    # Пароль хранится зашифрованным (Fernet) — в логи не попадает.
    password_enc: Mapped[str | None] = mapped_column(String(512))
    protocol: Mapped[ProtocolType] = mapped_column(PROTOCOL_TYPE, default=ProtocolType.HTTPS, nullable=False)
    proxy_type: Mapped[ProxyType] = mapped_column(PROXY_TYPE, nullable=False)
    country: Mapped[str | None] = mapped_column(String(8))
    comment: Mapped[str | None] = mapped_column(String(128))
    expire_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[ProxyAccountStatus] = mapped_column(
        PROXY_ACCOUNT_STATUS, default=ProxyAccountStatus.ACTIVE, nullable=False, index=True
    )
    # Автопродление (на стороне нашего магазина, т.к. у API поставщика нет auto-prolong).
    auto_renew: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    auto_renew_period_days: Mapped[int | None] = mapped_column(Integer)
    # Когда было отправлено предупреждение об истечении (для «уведомить один раз»).
    expire_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProviderOrder(UUIDPkMixin, TimestampMixin, Base):
    """Заказ у поставщика: гарантия «1 позиция заказа = 1 покупка».

    Строка создаётся ДО вызова buy (status='buying') — это блокирует повторную
    закупку той же позиции даже при конкурентной обработке или краше после
    ответа поставщика. Уникальность (provider, provider_order_id) — глобальный
    backstop на случай гонок.
    """
    __tablename__ = "provider_orders"
    __table_args__ = (
        UniqueConstraint("provider", "provider_order_id", name="uq_provider_orders_provider_po_id"),
        UniqueConstraint("order_item_id", name="uq_provider_orders_order_item_id"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    order_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("order_items.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    # purchase_id поставщика; заполняется после ответа buy (NULL до этого).
    provider_order_id: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20), default="buying", nullable=False)
    sum: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    raw: Mapped[dict | None] = mapped_column(json_type())
