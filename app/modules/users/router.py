from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.core.auth import Principal, get_current_principal

router = APIRouter(prefix="/users", tags=["users"])


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_id: str = Field(min_length=1, max_length=128)


@router.post("", status_code=201)
async def create_user(
    payload: UserCreate,
    principal: Principal = Depends(get_current_principal),
) -> dict[str, str]:
    if payload.external_id != principal.subject:
        raise HTTPException(status_code=403, detail="Users may only provision their own identity")
    return {
        "external_id": principal.subject,
        "role": "customer",
        "status": "provisioning",
    }
