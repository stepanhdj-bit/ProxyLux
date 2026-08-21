"""Пользователи, администраторы, ledger баланса."""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import TYPE_CHECKING

from app.database.base import Base, TimestampMixin, UUIDPkMixin
from app.models.enums import ADMIN_ROLE, BALANCE_TX_TYPE, AdminRole, BalanceTxType

if TYPE_CHECKING:
    from app.models.order import Order


class User(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "users"

    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    username: Mapped[str | None] = mapped_column(String(64))
    first_name: Mapped[str | None] = mapped_column(String(128))
    last_name: Mapped[str | None] = mapped_column(String(128))
    language_code: Mapped[str] = mapped_column(String(8), default="ru")
    balance: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="RUB", nullable=False)
    referral_code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    referrer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    banned_reason: Mapped[str | None] = mapped_column(String(255))

    orders: Mapped[list["Order"]] = relationship(back_populates="user")  # noqa: F821


class Admin(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "admins"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    role: Mapped[AdminRole] = mapped_column(ADMIN_ROLE, default=AdminRole.SUPPORT, nullable=False)


class BalanceTransaction(UUIDPkMixin, TimestampMixin, Base):
    """Ledger: append-only журнал финансовых операций.

    Баланс пользователя меняется ТОЛЬКО через записи здесь.
    `idempotency_key` уникален — защита от двойного зачисления/списания.
    """
    __tablename__ = "balance_transactions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[BalanceTxType] = mapped_column(BALANCE_TX_TYPE, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)  # + / -
    balance_after: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), index=True
    )
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("payments.id", ondelete="SET NULL")
    )
    referral_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("referral_transactions.id", ondelete="SET NULL")
    )
    description: Mapped[str | None] = mapped_column(String(255))
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
