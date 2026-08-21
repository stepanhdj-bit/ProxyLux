"""Валидация Telegram initData."""
import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from app.core.security import validate_init_data

BOT_TOKEN = "123456:TESTBOTTOKEN"


def make_init_data(user_id: int, bot_token: str = BOT_TOKEN, auth_date: int | None = None) -> str:
    params = {
        "auth_date": str(auth_date or int(time.time())),
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "user": json.dumps({"id": user_id, "first_name": "Test", "username": "tester",
                            "language_code": "ru"}, separators=(",", ":")),
    }
    data_check_string = "\n".join(f"{k}={params[k]}" for k in sorted(params))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    params["hash"] = hmac.new(secret, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(params)


def test_valid_init_data():
    data = validate_init_data(make_init_data(123), BOT_TOKEN)
    assert data is not None
    assert data["id"] == 123
    assert data["username"] == "tester"


def test_tampered_init_data_rejected():
    raw = make_init_data(123)
    # подменим user, не пересчитав hash
    raw = raw.replace("tester", "hacker")
    assert validate_init_data(raw, BOT_TOKEN) is None


def test_wrong_bot_token_rejected():
    assert validate_init_data(make_init_data(123), "111:OTHER") is None


def test_expired_init_data_rejected():
    data = validate_init_data(make_init_data(123, auth_date=int(time.time()) - 100000), BOT_TOKEN)
    assert data is None


def test_missing_hash_rejected():
    assert validate_init_data("auth_date=1&user={}", BOT_TOKEN) is None
