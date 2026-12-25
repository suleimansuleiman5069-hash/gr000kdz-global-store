from decimal import ROUND_HALF_UP, Decimal


class ProfitPolicyError(ValueError):
    pass


def _validate_inputs(
    supplier_cost: Decimal,
    shipping_cost: Decimal,
    fees: Decimal,
    minimum_profit_rate: Decimal,
) -> None:
    if minimum_profit_rate < 0:
        raise ProfitPolicyError("minimum_profit_rate cannot be negative")
    if supplier_cost < 0 or shipping_cost < 0 or fees < 0:
        raise ProfitPolicyError("cost components cannot be negative")


def calculate_sell_price(
    supplier_cost: Decimal,
    shipping_cost: Decimal,
    fees: Decimal,
    minimum_profit_rate: Decimal,
) -> Decimal:
    _validate_inputs(supplier_cost, shipping_cost, fees, minimum_profit_rate)
    total_cost = supplier_cost + shipping_cost + fees
    sell_price = total_cost * (Decimal(1) + minimum_profit_rate)
    return sell_price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate_profit(
    sell_price: Decimal,
    supplier_cost: Decimal,
    shipping_cost: Decimal,
    fees: Decimal,
    minimum_profit_rate: Decimal,
) -> bool:
    _validate_inputs(supplier_cost, shipping_cost, fees, minimum_profit_rate)
    if sell_price < 0:
        raise ProfitPolicyError("sell_price cannot be negative")

    total_cost = supplier_cost + shipping_cost + fees
    gross_profit = sell_price - total_cost
    if total_cost == 0:
        return gross_profit >= 0
    return gross_profit / total_cost >= minimum_profit_rate
