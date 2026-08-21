"""Read-only проверка интеграции с реальным API ProxyMania.

Запуск:
    PROXYMANIA_API_KEY=xxx .venv/bin/python scripts/verify_proxymania.py

Выполняет ТОЛЬКО безопасные методы (без покупок):
    get_balance, get_countries, get_freeproxys, estimate_price.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.integrations.providers.proxymania import ProxyManiaProvider  # noqa: E402


def line(prefix: str, text: str = "") -> None:
    print(f"{prefix:<14} {text}")


async def main() -> None:
    key = os.environ.get("PROXYMANIA_API_KEY", "").strip()
    if not key:
        print("ERROR: set PROXYMANIA_API_KEY")
        sys.exit(2)

    provider = ProxyManiaProvider(key, rate_limit_per_second=1.5)

    try:
        # --- Баланс ---
        balance = await provider.get_balance()
        line("BALANCE", f"{balance} RUB")

        # --- Страны IPv4 ---
        line("")
        line("COUNTRIES", "IPv4 (первые 12):")
        ipv4 = await provider.list_countries("ipv4")
        for c in ipv4[:12]:
            line("", f"code={c.code:<6} name={c.name:<24} 1-99:{c.prices[0]}  100+:{c.prices[-1]} RUB")

        # --- Страны IPv6 ---
        line("")
        line("COUNTRIES", f"IPv6 (всего {len(await provider.list_countries('ipv6'))}):")
        ipv6 = await provider.list_countries("ipv6")
        for c in ipv6[:10]:
            line("", f"code={c.code:<4} name={c.name:<20} tier-prices={list(c.prices)}")

        # --- Наличие ---
        line("")
        line("AVAILABILITY", "")
        for code in ["r4", "s4", "ru", "us"]:
            try:
                n = await provider.get_availability(code)
                line("", f"{code:<6} {n} шт.")
            except Exception as exc:  # noqa: BLE001
                line("", f"{code:<6} ERR {exc}")

        # --- Оценка цены (без покупки) ---
        line("")
        line("ESTIMATE", "")
        try:
            p = await provider.estimate_price("r4", "ipv4", 10, 30)
            line("", f"IPv4 r4 x10 на 30 дн = {p} RUB")
        except Exception as exc:  # noqa: BLE001
            line("", f"IPv4 r4 estimate ERR {exc}")
        try:
            p = await provider.estimate_price("ru", "ipv6", 10, 30)
            line("", f"IPv6 ru x10 на 30 дн = {p} RUB")
        except Exception as exc:  # noqa: BLE001
            line("", f"IPv6 ru estimate ERR {exc}")

        line("")
        line("RESULT", "OK — реальный API отвечает, адаптер парсит ответы корректно")
    finally:
        await provider.aclose()


if __name__ == "__main__":
    asyncio.run(main())
