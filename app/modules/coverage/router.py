from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/coverage", tags=["coverage"])


@router.post("")
async def create_coverage() -> None:
    raise HTTPException(
        status_code=501,
        detail="Supplier coverage persistence is not implemented yet.",
    )
