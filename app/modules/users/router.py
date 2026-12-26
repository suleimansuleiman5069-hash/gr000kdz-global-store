from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/users", tags=["users"])


@router.post("")
async def create_user() -> None:
    raise HTTPException(
        status_code=501,
        detail="Identity persistence and authentication are not implemented yet.",
    )
