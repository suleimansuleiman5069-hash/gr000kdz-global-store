from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/countries", tags=["countries"])


class CountryCreate(BaseModel):
    code: str
    name: str


@router.post("", status_code=201)
async def create_country(payload: CountryCreate) -> dict[str, str]:
    code = payload.code.upper()
    if len(code) != 2:
        raise ValueError("country code must use ISO 3166-1 alpha-2 format")
    return {"code": code, "name": payload.name}
