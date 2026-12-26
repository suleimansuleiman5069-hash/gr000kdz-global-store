from decimal import ROUND_UP, Decimal


class ProfitPolicyError(ValueError):
    pass


def _validate_margin_rate(minimum_profit_rate: Decimal) -> None:
    if minimum_profit_rate <= 0 or minimum_profit_rate >= 1:
        raise ProfitPolicyError("minimum_profit_rate must be in the range (0, 1)")


def _validate_costs(
    supplier_cost: Decimal, shipping_cost: Decimal, fees: Decimal
) -> None:
    if supplier_cost < 0 or shipping_cost < 0 or fees < 0:
        raise ProfitPolicyError("cost components cannot be negative")


def calculate_sell_price(
    supplier_cost: Decimal,
    shipping_cost: Decimal,
    fees: Decimal,
    minimum_profit_rate: Decimal,
) -> Decimal:
    """Calculate an all-in sell price that meets the target gross margin.

    Margin is gross profit divided by sell price, not markup divided by cost.
    Rounding is upward to the next cent so rounding cannot undercut the floor.
    """
    _validate_margin_rate(minimum_profit_rate)
    _validate_costs(supplier_cost, shipping_cost, fees)

    total_cost = supplier_cost + shipping_cost + fees
    if total_cost == 0:
        return Decimal("0.00")
    sell_price = total_cost / (Decimal(1) - minimum_profit_rate)
    return sell_price.quantize(Decimal("0.01"), rounding=ROUND_UP)


def validate_profit(
    sell_price: Decimal,
    supplier_cost: Decimal,
    shipping_cost: Decimal,
    fees: Decimal,
    minimum_profit_rate: Decimal,
) -> bool:
    _validate_margin_rate(minimum_profit_rate)
    _validate_costs(supplier_cost, shipping_cost, fees)
    if sell_price < 0:
        raise ProfitPolicyError("sell_price cannot be negative")

    total_cost = supplier_cost + shipping_cost + fees
    if sell_price == 0:
        return total_cost == 0 and minimum_profit_rate == 0
    gross_profit = sell_price - total_cost
    return gross_profit / sell_price >= minimum_profit_rate
