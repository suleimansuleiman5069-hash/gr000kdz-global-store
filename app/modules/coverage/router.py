from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.core.auth import Principal, require_roles

router = APIRouter(prefix="/coverage", tags=["coverage"])


class CoverageCreate(BaseModel):
    supplier_id: str
    country_code: str
    direct_shipment: bool = True


@router.post("", status_code=501)
async def create_coverage(
    payload: CoverageCreate,
    _: Annotated[Principal, Depends(require_roles("admin", "operator"))],
) -> None:
    code = payload.country_code.upper()
    if len(code) != 2:
        raise ValueError("country code must use ISO 3166-1 alpha-2 format")
    raise HTTPException(
        status_code=501,
        detail="Supplier coverage management is disabled until durable persistence and supplier verification are implemented.",
    )
