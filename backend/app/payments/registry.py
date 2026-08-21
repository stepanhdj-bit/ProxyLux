"""Фабрика платёжных провайдеров (мультипровайдер + фолбэк).

Поддерживаемые: yookassa (карты РФ), cryptobot (крипта), mock (тест/демо).
Если у выбранного провайдера не заданы ключи — фолбэк на mock с предупреждением
(магазин не падает, а в логе видно, что нужно настроить).
"""
from __future__ import annotations

import logging

from app.core.config import Settings, get_settings
from app.payments.base import PaymentProviderInterface
from app.payments.cryptobot import CryptoBotProvider
from app.payments.mock import MockPaymentProvider
from app.payments.yookassa import YooKassaProvider

log = logging.getLogger("app.payments.registry")

_providers: dict[str, PaymentProviderInterface] = {}


def get_payment_provider(
    name: str | None = None,
    settings: Settings | None = None,
) -> PaymentProviderInterface:
    settings = settings or get_settings()
    if name is None:
        name = settings.payment_provider
    name = name or "mock"

    if name in _providers:
        return _providers[name]

    if name == "yookassa":
        if settings.yookassa_shop_id and settings.yookassa_secret_key:
            provider: PaymentProviderInterface = YooKassaProvider(
                settings.yookassa_shop_id, settings.yookassa_secret_key
            )
        else:
            log.warning("YOOKASSA_SHOP_ID / YOOKASSA_SECRET_KEY missing → fallback to mock")
            provider = MockPaymentProvider()
    elif name == "cryptobot":
        if settings.cryptobot_token:
            provider = CryptoBotProvider(settings.cryptobot_token)
        else:
            log.warning("CRYPTOBOT_TOKEN missing → fallback to mock")
            provider = MockPaymentProvider()
    else:
        provider = MockPaymentProvider()

    _providers[name] = provider
    return provider


def set_payment_provider(provider: PaymentProviderInterface) -> None:
    _providers[provider.name] = provider


def reset_payment_provider() -> None:
    _providers.clear()
