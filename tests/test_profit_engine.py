from decimal import Decimal

import pytest

from app.core.profit_engine import (
    MINIMUM_PROFIT_USD,
    ProfitPolicyError,
    calculate_sell_price,
    validate_profit,
)


def test_dynamic_price_enforces_percentage_profit_floor() -> None:
    price = calculate_sell_price(
        supplier_cost=Decimal(80),
        shipping_cost=Decimal(10),
        fees=Decimal(5),
        minimum_profit_rate=Decimal("0.15"),
    )
    assert price == Decimal("109.25")
    assert validate_profit(
        price,
        Decimal(80),
        Decimal(10),
        Decimal(5),
        Decimal("0.15"),
    )


def test_dynamic_price_enforces_two_usd_absolute_profit_floor() -> None:
    price = calculate_sell_price(
        supplier_cost=Decimal("1.00"),
        shipping_cost=Decimal("0.25"),
        fees=Decimal("0.25"),
        minimum_profit_rate=Decimal("0.01"),
    )
    assert price == Decimal("3.50")
    assert price - Decimal("1.50") == MINIMUM_PROFIT_USD
    assert validate_profit(
        price,
        Decimal("1.00"),
        Decimal("0.25"),
        Decimal("0.25"),
        Decimal("0.01"),
    )


def test_price_validation_rejects_price_below_absolute_floor() -> None:
    assert not validate_profit(
        Decimal("3.49"),
        Decimal("1.00"),
        Decimal("0.25"),
        Decimal("0.25"),
        Decimal("0.01"),
    )


def test_price_rejects_negative_cost() -> None:
    with pytest.raises(ProfitPolicyError):
        calculate_sell_price(
            Decimal(-1),
            Decimal(0),
            Decimal(0),
            Decimal("0.15"),
        )
