"""MockPaymentProvider — для разработки и тестов."""
from __future__ import annotations

import uuid
from decimal import Decimal

from app.payments.base import PaymentIntent, PaymentProviderInterface, WebhookResult


class MockPaymentProvider(PaymentProviderInterface):
    name = "mock"

    def __init__(self, *, auto_succeed: bool = False):
        self.auto_succeed = auto_succeed
        self._status: dict[str, str] = {}  # provider_payment_id -> status
        self.refunds: list[str] = []

    async def create_payment(self, *, payment, order, user) -> PaymentIntent:
        pid = f"mock_{uuid.uuid4().hex[:12]}"
        self._status[pid] = "succeeded" if self.auto_succeed else "pending"
        return PaymentIntent(
            provider_payment_id=pid,
            confirmation_url=f"https://pay.mock/{pid}",
            extra={"order_id": str(order.id) if order else None},
        )

    async def check_payment(self, provider_payment_id: str) -> str:
        return self._status.get(provider_payment_id, "pending")

    async def parse_webhook(self, payload: dict, headers: dict | None = None) -> WebhookResult:
        return WebhookResult(
            provider_payment_id=payload.get("object", {}).get("id", payload.get("payment_id", "")),
            event=payload.get("event", "payment.succeeded"),
            raw=payload,
        )

    async def refund_payment(self, payment, amount: Decimal | None = None) -> bool:
        self.refunds.append(payment.provider_payment_id)
        return True

    def mark_succeeded(self, provider_payment_id: str) -> None:
        self._status[provider_payment_id] = "succeeded"
