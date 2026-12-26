from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.profit_engine import calculate_sell_price, validate_profit

router = APIRouter(prefix="/pricing", tags=["pricing"])


class PriceRequest(BaseModel):
    supplier_cost: Decimal = Field(ge=0)
    shipping_cost: Decimal = Field(ge=0)
    fees: Decimal = Field(ge=0)
    minimum_profit_rate: Decimal = Field(default=Decimal(str(settings.minimum_profit_rate)), ge=0, lt=1)


@router.post("/calculate")
async def calculate_price(payload: PriceRequest) -> dict[str, str | bool]:
    sell_price = calculate_sell_price(
        payload.supplier_cost,
        payload.shipping_cost,
        payload.fees,
        payload.minimum_profit_rate,
    )
    return {
        "sell_price": str(sell_price),
        "minimum_profit_rate": str(payload.minimum_profit_rate),
        "profit_measure": "gross_margin_on_sell_price",
        "minimum_profit_enforced": True,
        "profit_valid": validate_profit(
            sell_price,
            payload.supplier_cost,
            payload.shipping_cost,
            payload.fees,
            payload.minimum_profit_rate,
        ),
    }
