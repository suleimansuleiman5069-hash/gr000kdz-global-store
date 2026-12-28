from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import database_is_ready, database_schema_is_ready, get_session
from app.modules.accounting.router import router as accounting_router
from app.modules.admin.router import router as admin_telegram_router
from app.modules.analytics.router import router as analytics_router
from app.modules.countries.router import router as countries_router
from app.modules.coverage.router import router as coverage_router
from app.modules.digital_delivery.router import router as digital_delivery_router
from app.modules.digital_factory.router import router as digital_factory_router
from app.modules.loyalty.router import router as loyalty_router
from app.modules.orders.router import router as orders_router
from app.modules.payments.router import router as payments_router
from app.modules.pricing.router import router as pricing_router
from app.modules.products.router import router as products_router
from app.modules.shipping.router import router as shipping_router
from app.modules.telegram.router import router as telegram_router
from app.modules.users.router import router as users_router

APP_VERSION = "0.7.0"

app = FastAPI(
    title="GR000KdZ Global Marketplace", version=APP_VERSION,
    docs_url="/docs" if settings.app_env != "production" else None, redoc_url=None,
)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Content-Type", "X-Admin-Key", "Idempotency-Key", "x-nowpayments-sig", "X-Telegram-Bot-Api-Secret-Token"],
)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "gr000kdz-global-marketplace", "version": APP_VERSION}


@app.get("/ready")
async def ready() -> dict[str, str | bool]:
    if not await database_is_ready():
        raise HTTPException(status_code=503, detail="Database is not reachable")
    if not await database_schema_is_ready():
        raise HTTPException(status_code=503, detail="Production database schema or digital assets are not ready")
    return {
        "status": "ready",
        "database": "connected",
        "payments": "ready" if settings.payments_ready else "disabled",
        "shipping": "disabled",
        "supplier_dispatch": "paused",
        "digital_delivery": "enabled" if settings.digital_delivery_enabled else "disabled",
        "version": APP_VERSION,
    }


@app.get("/catalog")
async def catalog_root(
    destination_country: str | None = Query(default=None, min_length=2, max_length=2, pattern="^[A-Za-z]{2}$"),
    session: AsyncSession = Depends(get_session),
):
    from app.modules.products.router import get_catalog
    return await get_catalog(destination_country=destination_country, session=session)


for router in (
    users_router, products_router, countries_router, coverage_router,
    pricing_router, orders_router, payments_router, shipping_router, accounting_router, loyalty_router, telegram_router, digital_delivery_router,
    analytics_router, digital_factory_router, admin_telegram_router,
):
    app.include_router(router)
