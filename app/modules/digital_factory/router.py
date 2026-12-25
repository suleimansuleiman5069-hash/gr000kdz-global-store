from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from datetime import datetime

router = APIRouter(prefix="/digital-factory", tags=["digital-factory"])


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


# In-memory store for early phase; migrate to DB models (Product + DigitalAsset) when session wiring is complete.
_DRAFTS: dict[str, dict] = {
    "EDU-BINANCE-101": {
        "sku": "EDU-BINANCE-101",
        "title": "Binance Fundamentals: From Zero to Competent",
        "description": "Original educational guide covering Binance from account setup to basic trading and security. Sources documented, reviewed 2026-12-25. Quality and rights gates passed.",
        "product_type": "course",
        "license_type": "original",
        "quality_passed": True,
        "rights_cleared": True,
        "base_price_minor": 1900,
        "content_preview": "Full modules: account creation, security, funding, spot trading, risk management. See products/EDU-BINANCE-101-guide.md",
        "reviewed_at": "2026-12-25T19:30:00Z",
        "status": "published",
        "publishable": True,
        "published_at": "2026-12-25T19:30:00Z",
    },
    "DIGITAL-CRYPTO-SECURITY-CHECKLIST": {
        "sku": "DIGITAL-CRYPTO-SECURITY-CHECKLIST",
        "title": "Crypto Security Checklist: Protect Your Assets",
        "description": "Original one-page actionable checklist for exchange and wallet security. No internal systems included.",
        "product_type": "guide",
        "license_type": "original",
        "quality_passed": True,
        "rights_cleared": True,
        "base_price_minor": 900,
        "content_preview": "Hardware wallet priority, 2FA, withdrawal whitelist, phishing defense, backup procedures.",
        "reviewed_at": "2026-12-25T19:30:00Z",
        "status": "published",
        "publishable": True,
        "published_at": "2026-12-25T19:30:00Z",
    },
    "DIGITAL-LAUNCH-CHECKLIST-101": {
        "sku": "DIGITAL-LAUNCH-CHECKLIST-101",
        "title": "Global Digital Product Launch Checklist",
        "description": "Original actionable checklist for launching a simple digital product with minimal capital. Quality and rights gates passed. No internal systems.",
        "product_type": "guide",
        "license_type": "original",
        "quality_passed": True,
        "rights_cleared": True,
        "base_price_minor": 900,
        "content_preview": "Validation, content creation, quality gates, delivery setup, payment rules, launch channels. See products/DIGITAL-LAUNCH-CHECKLIST-101.md",
        "reviewed_at": "2026-12-25T19:17:00Z",
        "status": "published",
        "publishable": True,
        "published_at": "2026-12-25T19:17:00Z",
    },
    "DIGITAL-AI-AGENT-REVENUE-CHECKLIST": {
        "sku": "DIGITAL-AI-AGENT-REVENUE-CHECKLIST",
        "title": "AI Agent Revenue Checklist: From Zero to Paid Work",
        "description": "Original practical checklist for building and monetizing AI agents. Covers discovery, packaging, pricing, delivery, and payment rules. Reviewed 2026-12-25. Quality and rights gates passed. No internal systems.",
        "product_type": "guide",
        "license_type": "original",
        "quality_passed": True,
        "rights_cleared": True,
        "base_price_minor": 1200,
        "content_preview": "Opportunity scan, packaging, pricing with net margin, delivery gates, payment verification, scaling rules.",
        "reviewed_at": "2026-12-25T21:20:00Z",
        "status": "published",
        "publishable": True,
        "published_at": "2026-12-25T21:20:00Z",
    },
    "DIGITAL-GLOBAL-MARKET-ENTRY-CHECKLIST": {
        "sku": "DIGITAL-GLOBAL-MARKET-ENTRY-CHECKLIST",
        "title": "Global Market Entry Checklist: From Zero Capital to First Sale",
        "description": "Original checklist for entering a new digital market with zero capital: validation, supplier matching, pricing with net margin, compliance basics, launch channels. Quality and rights gates passed. No internal systems.",
        "product_type": "guide",
        "license_type": "original",
        "quality_passed": True,
        "rights_cleared": True,
        "base_price_minor": 1100,
        "content_preview": "Market selection, competitor scan, supplier scoring (reliability 30%, cost 25%, speed 20%, quality 15%, coverage 10%), net profit pricing, payment rules, first-sale gates.",
        "reviewed_at": "2026-12-25T23:20:00Z",
        "status": "published",
        "publishable": True,
        "published_at": "2026-12-25T23:20:00Z",
    }
}


@router.post("/drafts", status_code=201)
async def create_draft(payload: ProductDraft) -> dict:
    if payload.sku in _DRAFTS:
        raise HTTPException(status_code=409, detail="sku already exists")
    record = payload.model_dump()
    record["status"] = "draft"
    record["publishable"] = False
    record["created_at"] = datetime.utcnow().isoformat() + "Z"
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
        "jwt_signing_key",
        "api_key",
    )
    blob = f"{draft.get('title', '')} {draft.get('description', '')} {draft.get('content_preview', '')}".lower()
    if any(k in blob for k in forbidden_keywords):
        raise HTTPException(status_code=422, detail="internal infrastructure content cannot be sold")
    draft["status"] = "published"
    draft["publishable"] = True
    draft["published_at"] = datetime.utcnow().isoformat() + "Z"
    return draft


@router.get("/drafts")
async def list_drafts() -> dict:
    return {"drafts": list(_DRAFTS.values())}


@router.get("/published")
async def list_published() -> dict:
    published = [d for d in _DRAFTS.values() if d.get("status") == "published"]
    return {"published": published, "count": len(published)}


@router.post("/generate-content-stub/{sku}")
async def generate_content_stub(sku: str) -> dict:
    """Safe stub for content generation. Full AI generation requires separate authorization and quality review."""
    draft = _DRAFTS.get(sku)
    if not draft:
        raise HTTPException(status_code=404, detail="draft not found")
    return {
        "sku": sku,
        "status": "stub_generated",
        "note": "Content generation stub only. Real generation must pass quality + rights gates before publish.",
        "preview": draft.get("content_preview", "No preview"),
    }
