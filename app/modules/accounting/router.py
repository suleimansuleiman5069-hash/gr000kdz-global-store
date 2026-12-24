from fastapi import APIRouter
from pydantic import BaseModel

from app.core.ledger import LedgerLine, balanced_transaction

router = APIRouter(prefix="/accounting", tags=["accounting"])


class LedgerRequest(BaseModel):
    lines: list[LedgerLine]


@router.post("/ledger/validate")
async def validate_ledger(payload: LedgerRequest) -> dict[str, str]:
    transaction_id = balanced_transaction(payload.lines)
    return {"transaction_id": str(transaction_id), "status": "balanced"}
