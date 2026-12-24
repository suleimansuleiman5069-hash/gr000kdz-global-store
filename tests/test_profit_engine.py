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
        price, Decimal(80), Decimal(10), Decimal(5), Decimal("0.15")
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
        price, Decimal("1.00"), Decimal("0.25"), Decimal("0.25"), Decimal("0.01")
    )


def test_price_validation_rejects_price_below_absolute_floor() -> None:
    assert not validate_profit(
        Decimal("3.49"),
        Decimal("1.00"),
        Decimal("0.25"),
        Decimal("0.25"),
        Decimal("0.01"),
    )


def test_price_includes_all_cost_reserves_before_profit() -> None:
    price = calculate_sell_price(
        supplier_cost=Decimal("50"),
        shipping_cost=Decimal("5"),
        fees=Decimal("1"),
        minimum_profit_rate=Decimal("0.10"),
        payment_fee=Decimal("2"),
        fx_risk_reserve=Decimal("1"),
        refund_risk_reserve=Decimal("0.50"),
        platform_cost=Decimal("0.50"),
    )
    assert price == Decimal("66.00")
    assert validate_profit(
        price, Decimal("50"), Decimal("5"), Decimal("1"), Decimal("0.10"),
        Decimal("2"), Decimal("1"), Decimal("0.50"), Decimal("0.50"),
    )


def test_price_rejects_negative_cost() -> None:
    with pytest.raises(ProfitPolicyError):
        calculate_sell_price(
            Decimal(-1), Decimal(0), Decimal(0), Decimal("0.15")
        )


def test_price_validation_rejects_negative_payment_fee() -> None:
    with pytest.raises(ProfitPolicyError):
        calculate_sell_price(
            Decimal(1), Decimal(1), Decimal(0), Decimal("0.15"),
            payment_fee=Decimal("-0.01"),
        )
