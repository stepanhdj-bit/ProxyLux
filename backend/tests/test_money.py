from decimal import Decimal

import pytest

from app.utils.money import (
    apply_fixed_markup,
    apply_percent_markup,
    customer_price,
    floor_price,
    pro_rata_monthly_price,
    round_money,
    round_up_money,
    to_decimal,
)


def test_to_decimal_float_uses_str():
    assert to_decimal(0.1) == Decimal("0.1")  # не 0.1000000000000000055…


def test_percent_markup():
    # себестоимость 100 ₽, наценка 30% → 130 ₽ (пример из ТЗ)
    assert apply_percent_markup(100, 30) == Decimal("130")


def test_fixed_markup():
    assert apply_fixed_markup(100, 15) == Decimal("115")


def test_customer_price_requires_one_markup():
    with pytest.raises(ValueError):
        customer_price(100, markup_percent=30, markup_fixed=5)
    with pytest.raises(ValueError):
        customer_price(100)


def test_rounding():
    assert round_money("1.005") == Decimal("1.01")       # HALF_UP
    assert round_up_money("1.001") == Decimal("1.01")    # UP


def test_floor_price():
    assert floor_price(100, "0.5") == Decimal("100.5")


def test_pro_rata_monthly_price():
    assert pro_rata_monthly_price(30, 30) == Decimal("30")
    assert pro_rata_monthly_price(30, 15) == Decimal("15")
    assert pro_rata_monthly_price(30, 3) == Decimal("3")
