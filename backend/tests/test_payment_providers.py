"""Платежи: фолбэк провайдеров и CryptoBot webhook."""
from app.payments.base import WebhookResult
from app.payments.cryptobot import CryptoBotProvider
from app.payments.mock import MockPaymentProvider
from app.payments.registry import get_payment_provider, reset_payment_provider


def test_yookassa_without_creds_falls_back_to_mock():
    from app.core.config import Settings

    settings = Settings(payment_provider="yookassa", yookassa_shop_id="",
                        yookassa_secret_key="")
    reset_payment_provider()
    provider = get_payment_provider("yookassa", settings)
    assert isinstance(provider, MockPaymentProvider)  # не падает, фолбэк
    reset_payment_provider()


def test_cryptobot_without_token_falls_back_to_mock():
    from app.core.config import Settings

    settings = Settings(payment_provider="cryptobot", cryptobot_token="")
    reset_payment_provider()
    provider = get_payment_provider("cryptobot", settings)
    assert isinstance(provider, MockPaymentProvider)
    reset_payment_provider()


async def test_cryptobot_webhook_parse():
    p = CryptoBotProvider("test-token")
    result = await p.parse_webhook({
        "update_type": "invoice_paid",
        "payload": {"invoice_id": 12345, "status": "paid"},
    })
    assert isinstance(result, WebhookResult)
    assert result.provider_payment_id == "12345"
    assert result.event == "payment.succeeded"
    await p.aclose()


def test_get_payment_provider_default_name():
    from app.core.config import Settings

    settings = Settings(payment_provider="mock")
    reset_payment_provider()
    assert isinstance(get_payment_provider(None, settings), MockPaymentProvider)
    reset_payment_provider()
