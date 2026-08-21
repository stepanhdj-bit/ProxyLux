"""Ограниченный retry с exponential backoff + jitter.

- Транзиентные ошибки (429/5xx/сеть/ProviderTemporaryError) — повторяем (конечное число раз).
- Постоянные (400/401/403/404/ProviderPermanentError) — не повторяем бесконечно.
"""
from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

from app.core.constants import TRANSIENT_HTTP_STATUS

T = TypeVar("T")
log = logging.getLogger("app.retry")


def _default_is_retryable(exc: BaseException) -> bool:
    # Локальный импорт, чтобы не тянуть httpx в те модули, где он не нужен.
    from httpx import HTTPStatusError, TimeoutException, TransportError

    from app.integrations.providers.errors import ProviderTemporaryError

    if isinstance(exc, ProviderTemporaryError):
        return True
    if isinstance(exc, (TimeoutException, TransportError)):
        return True
    if isinstance(exc, HTTPStatusError):
        return exc.response.status_code in TRANSIENT_HTTP_STATUS
    return False


async def async_retry(
    func: Callable[[], Awaitable[T]],
    *,
    attempts: int = 5,
    base_delay: float = 0.5,
    max_delay: float = 30.0,
    jitter: bool = True,
    is_retryable: Callable[[BaseException], bool] | None = None,
    on_retry: Callable[[int, BaseException], None] | None = None,
) -> T:
    """Выполнить `func`, повторяя при транзиентных ошибках.

    Постоянная ошибка пробрасывается сразу; при исчерпании попыток
    пробрасывается исходное (последнее) исключение.
    """
    predicate = is_retryable or _default_is_retryable

    for attempt in range(1, attempts + 1):
        try:
            return await func()
        except Exception as exc:  # noqa: BLE001 — обрабатываем и классифицируем
            retryable = predicate(exc)
            if not retryable or attempt == attempts:
                raise
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            if jitter:
                delay *= 0.5 + random.random()
            log.warning(
                "retrying after transient error",
                extra={"attempt": attempt, "error": str(exc), "delay": round(delay, 3)},
            )
            if on_retry is not None:
                on_retry(attempt, exc)
            await asyncio.sleep(delay)
