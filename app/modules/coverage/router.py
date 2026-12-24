from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.auth import Principal, require_roles

router = APIRouter(prefix="/coverage", tags=["coverage"])


class CoverageCreate(BaseModel):
    supplier_id: str
    country_code: str
    direct_shipment: bool = True


@router.post("", status_code=201)
async def create_coverage(
    payload: CoverageCreate,
    _: Principal = Depends(require_roles("admin", "operator")),
) -> dict[str, str | bool]:
    code = payload.country_code.upper()
    if len(code) != 2:
        raise ValueError("country code must use ISO 3166-1 alpha-2 format")
    return {
        "supplier_id": payload.supplier_id,
        "country_code": code,
        "direct_shipment": payload.direct_shipment,
    }
