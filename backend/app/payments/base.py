"""Интерфейс платёжного провайдера."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable


@dataclass
class PaymentIntent:
    provider_payment_id: str
    confirmation_url: str | None
    extra: dict | None = None


@dataclass
class WebhookResult:
    provider_payment_id: str
    event: str            # payment.succeeded | payment.canceled | ...
    raw: dict


@runtime_checkable
class PaymentProviderInterface(Protocol):
    name: str

    async def create_payment(self, *, payment: Any, order: Any | None, user: Any) -> PaymentIntent: ...

    async def check_payment(self, provider_payment_id: str) -> str: ...  # 'succeeded'|'pending'|'canceled'

    async def parse_webhook(self, payload: dict, headers: dict | None = None) -> WebhookResult: ...

    async def refund_payment(self, payment: Any, amount: Decimal | None = None) -> bool: ...
