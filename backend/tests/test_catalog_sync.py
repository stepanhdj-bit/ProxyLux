"""Синхронизация каталога: деактивация исчезнувших стран."""
from sqlalchemy import select

from app.models import Country
from app.services.catalog import AVAILABILITY_UNKNOWN, sync_catalog


async def test_sync_availability_for_mock(seeded, session, provider):
    r3 = await session.scalar(select(Country).where(Country.provider_code == "r3"))
    r4 = await session.scalar(select(Country).where(Country.provider_code == "r4"))
    # IPv4 — реальное число от провайдера; IPv6 — сентинел «неизвестно»
    assert r4.available == 500
    assert r3.available == AVAILABILITY_UNKNOWN


async def test_sync_sets_unknown_availability_for_proxymania_ipv6(seeded, session):
    from app.integrations.providers.mock import MockProvider

    class NamedMock(MockProvider):
        name = "proxymania"

    await sync_catalog(session, [NamedMock()])
    await session.commit()

    r3 = await session.scalar(select(Country).where(
        Country.provider == "proxymania", Country.provider_code == "r3"))
    r4 = await session.scalar(select(Country).where(
        Country.provider == "proxymania", Country.provider_code == "r4"))
    assert r3.available == AVAILABILITY_UNKNOWN
    assert r4.available > 0


async def test_sync_deactivates_missing_countries(seeded, session, provider):
    codes_before = {
        c.provider_code for c in (await session.scalars(select(Country))).all()
    }
    assert "t4" in codes_before  # Турция есть в mock-каталоге

    # Убираем Турцию у провайдера и пересинкаем
    provider._catalog.pop(("ipv4", "t4"))
    await sync_catalog(session, provider)
    await session.commit()

    t4 = await session.scalar(select(Country).where(Country.provider_code == "t4"))
    assert t4 is not None
    assert t4.is_active is False

    # Остальные остались активными
    r4 = await session.scalar(select(Country).where(Country.provider_code == "r4"))
    assert r4.is_active is True
