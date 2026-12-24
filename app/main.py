from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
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
    """Liveness probe: confirms the API process can serve requests."""
    return {"status": "ok"}


@app.get("/health/ready")
async def readiness(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, str]:
    """Readiness probe: confirms the database dependency is reachable."""
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return {"status": "ready"}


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
