"""Read-only проверка любого сконфигурированного провайдера.

Запуск (пример):
    PROVIDERS='[{"name":"proxy6","api_key":"..."}]' .venv/bin/python scripts/verify_provider.py

Выполняет ТОЛЬКО безопасные методы (без покупок):
    get_balance, list_countries, get_availability, estimate_price.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.integrations.providers.registry import configured_providers  # noqa: E402


async def main() -> None:
    providers = configured_providers()
    if not providers:
        print("ERROR: no providers configured (set PROVIDERS or PROVIDER_NAME)")
        sys.exit(2)

    for provider in providers:
        print(f"\n=== {provider.name} ({getattr(provider, 'currency', '?')}) ===")
        try:
            print(f"balance: {await provider.get_balance()}")
        except Exception as exc:  # noqa: BLE001
            print(f"balance: ERROR {exc}")

        for ptype in ("ipv4", "ipv4_shared", "ipv6"):
            try:
                countries = await provider.list_countries(ptype)
                print(f"  {ptype}: {len(countries)} стран", end="")
                if countries:
                    sample = countries[0]
                    print(f" · пример {sample.code} {sample.name} {sample.price_for(1)}")
                else:
                    print()
            except Exception as exc:  # noqa: BLE001
                print(f"  {ptype}: ERROR {exc}")

        # Наличие пары стран (IPv4)
        for code in ("ru", "us", "de"):
            try:
                print(f"  наличие {code}: {await provider.get_availability(code, 'ipv4')}")
            except Exception as exc:  # noqa: BLE001
                print(f"  наличие {code}: ERROR {exc}")
                break

        # Оценка цены
        try:
            print(f"  estimate ru ipv4 x1 30d: {await provider.estimate_price('ru', 'ipv4', 1, 30)}")
        except Exception as exc:  # noqa: BLE001
            print(f"  estimate: ERROR {exc}")

        try:
            await provider.aclose()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    asyncio.run(main())
