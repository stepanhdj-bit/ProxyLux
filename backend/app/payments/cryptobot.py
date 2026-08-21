"""CryptoBotProvider — оплата криптовалютой через CryptoBot (Crypto Pay API).

Официальная документация: https://help.crypt.bot/crypto-pay-api
- Base URL: https://pay.crypt.bot/api
- Auth: заголовок `Crypto-Pay-API-Token: <token>`
- Создание счёта: POST /createInvoice
- Проверка статуса: POST /getInvoices
- Webhook: POST на ваш URL, `{"update_type": "invoice_paid", "payload": {"invoice_id": ...}}`

Оплата подтверждается ТОЛЬКО серверно: webhook → check_payment (getInvoices по API).
"""
from __future__ import annotations

import logging
from decimal import Decimal

import httpx

from app.payments.base import PaymentIntent, PaymentProviderInterface, WebhookResult

log = logging.getLogger("app.payments.cryptobot")

BASE_URL = "https://pay.crypt.bot/api"

# Статусы Crypto Pay → наш статус
_STATUS_MAP = {
    "active": "pending",
    "paid": "succeeded",
    "expired": "canceled",
}


class CryptoBotProvider(PaymentProviderInterface):
    name = "cryptobot"

    def __init__(self, api_token: str, *, client: httpx.AsyncClient | None = None):
        if not api_token:
            raise ValueError("CRYPTOBOT_TOKEN is required for CryptoBotProvider")
        self._token = api_token
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(15.0))
        self._owns_client = client is None

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _headers(self) -> dict:
        return {"Crypto-Pay-API-Token": self._token, "Content-Type": "application/json"}

    async def _post(self, path: str, body: dict) -> dict:
        resp = await self._client.post(f"{BASE_URL}{path}", json=body, headers=self._headers())
        if resp.status_code >= 400:
            log.error("cryptobot error", extra={"status_code": resp.status_code})
            raise RuntimeError(f"cryptobot HTTP {resp.status_code}")
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"cryptobot API error: {data.get('error')}")
        return data.get("result") or {}

    async def create_payment(self, *, payment, order, user) -> PaymentIntent:
        body: dict = {
            "currency_type": "fiat",
            "fiat": payment.currency,            # RUB
            "amount": str(payment.amount),
            "description": (f"Заказ #{order.id.hex[:8]}" if order else "Пополнение баланса"),
            "allow_anonymous": False,
        }
        if order is not None:
            body["payload"] = str(order.id)
        result = await self._post("/createInvoice", body)
        return PaymentIntent(
            provider_payment_id=str(result.get("invoice_id")),
            confirmation_url=result.get("pay_url"),
            extra=result,
        )

    async def check_payment(self, provider_payment_id: str) -> str:
        result = await self._post("/getInvoices", {"invoice_ids": provider_payment_id})
        items = result.get("items") or []
        if not items:
            return "pending"
        status = items[0].get("status", "active")
        return _STATUS_MAP.get(status, "pending")

    async def parse_webhook(self, payload: dict, headers: dict | None = None) -> WebhookResult:
        update_type = payload.get("update_type", "")
        data = payload.get("payload") or {}
        event = "payment.succeeded" if update_type == "invoice_paid" else update_type
        return WebhookResult(
            provider_payment_id=str(data.get("invoice_id", "")),
            event=event,
            raw=payload,
        )

    async def refund_payment(self, payment, amount: Decimal | None = None) -> bool:
        # Crypto Pay не поддерживает программный возврат — только вручную через бота.
        return False
