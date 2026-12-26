from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.models import Supplier
from app.core.security import require_admin

router = APIRouter(prefix="/suppliers", tags=["suppliers"], dependencies=[Depends(require_admin)])


class SupplierCreate(BaseModel):
    supplier_code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=255)
    settlement_terms_documented: bool = False


@router.post("", status_code=201)
async def create_supplier(payload: SupplierCreate, session: AsyncSession = Depends(get_session)) -> dict:
    if not payload.settlement_terms_documented:
        raise HTTPException(status_code=422, detail="Settlement terms must be documented")
    existing = await session.scalar(select(Supplier).where(Supplier.supplier_code == payload.supplier_code))
    if existing:
        raise HTTPException(status_code=409, detail="Supplier code already exists")
    supplier = Supplier(
        supplier_code=payload.supplier_code, name=payload.name,
        settlement_model="post_sale", settlement_terms_documented=True, active=False,
    )
    session.add(supplier)
    await session.commit()
    await session.refresh(supplier)
    return {
        "id": str(supplier.id), "supplier_code": supplier.supplier_code,
        "active": supplier.active,
        "settlement_terms_documented": supplier.settlement_terms_documented,
    }


@router.get("")
async def list_suppliers(session: AsyncSession = Depends(get_session)) -> dict:
    result = await session.scalars(select(Supplier).order_by(Supplier.name.asc()))
    return {"suppliers": [
        {"id": str(s.id), "supplier_code": s.supplier_code, "name": s.name,
         "active": s.active, "settlement_terms_documented": s.settlement_terms_documented}
        for s in result.all()
    ]}
