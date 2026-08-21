"""Корзина (Redis с TTL; MemoryStore для тестов/dev без Redis)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Protocol

from app.database.redis import get_redis

CART_TTL_SECONDS = 24 * 3600


@dataclass
class CartItem:
    product_key: str
    country_code: str
    type: str            # ipv4 | ipv6
    period_days: int
    count: int
    protocol: str        # https | socks5
    # Поставщик позиции; None = определить автоматически (единственное совпадение).
    provider: str | None = None

    @staticmethod
    def from_dict(d: dict) -> "CartItem":
        return CartItem(
            product_key=d["product_key"],
            country_code=d["country_code"],
            type=d["type"],
            period_days=int(d["period_days"]),
            count=int(d["count"]),
            protocol=d["protocol"],
            provider=d.get("provider"),
        )


class CartStore(Protocol):
    async def get(self, user_id: str) -> list[dict]: ...
    async def set(self, user_id: str, items: list[dict]) -> None: ...


class RedisCartStore:
    def __init__(self, redis=None):
        self._redis = redis

    def _r(self):
        return self._redis or get_redis()

    async def get(self, user_id: str) -> list[dict]:
        raw = await self._r().get(f"cart:{user_id}")
        return json.loads(raw) if raw else []

    async def set(self, user_id: str, items: list[dict]) -> None:
        r = self._r()
        await r.set(f"cart:{user_id}", json.dumps(items), ex=CART_TTL_SECONDS)


class MemoryCartStore:
    """Для тестов и dev без Redis."""
    def __init__(self):
        self._data: dict[str, list[dict]] = {}

    async def get(self, user_id: str) -> list[dict]:
        return [dict(x) for x in self._data.get(user_id, [])]

    async def set(self, user_id: str, items: list[dict]) -> None:
        self._data[user_id] = [dict(x) for x in items]


class CartService:
    def __init__(self, store: CartStore | None = None):
        self.store = store or RedisCartStore()

    async def list(self, user_id: str) -> list[CartItem]:
        return [CartItem.from_dict(d) for d in await self.store.get(user_id)]

    async def add(self, user_id: str, item: CartItem) -> list[CartItem]:
        items = await self.list(user_id)
        for existing in items:
            if (
                existing.product_key == item.product_key
                and existing.country_code == item.country_code
                and existing.period_days == item.period_days
                and existing.protocol == item.protocol
                and (existing.provider or None) == (item.provider or None)
            ):
                existing.count += item.count
                await self.store.set(user_id, [asdict(i) for i in items])
                return items
        items.append(item)
        await self.store.set(user_id, [asdict(i) for i in items])
        return items

    async def update_count(self, user_id: str, index: int, count: int) -> list[CartItem]:
        items = await self.list(user_id)
        if index < 0 or index >= len(items):
            return items
        if count <= 0:
            return await self.remove(user_id, index)
        items[index].count = count
        await self.store.set(user_id, [asdict(i) for i in items])
        return items

    async def remove(self, user_id: str, index: int) -> list[CartItem]:
        items = await self.list(user_id)
        if 0 <= index < len(items):
            items.pop(index)
            await self.store.set(user_id, [asdict(i) for i in items])
        return items

    async def clear(self, user_id: str) -> None:
        await self.store.set(user_id, [])


_cart_service: CartService | None = None


def get_cart_service() -> CartService:
    """Фабрика: Memory в dev/test, Redis в production."""
    global _cart_service
    if _cart_service is None:
        from app.core.config import get_settings

        if get_settings().app_env in ("development", "test"):
            _cart_service = CartService(MemoryCartStore())
        else:
            _cart_service = CartService(RedisCartStore())
    return _cart_service
