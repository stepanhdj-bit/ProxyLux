"""Платежи (отдельно от логики магазина)."""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPkMixin, json_type
from app.models.enums import PAYMENT_STATUS, PaymentStatus


class Payment(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "payments"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # order_id может быть NULL — это пополнение баланса (top-up)
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)  # yookassa | mock
    provider_payment_id: Mapped[str | None] = mapped_column(String(64))
    # Ключ идемпотентности: повторный webhook с тем же ключом игнорируется.
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="RUB", nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        PAYMENT_STATUS, default=PaymentStatus.PENDING, nullable=False, index=True
    )
    payload: Mapped[dict | None] = mapped_column(json_type())
