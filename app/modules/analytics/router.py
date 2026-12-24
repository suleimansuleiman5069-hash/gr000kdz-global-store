from fastapi import APIRouter

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/health")
async def analytics_health() -> dict[str, str]:
    return {"status": "initialized", "external_analytics": "disabled"}
