"""Валидация Telegram WebApp initData (HMAC-SHA256) и RBAC."""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


def validate_init_data(init_data: str, bot_token: str, max_age: int = 86400) -> dict | None:
    """Проверяет подпись initData и возвращает данные пользователя (или None).

    Официальный алгоритм Telegram:
      secret_key = HMAC_SHA256(key="WebAppData", msg=bot_token)
      hash = HMAC_SHA256(key=secret_key, msg=data_check_string)
    data_check_string = отсортированные по ключу пары "k=v" через \n (без hash).
    """
    if not init_data or not bot_token:
        return None
    params = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = params.pop("hash", None)
    if not received_hash:
        return None

    data_check_string = "\n".join(f"{k}={params[k]}" for k in sorted(params))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received_hash):
        return None

    auth_date = int(params.get("auth_date", "0") or 0)
    if auth_date and time.time() - auth_date > max_age:
        return None

    user_raw = params.get("user")
    if user_raw:
        try:
            return json.loads(user_raw)
        except json.JSONDecodeError:
            return None
    return {"id": None}
