from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.auth import Principal, require_roles

router = APIRouter(prefix="/countries", tags=["countries"])


class CountryCreate(BaseModel):
    code: str
    name: str


@router.post("", status_code=201)
async def create_country(
    payload: CountryCreate,
    _: Principal = Depends(require_roles("admin", "operator")),
) -> dict[str, str]:
    code = payload.code.upper()
    if len(code) != 2:
        raise ValueError("country code must use ISO 3166-1 alpha-2 format")
    return {"code": code, "name": payload.name}
