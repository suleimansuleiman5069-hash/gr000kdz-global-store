from decimal import Decimal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.core.profit_engine import calculate_sell_price, validate_profit

router = APIRouter(prefix="/pricing", tags=["pricing"])


class PriceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str = "USD"
    supplier_cost: Decimal = Field(ge=0)
    shipping_cost: Decimal = Field(ge=0)
    fees: Decimal = Field(default=Decimal("0"), ge=0)
    payment_fee: Decimal = Field(default=Decimal("0"), ge=0)
    fx_risk_reserve: Decimal = Field(default=Decimal("0"), ge=0)
    refund_risk_reserve: Decimal = Field(default=Decimal("0"), ge=0)
    platform_cost: Decimal = Field(default=Decimal("0"), ge=0)
    minimum_profit_rate: Decimal = Field(default=Decimal("0.15"), ge=0)


@router.post("/calculate")
async def calculate_price(payload: PriceRequest) -> dict[str, str | bool]:
    if payload.currency != "USD":
        raise HTTPException(
            status_code=422,
            detail="Pricing inputs must be normalized to USD using a verified FX rate.",
        )
    costs = (
        payload.supplier_cost,
        payload.shipping_cost,
        payload.fees,
        payload.payment_fee,
        payload.fx_risk_reserve,
        payload.refund_risk_reserve,
        payload.platform_cost,
    )
    sell_price = calculate_sell_price(
        payload.supplier_cost,
        payload.shipping_cost,
        payload.fees,
        payload.minimum_profit_rate,
        payload.payment_fee,
        payload.fx_risk_reserve,
        payload.refund_risk_reserve,
        payload.platform_cost,
    )
    return {
        "currency": "USD",
        "sell_price": str(sell_price),
        "minimum_profit_enforced": True,
        "profit_valid": str(
            validate_profit(
                sell_price,
                payload.supplier_cost,
                payload.shipping_cost,
                payload.fees,
                payload.minimum_profit_rate,
                payload.payment_fee,
                payload.fx_risk_reserve,
                payload.refund_risk_reserve,
                payload.platform_cost,
            )
        ),
        "total_cost_usd": str(sum(costs, Decimal("0"))),
    }
