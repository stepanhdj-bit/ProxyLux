"""Шифрование чувствительных полей (пароли прокси) при хранении.

Используется Fernet (AES-128-CBC + HMAC). Ключ — APP_ENCRYPTION_KEY из env.
Пароли прокси никогда не пишутся в БД открытым текстом и не логируются.
"""
from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken


def validate_key(key: str) -> bool:
    try:
        Fernet(key.encode())
        return True
    except Exception:
        return False


def generate_key() -> str:
    return Fernet.generate_key().decode()


class SecretCipher:
    def __init__(self, key: str):
        if not key:
            raise ValueError("APP_ENCRYPTION_KEY is not set")
        self._fernet = Fernet(key.encode())

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode()).decode()
        except InvalidToken as exc:
            raise ValueError("failed to decrypt secret") from exc
