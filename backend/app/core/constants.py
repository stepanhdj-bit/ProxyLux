"""Общие константы."""
from __future__ import annotations

# TTL кэша (секунды)
CACHE_TTL_COUNTRIES = 600          # страны/типы
CACHE_TTL_PRICES = 600             # цены
CACHE_TTL_AVAILABILITY = 90        # наличие (часто меняется)
CACHE_TTL_SETTINGS = 300           # настройки

# Ключи кэша
CACHE_KEY_COUNTRIES = "catalog:countries:{type}"
CACHE_KEY_AVAILABILITY = "catalog:availability:{country}"
CACHE_KEY_PRICES = "catalog:prices:{country}:{type}"

# События аналитики (для конверсионной воронки)
ANALYTICS_EVENTS = {
    "user_started", "catalog_opened", "product_viewed", "added_to_cart",
    "checkout_started", "payment_created", "payment_success", "order_created",
    "proxy_delivered", "order_failed",
}

# Периоды продления (дни): 1/2/3/6/12 мес — поддерживаются API renew
RENEW_PERIODS_DAYS = (30, 60, 90, 180, 360)

# Транзиентные HTTP-статусы для retry
TRANSIENT_HTTP_STATUS = {408, 425, 429, 500, 502, 503, 504}
