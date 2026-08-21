"""Конфигурация приложения (pydantic-settings).

Все секреты — только из environment / .env. Никаких значений по умолчанию
для секретов, кроме заведомо безопасных dev-значений.
"""
from __future__ import annotations

import json
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Приложение -------------------------------------------
    app_name: str = "ProxyLux"
    app_env: str = "development"  # development | production
    debug: bool = False

    # --- Telegram ----------------------------------------------
    bot_token: str = ""
    bot_username: str = "your_bot"
    admin_ids: list[int] = []

    # --- WebApp / домены ---------------------------------------
    webapp_url: str = "https://shop.example.com"
    api_base_url: str = "https://shop.example.com"

    # --- База данных и Redis -----------------------------------
    database_url: str = "postgresql+asyncpg://proxyshop:proxyshop@localhost:5432/proxyshop"
    redis_url: str = "redis://localhost:6379/0"

    # --- Поставщик прокси --------------------------------------
    provider_name: str = "mock"  # proxymania | mock | mockwide | proxy6 | proxystore
    proxymania_api_key: str = ""
    proxymania_base_url: str = "https://proxymania.su/api"
    provider_timeout_seconds: float = 15.0
    provider_rate_limit_per_second: float = 2.0
    # Мультипровайдер: JSON-список [{name, api_key, base_url}, ...].
    # Пример: PROVIDERS='[{"name":"proxymania","api_key":"..."},{"name":"mockwide"}]'
    providers: list[dict] = []

    # --- Платежи -------------------------------------------------
    # Провайдер по умолчанию: yookassa | cryptobot | mock
    payment_provider: str = "mock"
    yookassa_shop_id: str = ""
    yookassa_secret_key: str = ""
    # CryptoBot (Crypto Pay API, https://pay.crypt.bot): токен из @CryptoBot
    cryptobot_token: str = ""
    webhook_secret: str = ""

    # --- Безопасность --------------------------------------------
    app_encryption_key: str = ""

    # --- Ценообразование ------------------------------------------
    default_currency: str = "RUB"
    default_markup_percent: float = 30.0
    price_change_tolerance_percent: float = 5.0

    # --- FX (конвертация валют поставщиков к DEFAULT_CURRENCY) ----
    # JSON: {"USD": 90.0} — 1 USD = 90 DEFAULT_CURRENCY.
    # Если валюта поставщика отсутствует в словаре — ошибка при расчёте цены.
    provider_fx_rates: dict[str, float] = {}

    # --- Реферальная программа ------------------------------------
    referral_reward_percent: float = 10.0

    @field_validator("admin_ids", mode="before")
    @classmethod
    def _parse_admin_ids(cls, v: object) -> object:
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return []
            if v.startswith("["):
                return json.loads(v)
            return [int(x) for x in v.split(",") if x.strip()]
        return v

    @field_validator("provider_fx_rates", mode="before")
    @classmethod
    def _parse_fx_rates(cls, v: object) -> object:
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return {}
            return json.loads(v)
        return v

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def provider_configs(self) -> list[dict]:
        """Список конфигураций провайдеров (мультипровайдер).

        Приоритет: PROVIDERS (JSON) → одиночная настройка provider_name/ключ.
        """
        if self.providers:
            return self.providers
        return [{
            "name": self.provider_name,
            "api_key": self.proxymania_api_key,
            "base_url": self.proxymania_base_url,
        }]


@lru_cache
def get_settings() -> Settings:
    return Settings()
