"""Доменные ошибки сервисов (с user-friendly сообщениями)."""
from __future__ import annotations


class ServiceError(Exception):
    """Базовая ошибка с безопасным для показа сообщением."""

    user_message = "Произошла ошибка. Попробуйте ещё раз."

    def __init__(self, message: str | None = None):
        super().__init__(message or self.user_message)


class InsufficientBalanceError(ServiceError):
    user_message = "Недостаточно средств на балансе."


class OrderStateError(ServiceError):
    user_message = "Заказ находится в некорректном состоянии."


class CartEmptyError(ServiceError):
    user_message = "Корзина пуста."


class ItemUnavailableError(ServiceError):
    user_message = "Товар временно недоступен."


class PromoError(ServiceError):
    pass  # user_message задаётся в момент ошибки


class PaymentNotFoundError(ServiceError):
    user_message = "Платёж не найден."


class ProviderBuyError(ServiceError):
    user_message = "Не удалось выполнить закупку. Мы уже разбираемся с проблемой."
