from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.core.auth import Principal, require_roles

router = APIRouter(prefix="/countries", tags=["countries"])


class CountryCreate(BaseModel):
    code: str
    name: str


@router.post("", status_code=501)
async def create_country(
    payload: CountryCreate,
    _: Annotated[Principal, Depends(require_roles("admin", "operator"))],
) -> None:
    code = payload.code.upper()
    if len(code) != 2:
        raise ValueError("country code must use ISO 3166-1 alpha-2 format")
    raise HTTPException(
        status_code=501,
        detail="Country management is disabled until durable persistence and audit logging are implemented.",
    )
