from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/suppliers", tags=["suppliers"])


class SupplierCreate(BaseModel):
    supplier_id: str
    name: str
    settlement_terms_documented: bool = False


@router.post("", status_code=201)
async def create_supplier(payload: SupplierCreate) -> None:
    # In-memory supplier records are not durable and must not be represented
    # as production supplier data.
    raise HTTPException(
        status_code=501,
        detail="Supplier management is disabled until durable persistence and audit logging are implemented.",
    )


@router.get("")
async def list_suppliers() -> None:
    raise HTTPException(
        status_code=501,
        detail="Supplier listing is disabled until durable persistence is implemented.",
    )
