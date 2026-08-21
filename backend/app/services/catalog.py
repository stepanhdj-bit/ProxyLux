"""Каталог: мультипровайдерная синхронизация и чтение.

Каждый товар/страна помечены именем поставщика (`provider`). Каталог магазина
объединяет позиции ВСЕХ сконфигурированных провайдеров; при закупке каждая
позиция выполняется своим поставщиком.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Country, Product, ProductPrice
from app.models.enums import ProxyType
from app.utils.money import pro_rata_monthly_price, to_decimal

# Сентинел: наличие неизвестно (для IPv6 — get_freeproxys их не отслеживает,
# доступность проверяется только при покупке через ошибки buy-эндпоинта).
AVAILABILITY_UNKNOWN = -1

# Продукты (категории) магазина. Динамика по странам — из API поставщиков.
PRODUCT_DEFS: dict[str, dict] = {
    "ipv4": {"name": "IPv4", "description": "Приватные IPv4 прокси", "icon": "🚀", "proxy_type": "ipv4"},
    "ipv4_shared": {"name": "IPv4 Shared", "description": "Общие IPv4 прокси", "icon": "🏠", "proxy_type": "ipv4_shared"},
    "ipv6": {"name": "IPv6", "description": "Приватные IPv6 прокси", "icon": "⚡", "proxy_type": "ipv6"},
}


def product_key_for(country_type: str, code: str, name: str) -> str:
    if country_type == "ipv6":
        return "ipv6"
    if country_type == "ipv4":
        if code == "s4" or "shared" in name.lower():
            return "ipv4_shared"
        return "ipv4"
    return country_type


async def sync_catalog(session: AsyncSession, providers) -> None:
    """Синхронизирует страны и тир-цены из API ВСЕХ поставщиков (upsert).

    `providers` — список реализаций ProviderInterface (configured_providers()).
    """
    if not isinstance(providers, (list, tuple)):
        providers = [providers]

    existing_products = {
        (p.provider, p.provider_key): p for p in (await session.scalars(select(Product))).all()
    }
    existing_countries = {
        (c.provider, c.proxy_type.value, c.provider_code): c
        for c in (await session.scalars(select(Country))).all()
    }
    seen: set[tuple[str, str, str]] = set()

    for provider in providers:
        countries = await provider.list_countries()
        for info in countries:
            key = product_key_for(info.type, info.code, info.name)
            seen.add((provider.name, key, info.code))

            # --- товар (upsert) ---
            product = existing_products.get((provider.name, key))
            if product is None:
                definition = PRODUCT_DEFS[key]
                product = Product(
                    provider=provider.name,
                    provider_key=key,
                    name=definition["name"],
                    description=definition["description"],
                    proxy_type=ProxyType(definition["proxy_type"]),
                    icon=definition["icon"],
                    sort_order=len(existing_products),
                )
                session.add(product)
                await session.flush()
                existing_products[(provider.name, key)] = product

            # --- страна (upsert) ---
            country = existing_countries.get((provider.name, key, info.code))
            if country is None:
                country = Country(
                    provider=provider.name,
                    provider_code=info.code,
                    iso2=info.code if len(info.code) == 2 else None,
                    name=info.name,
                    proxy_type=ProxyType(key),
                    is_shared=(key == "ipv4_shared"),
                )
                session.add(country)
                await session.flush()
                existing_countries[(provider.name, key, info.code)] = country
            else:
                country.name = info.name
                country.proxy_type = ProxyType(key)
                country.is_shared = (key == "ipv4_shared")

            # --- наличие ---
            # Достоверный пер-странный счётчик есть только для IPv4 (getcount /
            # get_freeproxys). Для IPv6 ставим «неизвестно» — реальная проверка
            # произойдёт в buy (коды «недостаточно прокси»).
            if info.type == "ipv6":
                country.available = AVAILABILITY_UNKNOWN
            else:
                try:
                    country.available = await provider.get_availability(info.code, info.type)
                except Exception:  # noqa: BLE001 — наличие некритично
                    country.available = 0

            # --- тир-сетка (пересоздаём) ---
            existing_tiers = (
                await session.scalars(
                    select(ProductPrice).where(
                        ProductPrice.product_id == product.id,
                        ProductPrice.country_id == country.id,
                    )
                )
            ).all()
            for tier in existing_tiers:
                await session.delete(tier)

            tier_min = 1
            for edge, price in zip(info.tier_edges, info.prices):
                session.add(ProductPrice(
                    product_id=product.id,
                    country_id=country.id,
                    period_days=30,
                    tier_min=tier_min,
                    tier_max=edge,
                    base_price=price,
                ))
                tier_min = (edge or 0) + 1

    # Деактивируем позиции, которых больше нет ни у одного провайдера
    for (provider_name, _type, code), country in existing_countries.items():
        if (provider_name, _type, code) not in seen:
            country.is_active = False

    await session.flush()


async def get_unit_cost(
    session: AsyncSession,
    *,
    product_id,
    country_id,
    count: int,
    period_days: int,
) -> Decimal:
    """Себестоимость 1 прокси за период по тир-сетке (про-рата от месячной)."""
    tier = await session.scalar(
        select(ProductPrice).where(
            ProductPrice.product_id == product_id,
            ProductPrice.country_id == country_id,
            ProductPrice.tier_min <= count,
            ((ProductPrice.tier_max.is_(None)) | (ProductPrice.tier_max >= count)),
        )
    )
    if tier is None:
        raise ValueError("no price tier found")
    return pro_rata_monthly_price(tier.base_price, period_days)


@dataclass(frozen=True)
class CatalogCountry:
    country_id: str
    code: str
    name: str
    iso2: str | None
    is_shared: bool
    availability: int
    provider: str


@dataclass(frozen=True)
class CatalogProduct:
    product_id: str
    key: str
    name: str
    icon: str | None
    proxy_type: str
    provider: str
    countries: list[CatalogCountry]


async def get_catalog(session: AsyncSession, provider=None) -> list[CatalogProduct]:
    """Каталог для UI: товары со странами (из снапшота БД), сгруппированные по провайдеру."""
    products = (await session.scalars(select(Product).where(Product.is_active).order_by(Product.sort_order))).all()
    result: list[CatalogProduct] = []
    for product in products:
        product_type = ProxyType(product.provider_key)
        countries = (
            await session.scalars(
                select(Country).where(
                    Country.is_active,
                    Country.provider == product.provider,
                    Country.proxy_type == product_type,
                ).order_by(Country.name)
            )
        ).all()
        country_views = [
            CatalogCountry(
                country_id=str(c.id),
                code=c.provider_code,
                name=c.name,
                iso2=c.iso2,
                is_shared=c.is_shared,
                availability=c.available if c.available is not None else AVAILABILITY_UNKNOWN,
                provider=c.provider,
            )
            for c in countries
        ]
        result.append(CatalogProduct(
            product_id=str(product.id),
            key=product.provider_key,
            name=product.name,
            icon=product.icon,
            proxy_type=product.proxy_type.value,
            provider=product.provider,
            countries=country_views,
        ))
    return result


async def get_country_by_code(session: AsyncSession, code: str, provider: str = "proxymania") -> Country | None:
    return await session.scalar(
        select(Country).where(Country.provider == provider, Country.provider_code == code)
    )


def to_decimal_price(value: object) -> Decimal:
    return to_decimal(value)
