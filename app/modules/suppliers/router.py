from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.core.auth import Principal, require_roles

router = APIRouter(prefix="/suppliers", tags=["suppliers"])


class SupplierCreate(BaseModel):
    supplier_id: str
    name: str
    settlement_terms_documented: bool = False


@router.post("", status_code=501)
async def create_supplier(
    payload: SupplierCreate,
    _: Annotated[Principal, Depends(require_roles("admin", "operator"))],
) -> None:
    raise HTTPException(
        status_code=501,
        detail="Supplier management is disabled until durable persistence, verification, and audit logging are implemented.",
    )


@router.get("", status_code=501)
async def list_suppliers(
    _: Annotated[Principal, Depends(require_roles("admin", "operator", "auditor"))],
) -> None:
    raise HTTPException(
        status_code=501,
        detail="Supplier listing is disabled until durable persistence is implemented.",
    )
