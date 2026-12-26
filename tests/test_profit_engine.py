from decimal import Decimal

import pytest

from app.core.profit_engine import (
    ProfitPolicyError,
    calculate_sell_price,
    validate_profit,
)


def test_dynamic_price_enforces_minimum_gross_margin() -> None:
    price = calculate_sell_price(
        supplier_cost=Decimal(80),
        shipping_cost=Decimal(10),
        fees=Decimal(5),
        minimum_profit_rate=Decimal("0.15"),
    )
    assert price == Decimal("111.77")
    assert validate_profit(
        price,
        Decimal(80),
        Decimal(10),
        Decimal(5),
        Decimal("0.15"),
    )
    assert (price - Decimal(95)) / price >= Decimal("0.15")


def test_price_rejects_negative_cost() -> None:
    with pytest.raises(ProfitPolicyError):
        calculate_sell_price(
            Decimal(-1),
            Decimal(0),
            Decimal(0),
            Decimal("0.15"),
        )


@pytest.mark.parametrize("rate", [Decimal("-0.01"), Decimal("0"), Decimal("1"), Decimal("1.5")])
def test_margin_rate_must_be_strictly_between_zero_and_one(rate: Decimal) -> None:
    with pytest.raises(ProfitPolicyError):
        calculate_sell_price(Decimal(10), Decimal(0), Decimal(0), rate)


def test_zero_cost_has_zero_sell_price() -> None:
    assert calculate_sell_price(
        Decimal(0), Decimal(0), Decimal(0), Decimal("0.15")
    ) == Decimal("0.00")


def test_profit_validation_measures_margin_on_sell_price() -> None:
    assert validate_profit(
        Decimal("111.77"),
        Decimal(80),
        Decimal(10),
        Decimal(5),
        Decimal("0.15"),
    )
    assert not validate_profit(
        Decimal("109.25"),
        Decimal(80),
        Decimal(10),
        Decimal(5),
        Decimal("0.15"),
    )
