from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import database_is_ready
from app.modules.accounting.router import router as accounting_router
from app.modules.analytics.router import router as analytics_router
from app.modules.countries.router import router as countries_router
from app.modules.coverage.router import router as coverage_router
from app.modules.orders.router import router as orders_router
from app.modules.payments.router import router as payments_router
from app.modules.pricing.router import router as pricing_router
from app.modules.products.router import router as products_router
from app.modules.shipping.router import router as shipping_router
from app.modules.suppliers.router import router as suppliers_router
from app.modules.users.router import router as users_router

app = FastAPI(
    title="GR000KdZ Global Store",
    version="0.1.0",
    docs_url="/docs",
)


@app.exception_handler(ValueError)
async def value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready")
async def readiness() -> JSONResponse:
    try:
        await database_is_ready()
    except (SQLAlchemyError, OSError):
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database": "unavailable"},
        )
    return JSONResponse(
        status_code=200,
        content={"status": "ready", "database": "connected"},
    )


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
):
    app.include_router(router)
