from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.core.auth import Principal, require_roles

router = APIRouter(prefix="/orders", tags=["orders"])


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=16, max_length=255)
    product_sku: str = Field(min_length=1, max_length=100)
    destination_country: str = Field(min_length=2, max_length=2)


@router.post("", status_code=501)
async def create_order(
    payload: OrderCreate,
    principal: Annotated[Principal, Depends(require_roles("customer"))],
) -> None:
    if len(payload.destination_country) != 2:
        raise ValueError("destination_country must use ISO 3166-1 alpha-2 format")
    raise HTTPException(
        status_code=501,
        detail="Order creation is disabled until durable idempotency, verified payment state, and supplier-fulfillment gating are implemented.",
    )
