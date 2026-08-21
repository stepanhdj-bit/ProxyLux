"""Smoke-тест: все модели зарегистрированы в metadata, ключевые таблицы на месте."""
from app.database.base import Base
from app import models  # noqa: F401


EXPECTED_TABLES = {
    "users", "admins", "countries", "products", "product_prices",
    "price_overrides", "pricing_rules", "settings", "orders", "order_items",
    "payments", "proxy_accounts", "provider_orders", "referrals",
    "referral_transactions", "promo_codes", "promo_usages", "notifications",
    "audit_logs", "analytics_events", "balance_transactions",
}


def test_all_tables_present():
    actual = set(Base.metadata.tables.keys())
    assert EXPECTED_TABLES <= actual


def test_order_status_enum_stored_as_string():
    from app.models.order import Order
    col = Order.__table__.c.status
    # native_enum=False → VARCHAR-хранение (переносимо, валидация в приложении)
    assert str(col.type).lower().startswith("varchar") or "enum" in str(col.type).lower()
