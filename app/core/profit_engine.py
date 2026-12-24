from decimal import ROUND_HALF_UP, Decimal

MINIMUM_PROFIT_USD = Decimal("2.00")


class ProfitPolicyError(ValueError):
    pass


def required_profit(total_cost: Decimal, minimum_profit_rate: Decimal) -> Decimal:
    if minimum_profit_rate < 0:
        raise ProfitPolicyError("minimum_profit_rate cannot be negative")
    if total_cost < 0:
        raise ProfitPolicyError("total_cost cannot be negative")
    return max(MINIMUM_PROFIT_USD, total_cost * minimum_profit_rate)


def calculate_sell_price(
    supplier_cost: Decimal,
    shipping_cost: Decimal,
    fees: Decimal,
    minimum_profit_rate: Decimal,
) -> Decimal:
    if minimum_profit_rate < 0:
        raise ProfitPolicyError("minimum_profit_rate cannot be negative")
    if supplier_cost < 0 or shipping_cost < 0 or fees < 0:
        raise ProfitPolicyError("cost components cannot be negative")

    total_cost = supplier_cost + shipping_cost + fees
    sell_price = total_cost + required_profit(total_cost, minimum_profit_rate)
    return sell_price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate_profit(
    sell_price: Decimal,
    supplier_cost: Decimal,
    shipping_cost: Decimal,
    fees: Decimal,
    minimum_profit_rate: Decimal,
) -> bool:
    if sell_price < 0:
        raise ProfitPolicyError("sell_price cannot be negative")
    if supplier_cost < 0 or shipping_cost < 0 or fees < 0:
        raise ProfitPolicyError("cost components cannot be negative")

    total_cost = supplier_cost + shipping_cost + fees
    gross_profit = sell_price - total_cost
    return gross_profit >= required_profit(total_cost, minimum_profit_rate)
