"""ЮKassa — официальный платёжный провайдер.

Документация: https://yookassa.ru/developers
- Создание платежа: POST /v3/payments (Basic shopId:secretKey, Idempotence-Key)
- Проверка: GET /v3/payments/{id}
- Возврат: POST /v3/refunds
- Webhook: POST /payments/yookassa; достоверность подтверждается проверкой
  статуса платежа через API (check_payment), а не «на слово» из тела запроса.
"""
from __future__ import annotations

import logging
from decimal import Decimal

import httpx

from app.payments.base import PaymentIntent, PaymentProviderInterface, WebhookResult

log = logging.getLogger("app.payments.yookassa")

BASE_URL = "https://api.yookassa.ru/v3"


class YooKassaProvider(PaymentProviderInterface):
    name = "yookassa"

    def __init__(self, shop_id: str, secret_key: str, *, client: httpx.AsyncClient | None = None):
        if not shop_id or not secret_key:
            raise ValueError("YOOKASSA_SHOP_ID / YOOKASSA_SECRET_KEY required")
        self._auth = httpx.BasicAuth(shop_id, secret_key)
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(15.0))
        self._owns_client = client is None

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def create_payment(self, *, payment, order, user) -> PaymentIntent:
        metadata = {}
        if order is not None:
            metadata["order_id"] = str(order.id)
        payload = {
            "amount": {"value": str(payment.amount), "currency": payment.currency},
            "capture": True,
            "confirmation": {"type": "redirect", "return_url": _return_url()},
            "description": f"Order {str(order.id)[:8]}" if order else "Balance top-up",
            "metadata": metadata,
        }
        resp = await self._client.post(
            f"{BASE_URL}/payments",
            json=payload,
            auth=self._auth,
            headers={"Idempotence-Key": payment.idempotency_key},
        )
        data = _json_or_raise(resp)
        return PaymentIntent(
            provider_payment_id=data["id"],
            confirmation_url=data.get("confirmation", {}).get("confirmation_url"),
            extra=data,
        )

    async def check_payment(self, provider_payment_id: str) -> str:
        resp = await self._client.get(f"{BASE_URL}/payments/{provider_payment_id}", auth=self._auth)
        data = _json_or_raise(resp)
        return {"succeeded": "succeeded", "pending": "pending", "waiting_for_capture": "pending"}.get(
            data.get("status"), "canceled"
        )

    async def parse_webhook(self, payload: dict, headers: dict | None = None) -> WebhookResult:
        event = payload.get("event", "")
        obj = payload.get("object") or {}
        return WebhookResult(
            provider_payment_id=obj.get("id", ""),
            event=event,
            raw=payload,
        )

    async def refund_payment(self, payment, amount: Decimal | None = None) -> bool:
        body = {"payment_id": payment.provider_payment_id}
        if amount is not None:
            body["amount"] = {"value": str(amount), "currency": payment.currency}
        resp = await self._client.post(
            f"{BASE_URL}/refunds", json=body, auth=self._auth,
            headers={"Idempotence-Key": f"refund_{payment.id}"},
        )
        return resp.status_code < 300


def _json_or_raise(resp: httpx.Response) -> dict:
    if resp.status_code >= 400:
        log.error("yookassa error", extra={"status_code": resp.status_code})
        raise RuntimeError(f"yookassa HTTP {resp.status_code}")
    return resp.json()


def _return_url() -> str:
    from app.core.config import get_settings

    return f"{get_settings().webapp_url.rstrip('/')}/#/orders"
