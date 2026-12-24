from decimal import Decimal

from app.core.profit_engine import calculate_sell_price, validate_profit


def test_dynamic_price_enforces_minimum_profit() -> None:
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


def test_price_rejects_negative_cost() -> None:
    try:
        calculate_sell_price(
            Decimal(-1),
            Decimal(0),
            Decimal(0),
            Decimal("0.15"),
        )
    except ValueError:
        return
    raise AssertionError("negative cost should be rejected")
