"""Работа с деньгами: только Decimal, без float.

Все цены в системе считаются в Decimal и хранятся как NUMERIC в БД.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP, ROUND_UP

CENT = Decimal("0.01")
ONE_HUNDRED = Decimal("100")
MONTH_DAYS = Decimal("30")


def to_decimal(value: object) -> Decimal:
    """Безопасное приведение к Decimal (число/строка/int/float)."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, bool):
        return Decimal(int(value))
    return Decimal(str(value))


def round_money(value: object, places: int = 2) -> Decimal:
    """Округление к ближайшей копейке (HALF_UP)."""
    return to_decimal(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def round_up_money(value: object, places: int = 2) -> Decimal:
    """Округление вверх (для клиентской цены, чтобы не терять копейки)."""
    return to_decimal(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_UP)


def apply_percent_markup(cost: object, percent: object) -> Decimal:
    """цена = себестоимость × (1 + percent/100)."""
    cost_d = to_decimal(cost)
    percent_d = to_decimal(percent)
    return cost_d * (Decimal("1") + percent_d / ONE_HUNDRED)


def apply_fixed_markup(cost: object, fixed: object) -> Decimal:
    """цена = себестоимость + фиксированная сумма."""
    return to_decimal(cost) + to_decimal(fixed)


def customer_price(cost: object, *, markup_percent: object | None = None,
                   markup_fixed: object | None = None) -> Decimal:
    """Клиентская цена по правилу наценки. Ровно один тип наценки."""
    if markup_percent is not None and markup_fixed is not None:
        raise ValueError("only one markup type allowed")
    if markup_percent is not None:
        return apply_percent_markup(cost, markup_percent)
    if markup_fixed is not None:
        return apply_fixed_markup(cost, markup_fixed)
    raise ValueError("no markup provided")


def floor_price(cost: object, min_margin: object = CENT) -> Decimal:
    """Минимальная цена = себестоимость + минимальная маржа (защита от отрицательной маржи)."""
    return to_decimal(cost) + to_decimal(min_margin)


def pro_rata_monthly_price(monthly_price: object, period_days: object) -> Decimal:
    """Пропорциональная цена за период от месячной цены (оценка)."""
    return to_decimal(monthly_price) * (to_decimal(period_days) / MONTH_DAYS)


def convert_to_base(amount: object, currency: str | None, base: str, rates: dict) -> Decimal:
    """Конвертация суммы из валюты поставщика в базовую валюту магазина.

    Если валюта совпадает с базовой — возвращает как есть. Иначе умножает на
    курс из `rates` (ключ — код валюты, значение — сколько `base` за 1 единицу).
    Не округляет (округление — на усмотрение вызывающего).
    """
    value = to_decimal(amount)
    cur = (currency or base).upper()
    if cur == base:
        return value
    rate = rates.get(cur)
    if not rate:
        raise ValueError(f"no FX rate configured for {cur} (set PROVIDER_FX_RATES)")
    return value * to_decimal(rate)
