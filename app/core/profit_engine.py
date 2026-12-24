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


def _total_cost(
    supplier_cost: Decimal,
    shipping_cost: Decimal,
    fees: Decimal,
    payment_fee: Decimal = Decimal("0"),
    fx_risk_reserve: Decimal = Decimal("0"),
    refund_risk_reserve: Decimal = Decimal("0"),
    platform_cost: Decimal = Decimal("0"),
) -> Decimal:
    components = (
        supplier_cost,
        shipping_cost,
        fees,
        payment_fee,
        fx_risk_reserve,
        refund_risk_reserve,
        platform_cost,
    )
    if any(component < 0 for component in components):
        raise ProfitPolicyError("cost components cannot be negative")
    return sum(components, Decimal("0"))


def calculate_sell_price(
    supplier_cost: Decimal,
    shipping_cost: Decimal,
    fees: Decimal,
    minimum_profit_rate: Decimal,
    payment_fee: Decimal = Decimal("0"),
    fx_risk_reserve: Decimal = Decimal("0"),
    refund_risk_reserve: Decimal = Decimal("0"),
    platform_cost: Decimal = Decimal("0"),
) -> Decimal:
    total_cost = _total_cost(
        supplier_cost, shipping_cost, fees, payment_fee,
        fx_risk_reserve, refund_risk_reserve, platform_cost,
    )
    sell_price = total_cost + required_profit(total_cost, minimum_profit_rate)
    return sell_price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate_profit(
    sell_price: Decimal,
    supplier_cost: Decimal,
    shipping_cost: Decimal,
    fees: Decimal,
    minimum_profit_rate: Decimal,
    payment_fee: Decimal = Decimal("0"),
    fx_risk_reserve: Decimal = Decimal("0"),
    refund_risk_reserve: Decimal = Decimal("0"),
    platform_cost: Decimal = Decimal("0"),
) -> bool:
    if sell_price < 0:
        raise ProfitPolicyError("sell_price cannot be negative")
    total_cost = _total_cost(
        supplier_cost, shipping_cost, fees, payment_fee,
        fx_risk_reserve, refund_risk_reserve, platform_cost,
    )
    return sell_price - total_cost >= required_profit(total_cost, minimum_profit_rate)
