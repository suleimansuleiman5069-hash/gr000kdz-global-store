from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.modules.accounting.router import router as accounting_router
from app.modules.analytics.router import router as analytics_router
from app.modules.countries.router import router as countries_router
from app.modules.coverage.router import router as coverage_router
from app.modules.digital_factory.router import router as digital_factory_router
from app.modules.orders.router import router as orders_router
from app.modules.payments.router import router as payments_router
from app.modules.pricing.router import router as pricing_router
from app.modules.products.router import router as products_router
from app.modules.shipping.router import router as shipping_router
from app.modules.suppliers.router import router as suppliers_router
from app.modules.users.router import router as users_router

app = FastAPI(
    title="GR000KdZ Global Marketplace",
    version="0.4.0",
    docs_url="/docs",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ValueError)
async def value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "gr000kdz-global-marketplace", "version": "0.4.0"}


@app.get("/ready")
async def ready() -> dict[str, str]:
    return {"status": "ready", "payments": "disabled", "shipping": "disabled"}


@app.get("/catalog")
async def catalog_root():
    from app.modules.products.router import get_catalog
    return await get_catalog()


for router in (
    users_router,
    products_router,
    suppliers_router,
    countries_router,
    coverage_router,
    pricing_router,
    orders_router,
    payments_router,
    shipping_router,
    accounting_router,
    analytics_router,
    digital_factory_router,
):
    app.include_router(router)
