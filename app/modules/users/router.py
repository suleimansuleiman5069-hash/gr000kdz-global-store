from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/users", tags=["users"])


class UserCreate(BaseModel):
    external_id: str
    role: str = "customer"


@router.post("", status_code=201)
async def create_user(payload: UserCreate) -> dict[str, str]:
    if payload.role not in {"customer", "supplier", "operator", "auditor"}:
        raise ValueError("unsupported role")
    return {"external_id": payload.external_id, "role": payload.role, "status": "provisioning"}
