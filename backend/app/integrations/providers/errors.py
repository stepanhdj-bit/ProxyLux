"""Иерархия ошибок поставщика.

Разделение на постоянные / временные ошибки управляет retry-политикой:
- постоянные (ключ, неверные параметры, «страна не найдена») — не повторяем;
- временные (429/5xx, сеть, «не хватает прокси», «нет прокси») — повторяем с backoff.
"""
from __future__ import annotations

from decimal import Decimal


class ProviderError(Exception):
    """Базовая ошибка поставщика."""

    def __init__(self, message: str, *, code: object | None = None, provider: str | None = None):
        self.code = code
        self.provider = provider
        super().__init__(message)


class ProviderAuthError(ProviderError):
    """Неверный API-ключ (code 1)."""


class ProviderPermanentError(ProviderError):
    """Ошибка, которую нельзя исправить повторным запросом."""


class ProviderTemporaryError(ProviderError):
    """Временная ошибка — можно повторять с backoff."""


class ProviderTransportError(ProviderTemporaryError):
    """Сетевые ошибки / таймауты / не-JSON ответ / 5xx."""


class ProviderInsufficientFunds(ProviderPermanentError):
    """Недостаточно средств на балансе поставщика."""

    def __init__(self, message: str, *, required: Decimal | None = None,
                 balance: Decimal | None = None, **kwargs):
        self.required = required
        self.balance = balance
        super().__init__(message, **kwargs)


class ProviderNotEnoughProxies(ProviderTemporaryError):
    """Недостаточно прокси в наличии (или нет вообще)."""

    def __init__(self, message: str, *, available: int | None = None,
                 requested: int | None = None, **kwargs):
        self.available = available
        self.requested = requested
        super().__init__(message, **kwargs)
