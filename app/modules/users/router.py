from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(prefix="/users", tags=["users"])


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_id: str = Field(min_length=1, max_length=128)


@router.post("", status_code=201)
async def create_user(payload: UserCreate) -> dict[str, str]:
    # Public self-registration can only provision a customer identity.
    # Privileged roles must be granted through an authenticated operator workflow.
    return {
        "external_id": payload.external_id,
        "role": "customer",
        "status": "provisioning",
    }
