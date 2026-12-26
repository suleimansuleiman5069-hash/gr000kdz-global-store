from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.models import DigitalAsset, Product
from app.core.security import require_admin

router = APIRouter(
    prefix="/digital-factory",
    tags=["digital-factory"],
    dependencies=[Depends(require_admin)],
)


class ProductDraft(BaseModel):
    sku: str = Field(min_length=3, max_length=64)
    title: str = Field(min_length=3, max_length=255)
    description: str = ""
    product_type: str = Field(pattern="^(digital|course|script|guide)$")
    license_type: str = Field(default="original", pattern="^(original|commercially_licensed)$")
    quality_passed: bool = False
    rights_cleared: bool = False
    base_price_minor: int = Field(ge=0, default=0)
    content_preview: str = ""
    reviewed_at: str | None = None


_FORBIDDEN_KEYWORDS = (
    "internal", "admin-tool", "supplier-secret", "ledger-key", "webhook-secret",
    "database_url", "service_role", "jwt_signing_key", "api_key",
)


def _asset_view(product: Product, asset: DigitalAsset | None) -> dict:
    metadata = product.product_metadata or {}
    return {
        "sku": product.sku,
        "title": product.title,
        "description": product.description or "",
        "product_type": "guide" if metadata.get("display_type") == "guide" else product.product_type,
        "license_type": asset.license_type if asset else metadata.get("license_type", "original"),
        "quality_passed": asset.quality_passed if asset else False,
        "rights_cleared": asset.rights_cleared if asset else False,
        "base_price_minor": product.base_price_minor,
        "content_preview": metadata.get("content_preview", ""),
        "reviewed_at": metadata.get("reviewed_at"),
        "status": product.status,
        "publishable": bool(asset and asset.quality_passed and asset.rights_cleared),
    }


@router.post("/drafts", status_code=201)
async def create_draft(
    payload: ProductDraft, session: AsyncSession = Depends(get_session)
) -> dict:
    existing = await session.scalar(select(Product).where(Product.sku == payload.sku))
    if existing:
        raise HTTPException(status_code=409, detail="SKU already exists")
    metadata = {
        "license_type": payload.license_type,
        "content_preview": payload.content_preview,
        "reviewed_at": payload.reviewed_at,
        "display_type": payload.product_type,
    }
    product = Product(
        sku=payload.sku,
        title=payload.title,
        description=payload.description,
        product_type="digital" if payload.product_type == "guide" else payload.product_type,
        status="draft",
        base_price_minor=payload.base_price_minor,
        currency="USD",
        product_metadata=metadata,
    )
    session.add(product)
    await session.flush()
    session.add(
        DigitalAsset(
            product_id=product.id,
            title=payload.title,
            asset_type=payload.product_type,
            license_type=payload.license_type,
            quality_passed=payload.quality_passed,
            rights_cleared=payload.rights_cleared,
        )
    )
    await session.commit()
    return {"draft": _asset_view(product, await session.scalar(
        select(DigitalAsset).where(DigitalAsset.product_id == product.id)
    ))}


@router.post("/drafts/{sku}/publish")
async def publish_draft(sku: str, session: AsyncSession = Depends(get_session)) -> dict:
    product = await session.scalar(select(Product).where(Product.sku == sku))
    if product is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    asset = await session.scalar(select(DigitalAsset).where(DigitalAsset.product_id == product.id))
    if asset is None or not asset.quality_passed or not asset.rights_cleared:
        raise HTTPException(
            status_code=422,
            detail="Quality and commercial-rights gates must pass before publishing",
        )
    metadata = product.product_metadata or {}
    searchable = " ".join(
        [product.title, product.description or "", str(metadata.get("content_preview", ""))]
    ).lower()
    if any(keyword in searchable for keyword in _FORBIDDEN_KEYWORDS):
        raise HTTPException(status_code=422, detail="Internal infrastructure content cannot be sold")
    product.status = "published"
    await session.commit()
    await session.refresh(product)
    return {"published": _asset_view(product, asset)}


@router.get("/drafts")
async def list_drafts(session: AsyncSession = Depends(get_session)) -> dict:
    result = await session.execute(
        select(Product, DigitalAsset)
        .outerjoin(DigitalAsset, DigitalAsset.product_id == Product.id)
        .where(Product.status.in_(["draft", "review"]))
        .order_by(Product.created_at.desc())
    )
    drafts = [_asset_view(product, asset) for product, asset in result.all()]
    return {"drafts": drafts, "count": len(drafts)}


@router.get("/published")
async def list_published(session: AsyncSession = Depends(get_session)) -> dict:
    result = await session.execute(
        select(Product, DigitalAsset)
        .outerjoin(DigitalAsset, DigitalAsset.product_id == Product.id)
        .where(Product.status == "published")
        .order_by(Product.title.asc())
    )
    published = [_asset_view(product, asset) for product, asset in result.all()]
    return {"published": published, "count": len(published)}


@router.post("/generate-content-stub/{sku}")
async def generate_content_stub(sku: str, session: AsyncSession = Depends(get_session)) -> dict:
    product = await session.scalar(select(Product).where(Product.sku == sku))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return {
        "sku": sku,
        "status": "stub_generated",
        "note": "Content generation stub only; quality and rights review remain mandatory.",
        "preview": (product.product_metadata or {}).get("content_preview", ""),
    }
