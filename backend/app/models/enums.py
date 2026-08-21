"""Перечисления домена.

Хранятся в БД как VARCHAR (native_enum=False, без CHECK-констрейнта) — значение
в колонке равно `member.value`. Допустимые значения валидируются на уровне
приложения (Python enum). `nullable`/`default` задаются в mapped_column.
"""
from __future__ import annotations

import enum

from sqlalchemy import Enum


def _enum_type(enum_cls: type[enum.Enum], *, length: int) -> Enum:
    return Enum(
        enum_cls,
        values_callable=lambda e: [m.value for m in e],
        native_enum=False,
        create_constraint=False,
        length=length,
    )


class OrderStatus(str, enum.Enum):
    CREATED = "created"
    PENDING_PAYMENT = "pending_payment"
    PAID = "paid"
    PROCESSING = "processing"
    PURCHASING = "purchasing"
    COMPLETED = "completed"
    FAILED = "failed"
    REFUND_PENDING = "refund_pending"
    REFUNDED = "refunded"
    CANCELLED = "cancelled"


# Разрешённые переходы FSM заказа (single source of truth).
ORDER_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.CREATED: frozenset({OrderStatus.PENDING_PAYMENT, OrderStatus.CANCELLED}),
    OrderStatus.PENDING_PAYMENT: frozenset({
        OrderStatus.PAID, OrderStatus.CANCELLED, OrderStatus.REFUND_PENDING,
    }),
    OrderStatus.PAID: frozenset({OrderStatus.PROCESSING, OrderStatus.REFUND_PENDING}),
    OrderStatus.PROCESSING: frozenset({OrderStatus.PURCHASING, OrderStatus.FAILED}),
    OrderStatus.PURCHASING: frozenset({
        OrderStatus.PROCESSING, OrderStatus.COMPLETED, OrderStatus.FAILED,
    }),
    OrderStatus.FAILED: frozenset({OrderStatus.PROCESSING, OrderStatus.REFUND_PENDING}),
    OrderStatus.REFUND_PENDING: frozenset({OrderStatus.REFUNDED}),
    OrderStatus.COMPLETED: frozenset(),
    OrderStatus.REFUNDED: frozenset(),
    OrderStatus.CANCELLED: frozenset(),
}


def can_transition(current: OrderStatus, target: OrderStatus) -> bool:
    return target in ORDER_TRANSITIONS[current]


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"
    WAITING_FOR_CAPTURE = "waiting_for_capture"
    SUCCEEDED = "succeeded"
    CANCELED = "canceled"
    REFUNDED = "refunded"


class BalanceTxType(str, enum.Enum):
    DEPOSIT = "deposit"
    PURCHASE = "purchase"
    REFUND = "refund"
    REFERRAL_REWARD = "referral_reward"
    AUTO_RENEW = "auto_renew"
    ADMIN_ADJUSTMENT = "admin_adjustment"


class AdminRole(str, enum.Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MANAGER = "manager"
    SUPPORT = "support"


class DiscountType(str, enum.Enum):
    PERCENT = "percent"
    FIXED = "fixed"


class ProxyType(str, enum.Enum):
    IPV4 = "ipv4"
    IPV4_SHARED = "ipv4_shared"
    IPV6 = "ipv6"


class ProtocolType(str, enum.Enum):
    HTTPS = "https"
    SOCKS5 = "socks5"


class ProxyAccountStatus(str, enum.Enum):
    ACTIVE = "active"
    EXPIRED = "expired"
    REPLACED = "replaced"
    DELETED = "deleted"


# Колоночные типы перечислений (переиспользуются в моделях).
ORDER_STATUS = _enum_type(OrderStatus, length=20)
PAYMENT_STATUS = _enum_type(PaymentStatus, length=24)
BALANCE_TX_TYPE = _enum_type(BalanceTxType, length=24)
ADMIN_ROLE = _enum_type(AdminRole, length=16)
DISCOUNT_TYPE = _enum_type(DiscountType, length=8)
PROXY_TYPE = _enum_type(ProxyType, length=16)
PROTOCOL_TYPE = _enum_type(ProtocolType, length=8)
PROXY_ACCOUNT_STATUS = _enum_type(ProxyAccountStatus, length=16)
