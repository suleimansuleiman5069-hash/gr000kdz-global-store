from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/countries", tags=["countries"])


@router.post("")
async def create_country() -> None:
    raise HTTPException(
        status_code=501,
        detail="Country persistence is not implemented yet.",
    )
