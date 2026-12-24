from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/coverage", tags=["coverage"])


class CoverageCreate(BaseModel):
    supplier_id: str
    country_code: str
    direct_shipment: bool = True


@router.post("", status_code=201)
async def create_coverage(payload: CoverageCreate) -> None:
    raise HTTPException(
        status_code=501,
        detail="Supplier coverage management is disabled until durable persistence and supplier verification are implemented.",
    )
