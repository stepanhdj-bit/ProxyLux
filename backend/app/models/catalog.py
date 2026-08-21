"""Каталог: страны, товары, цены, наценка, overrides."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPkMixin, json_type
from app.models.enums import PROXY_TYPE, ProxyType


class Country(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "countries"
    __table_args__ = (
        UniqueConstraint("provider", "proxy_type", "provider_code", name="uq_countries_provider_code"),
    )

    provider: Mapped[str] = mapped_column(String(32), default="proxymania", nullable=False)
    provider_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # r4/s4/ru/us…
    iso2: Mapped[str | None] = mapped_column(String(2))
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    proxy_type: Mapped[ProxyType] = mapped_column(PROXY_TYPE, nullable=False)
    is_shared: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Наличие (снапшот, обновляется sync_catalog в фоне; перед покупкой — ре-чек)
    available: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Product(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("provider", "provider_key", name="uq_products_provider_key"),
    )

    provider: Mapped[str] = mapped_column(String(32), default="proxymania", nullable=False)
    provider_key: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # ipv4/ipv6…
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    proxy_type: Mapped[ProxyType] = mapped_column(PROXY_TYPE, nullable=False)
    icon: Mapped[str | None] = mapped_column(String(16))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ProductPrice(UUIDPkMixin, Base):
    """Тир-сетка себестоимости (снапшот из API поставщика)."""
    __tablename__ = "product_prices"
    __table_args__ = ()

    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    country_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("countries.id", ondelete="CASCADE"), index=True)
    period_days: Mapped[int] = mapped_column(Integer, nullable=False)
    tier_min: Mapped[int] = mapped_column(Integer, nullable=False)
    tier_max: Mapped[int | None] = mapped_column(Integer)  # None = без верхней границы
    base_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)  # за 1 прокси/мес
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PriceOverride(UUIDPkMixin, TimestampMixin, Base):
    """Индивидуальная цена товара (побеждает любые правила наценки)."""
    __tablename__ = "price_overrides"

    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    country_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("countries.id", ondelete="CASCADE"))
    period_days: Mapped[int | None] = mapped_column(Integer)
    customer_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PricingRule(UUIDPkMixin, TimestampMixin, Base):
    """Правила наценки: global / product / category / country."""
    __tablename__ = "pricing_rules"

    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    country_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("countries.id", ondelete="CASCADE"))
    rule_type: Mapped[str] = mapped_column(String(16), nullable=False)  # percent_markup | fixed_markup
    value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(json_type(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
