from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/suppliers", tags=["suppliers"])

_SUPPLIERS: dict[str, dict[str, str]] = {}


class SupplierCreate(BaseModel):
    supplier_id: str
    name: str
    settlement_terms_documented: bool = False


@router.post("", status_code=201)
async def create_supplier(payload: SupplierCreate) -> dict[str, str]:
    if len(_SUPPLIERS) >= 5 and payload.supplier_id not in _SUPPLIERS:
        raise HTTPException(status_code=409, detail="initial supplier limit is five")
    if not payload.settlement_terms_documented:
        raise HTTPException(status_code=422, detail="settlement terms must be documented")
    _SUPPLIERS[payload.supplier_id] = {
        "supplier_id": payload.supplier_id,
        "name": payload.name,
        "settlement_model": "post_sale",
    }
    return _SUPPLIERS[payload.supplier_id]


@router.get("")
async def list_suppliers() -> dict[str, list[dict[str, str]]]:
    return {"suppliers": list(_SUPPLIERS.values())}
