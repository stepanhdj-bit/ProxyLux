"""Structured (JSON) логирование с редкакцией секретов.

Принцип: технические детали — в лог (с полями контекста), секреты — никогда.
Редкакция по ключам + по шаблону API-ключа в URL.
"""
from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone

SENSITIVE_KEYS = {
    "api_key", "apikey", "api-key", "password", "pass", "secret", "token",
    "authorization", "bot_token", "proxymania_api_key", "yookassa_secret_key",
    "app_encryption_key", "webhook_secret", "credentials",
}
REDACTED = "***"

# Шаблон: /api/<method>/<hex-ключ>/...
_URL_KEY_RE = re.compile(r"(/api/[a-z_]+/)[a-f0-9]{16,64}(/?|\?)")


def redact_text(text: str) -> str:
    if not isinstance(text, str):
        return text
    return _URL_KEY_RE.sub(r"\1" + REDACTED + r"\2", text)


def _sanitize(value: object, key: str | None = None) -> object:
    if key is not None and str(key).lower() in SENSITIVE_KEYS:
        return REDACTED
    if isinstance(value, dict):
        return {str(k): _sanitize(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact_text(record.getMessage()),
        }
        # Контекстные поля заказа (order_id, user_id, ...) — из record.__dict__
        for extra_key in (
            "order_id", "user_id", "payment_id", "provider_order_id",
            "endpoint", "status_code", "request_id", "provider_code",
            "event", "attempt",
        ):
            if hasattr(record, extra_key):
                payload[extra_key] = _sanitize(getattr(record, extra_key))

        if record.exc_info and record.exc_info[0]:
            payload["exc"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
    # Не даём uvicorn/httpx заспамить секретами: используем наш форматтер
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "httpx", "httpcore"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
