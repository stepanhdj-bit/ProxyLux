"""Регистрация всех моделей в metadata Base (для Alembic и импортов)."""
from app.models.catalog import Country, PricingRule, PriceOverride, Product, ProductPrice, Setting
from app.models.misc import AnalyticsEvent, AuditLog, Notification
from app.models.order import Order, OrderItem
from app.models.payment import Payment
from app.models.promo import PromoCode, PromoUsage
from app.models.proxy import ProviderOrder, ProxyAccount
from app.models.referral import Referral, ReferralTransaction
from app.models.user import Admin, BalanceTransaction, User

__all__ = [
    "User", "Admin", "BalanceTransaction",
    "Country", "Product", "ProductPrice", "PriceOverride", "PricingRule", "Setting",
    "Order", "OrderItem",
    "Payment",
    "ProxyAccount", "ProviderOrder",
    "Referral", "ReferralTransaction",
    "PromoCode", "PromoUsage",
    "Notification", "AuditLog", "AnalyticsEvent",
]
