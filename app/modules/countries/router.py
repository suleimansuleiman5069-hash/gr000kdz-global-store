from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/countries", tags=["countries"])


class CountryCreate(BaseModel):
    code: str
    name: str


@router.post("", status_code=201)
async def create_country(payload: CountryCreate) -> None:
    raise HTTPException(
        status_code=501,
        detail="Country management is disabled until durable persistence and operator authorization are implemented.",
    )
