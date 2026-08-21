"""Прокси пользователя: список, продление."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Country, Product, ProxyAccount, User
from app.models.enums import BalanceTxType, ProxyAccountStatus
from app.services.balance import change_balance
from app.services.errors import InsufficientBalanceError
from app.services.pricing import resolve_customer_price
from app.utils.crypto import SecretCipher
from app.utils.money import convert_to_base, round_money


def _product_key_for(account: ProxyAccount) -> str:
    if account.proxy_type == "ipv6":
        return "ipv6"
    if "shared" in (account.country or "") or account.proxy_type == "ipv4_shared":
        return "ipv4_shared"
    return "ipv4"


def _extend_expire(expire_at: datetime | None, period_days: int) -> datetime:
    """Продлевает дату окончания (naive → трактуем как UTC)."""
    base = expire_at if expire_at is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return base + timedelta(days=period_days)


async def list_user_proxies(
    session: AsyncSession, user_id: uuid.UUID, cipher: SecretCipher
) -> list[dict]:
    accounts = (
        await session.scalars(
            select(ProxyAccount)
            .where(ProxyAccount.user_id == user_id)
            .order_by(ProxyAccount.created_at.desc())
        )
    ).all()
    return [_proxy_to_dict(account, cipher) for account in accounts]


def _proxy_to_dict(account: ProxyAccount, cipher: SecretCipher) -> dict:
    password = None
    if account.password_enc:
        try:
            password = cipher.decrypt(account.password_enc)
        except ValueError:
            password = None
    return {
        "id": str(account.id),
        "provider_proxy_id": account.provider_proxy_id,
        "ip": account.ip,
        "port": account.port,
        "username": account.username,
        "password": password,
        "protocol": account.protocol.value,
        "proxy_type": account.proxy_type,
        "country": account.country,
        "expire_at": account.expire_at.isoformat() if account.expire_at else None,
        "status": account.status.value,
        "auto_renew": account.auto_renew,
        "auto_renew_period_days": account.auto_renew_period_days,
        "connection_string": _connection_string(account, password),
    }


def _connection_string(account: ProxyAccount, password: str | None) -> str | None:
    if not account.ip:
        return None
    scheme = "socks5" if account.protocol.value == "socks5" else "http"
    if account.username:
        return f"{scheme}://{account.username}:{password}@{account.ip}:{account.port}"
    return f"{account.ip}:{account.port}"


async def renew_proxy(
    session: AsyncSession,
    provider,
    *,
    user: User,
    proxy_account: ProxyAccount,
    period_days: int,
) -> dict:
    """Продление одного прокси: у поставщика + списание с баланса клиента."""
    # Продлеваем через поставщика, у которого куплен прокси (мультипровайдер).
    from app.integrations.providers.registry import get_provider

    if proxy_account.provider and proxy_account.provider != getattr(provider, "name", None):
        provider = get_provider(proxy_account.provider)

    result = await provider.renew(
        [proxy_account.provider_proxy_id],
        type="ipv4" if proxy_account.proxy_type in ("ipv4", "ipv4_shared") else "ipv6",
        country=proxy_account.country or None,
        period=period_days,
    )

    # Цена клиента за продление (наценка применяется к стоимости продления)
    country = await session.scalar(
        select(Country).where(
            Country.provider == provider.name, Country.provider_code == proxy_account.country
        )
    )
    product = await session.scalar(
        select(Product).where(
            Product.provider == provider.name, Product.provider_key == _product_key_for(proxy_account)
        )
    )
    # Конвертация валюты поставщика (USD → RUB) перед расчётом наценки
    settings = get_settings()
    provider_currency = getattr(provider, "currency", None) or settings.default_currency
    unit_cost = convert_to_base(
        result.sum, provider_currency, settings.default_currency, settings.provider_fx_rates
    )
    customer_price = round_money(await resolve_customer_price(
        session,
        product=product,
        country=country,
        period_days=period_days,
        unit_cost=unit_cost,
    ))

    await change_balance(
        session,
        user_id=user.id,
        amount=-customer_price,
        tx_type=BalanceTxType.AUTO_RENEW,
        idempotency_key=f"renew:{proxy_account.provider_proxy_id}:{period_days}:{result.transaction_id}",
        description=f"Продление прокси #{proxy_account.provider_proxy_id} на {period_days} дн.",
    )
    proxy_account.auto_renew_period_days = period_days
    proxy_account.expire_at = _extend_expire(proxy_account.expire_at, period_days)
    await session.flush()
    return {"transaction_id": result.transaction_id, "sum": result.sum, "charged": customer_price}


async def estimate_renew_cost(
    session: AsyncSession, provider, proxy_account: ProxyAccount, period_days: int
) -> Decimal:
    """Оценка стоимости продления одного прокси (без списания)."""
    # Продление идёт через поставщика, у которого куплен прокси
    from app.integrations.providers.registry import get_provider

    if proxy_account.provider and proxy_account.provider != getattr(provider, "name", None):
        provider = get_provider(proxy_account.provider)

    provider_type = (
        "ipv4" if proxy_account.proxy_type in ("ipv4", "ipv4_shared") else "ipv6"
    )
    est = await provider.estimate_price(
        proxy_account.country or "", provider_type, 1, period_days
    )
    settings = get_settings()
    provider_currency = getattr(provider, "currency", None) or settings.default_currency
    est = convert_to_base(
        est, provider_currency, settings.default_currency, settings.provider_fx_rates
    )
    country = await session.scalar(
        select(Country).where(
            Country.provider == provider.name, Country.provider_code == proxy_account.country
        )
    )
    product = await session.scalar(
        select(Product).where(
            Product.provider == provider.name, Product.provider_key == _product_key_for(proxy_account)
        )
    )
    return round_money(await resolve_customer_price(
        session, product=product, country=country, period_days=period_days, unit_cost=est,
    ))


async def mark_expired_proxies(session: AsyncSession) -> int:
    """Помечает прокси с истёкшим сроком как EXPIRED. Возвращает количество."""
    now = datetime.now(timezone.utc)
    accounts = (
        await session.scalars(
            select(ProxyAccount).where(
                ProxyAccount.status == ProxyAccountStatus.ACTIVE,
                ProxyAccount.expire_at.is_not(None),
                ProxyAccount.expire_at <= now,
            )
        )
    ).all()
    for account in accounts:
        account.status = ProxyAccountStatus.EXPIRED
    await session.flush()
    return len(accounts)


async def notify_expiring_proxies(session: AsyncSession, notifier, days: int = 2) -> int:
    """Предупреждает о прокси, истекающих ≤ days дней (один раз на прокси)."""
    soon = datetime.now(timezone.utc) + timedelta(days=days)
    accounts = (
        await session.scalars(
            select(ProxyAccount).where(
                ProxyAccount.status == ProxyAccountStatus.ACTIVE,
                ProxyAccount.auto_renew.is_(False),
                ProxyAccount.expire_at.is_not(None),
                ProxyAccount.expire_at <= soon,
                ProxyAccount.expire_notified_at.is_(None),
            )
        )
    ).all()
    notified = 0
    for account in accounts:
        user = await session.get(User, account.user_id)
        if user is None:
            continue
        await notifier.send(
            user.telegram_id,
            f"⚠️ Прокси #{account.provider_proxy_id} истекает "
            f"{account.expire_at.strftime('%Y-%m-%d') if account.expire_at else 'скоро'}.\n"
            f"Продлите его в «📦 Мои прокси», чтобы не потерять доступ.",
        )
        account.expire_notified_at = datetime.now(timezone.utc)
        notified += 1
    await session.flush()
    return notified


async def renew_all_proxies(
    session: AsyncSession,
    provider,
    *,
    user: User,
    period_days: int = 30,
) -> dict:
    """Продление всех активных прокси пользователя.

    Сначала оцениваем общую стоимость и проверяем баланс — чтобы не продлить
    часть прокси и упереться в нехватку средств (продление у поставщика
    необратимо). Затем продлеваем по одному (идемпотентно по transaction_id).
    """
    accounts = (
        await session.scalars(
            select(ProxyAccount).where(
                ProxyAccount.user_id == user.id,
                ProxyAccount.status == "active",
                ProxyAccount.country.is_not(None),
            )
        )
    ).all()
    if not accounts:
        return {"renewed": 0, "total_charged": Decimal("0")}

    total_est = Decimal("0")
    for account in accounts:
        total_est += await estimate_renew_cost(session, provider, account, period_days)
    total_est = round_money(total_est)
    if user.balance < total_est:
        raise InsufficientBalanceError(
            f"Недостаточно средств: нужно {total_est} ₽, на балансе {user.balance} ₽"
        )

    total_charged = Decimal("0")
    for account in accounts:
        result = await renew_proxy(session, provider, user=user,
                                   proxy_account=account, period_days=period_days)
        total_charged += result["charged"]
    return {"renewed": len(accounts), "total_charged": round_money(total_charged)}
