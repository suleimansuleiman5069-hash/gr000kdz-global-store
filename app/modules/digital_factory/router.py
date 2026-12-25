from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/digital-factory", tags=["digital-factory"])


class ProductDraft(BaseModel):
    sku: str = Field(min_length=3, max_length=64)
    title: str = Field(min_length=3, max_length=255)
    description: str = ""
    product_type: str = Field(pattern="^(digital|course|script)$")
    license_type: str = Field(default="original", pattern="^(original|commercially_licensed)$")
    quality_passed: bool = False
    rights_cleared: bool = False
    base_price_minor: int = Field(ge=0, default=0)


# In-memory store for early phase; migrate to DB models (Product + DigitalAsset) when session wiring is complete.
_DRAFTS: dict[str, dict] = {}


@router.post("/drafts", status_code=201)
async def create_draft(payload: ProductDraft) -> dict:
    if payload.sku in _DRAFTS:
        raise HTTPException(status_code=409, detail="sku already exists")
    record = payload.model_dump()
    record["status"] = "draft"
    record["publishable"] = False
    _DRAFTS[payload.sku] = record
    return record


@router.post("/drafts/{sku}/publish")
async def publish_draft(sku: str) -> dict:
    draft = _DRAFTS.get(sku)
    if not draft:
        raise HTTPException(status_code=404, detail="draft not found")
    if not draft.get("quality_passed") or not draft.get("rights_cleared"):
        raise HTTPException(
            status_code=422,
            detail="quality_passed and rights_cleared required before publish",
        )
    # Hard gate: never publish internal company infrastructure as products.
    forbidden_keywords = (
        "internal",
        "admin-tool",
        "supplier-secret",
        "ledger-key",
        "webhook-secret",
        "database_url",
        "service_role",
    )
    blob = f"{draft.get('title', '')} {draft.get('description', '')}".lower()
    if any(k in blob for k in forbidden_keywords):
        raise HTTPException(status_code=422, detail="internal infrastructure content cannot be sold")
    draft["status"] = "published"
    draft["publishable"] = True
    return draft


@router.get("/drafts")
async def list_drafts() -> dict:
    return {"drafts": list(_DRAFTS.values())}


@router.get("/published")
async def list_published() -> dict:
    published = [d for d in _DRAFTS.values() if d.get("status") == "published"]
    return {"published": published, "count": len(published)}
