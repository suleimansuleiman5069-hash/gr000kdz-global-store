from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/users", tags=["users"])


class UserCreate(BaseModel):
    external_id: str
    role: str = "customer"


@router.post("", status_code=201)
async def create_user(payload: UserCreate) -> None:
    # User provisioning requires authenticated identity verification and
    # durable role assignment; accepting a caller-supplied role is unsafe.
    raise HTTPException(
        status_code=501,
        detail="User provisioning is disabled until identity verification and authorization are implemented.",
    )
