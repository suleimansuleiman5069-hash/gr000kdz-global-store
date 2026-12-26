from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.ledger import (
    MAX_LEDGER_MINOR,
    LedgerBalanceError,
    LedgerLine,
    balanced_transaction,
)
from app.core.ledger_service import (
    LedgerAccountNotFound,
    LedgerIdempotencyConflict,
    post_ledger_transaction,
)
from app.core.models import AuditEvent, LedgerAccount, LedgerEntry, LedgerTransaction
from app.core.security import require_admin

router = APIRouter(
    prefix="/accounting",
    tags=["accounting"],
    dependencies=[Depends(require_admin)],
)


class LedgerLineInput(BaseModel):
    account_code: str = Field(
        min_length=2,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9:_-]{1,63}$",
    )
    debit_minor: int = Field(default=0, ge=0, le=MAX_LEDGER_MINOR, strict=True)
    credit_minor: int = Field(default=0, ge=0, le=MAX_LEDGER_MINOR, strict=True)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")

    @model_validator(mode="after")
    def validate_one_sided_amount(self):
        if (self.debit_minor > 0) == (self.credit_minor > 0):
            raise ValueError("Each ledger line must contain exactly one positive debit or credit.")
        return self


class LedgerAccountInput(BaseModel):
    account_code: str = Field(
        min_length=2,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9:_-]{1,63}$",
    )
    account_name: str = Field(min_length=2, max_length=128)
    account_type: Literal["asset", "liability", "equity", "revenue", "expense"]
    normal_balance: Literal["debit", "credit"]

    @field_validator("account_name")
    @classmethod
    def normalize_account_name(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 2:
            raise ValueError("Account name must contain at least two non-space characters.")
        return normalized


class LedgerRequest(BaseModel):
    lines: list[LedgerLineInput] = Field(min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=255)


def _domain_lines(payload: LedgerRequest) -> list[LedgerLine]:
    return [
        LedgerLine(
            account_code=line.account_code,
            debit_minor=line.debit_minor,
            credit_minor=line.credit_minor,
            currency=line.currency,
        )
        for line in payload.lines
    ]


@router.post("/ledger/accounts", status_code=201)
async def create_ledger_account(
    payload: LedgerAccountInput,
    session: AsyncSession = Depends(get_session),
) -> dict:
    async with session.begin():
        inserted = await session.execute(
            pg_insert(LedgerAccount)
            .values(
                account_code=payload.account_code,
                account_name=payload.account_name,
                account_type=payload.account_type,
                normal_balance=payload.normal_balance,
            )
            .on_conflict_do_nothing(index_elements=[LedgerAccount.account_code])
            .returning(LedgerAccount.account_code)
        )
        created_code = inserted.scalar_one_or_none()
        if created_code is None:
            existing = await session.get(LedgerAccount, payload.account_code)
            if existing is None:
                raise HTTPException(status_code=503, detail="Ledger account registration could not be verified")
            if (
                existing.account_name != payload.account_name
                or existing.account_type != payload.account_type
                or existing.normal_balance != payload.normal_balance
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Account code already exists with different account details",
                )
        else:
            session.add(
                AuditEvent(
                    actor_id="admin_api",
                    action="ledger.account.created",
                    resource_type="ledger_account",
                    resource_id=payload.account_code,
                    event_metadata={
                        "account_name": payload.account_name,
                        "account_type": payload.account_type,
                        "normal_balance": payload.normal_balance,
                    },
                )
            )

    return {
        "account_code": payload.account_code,
        "account_name": payload.account_name,
        "account_type": payload.account_type,
        "normal_balance": payload.normal_balance,
        "status": "registered",
    }


@router.get("/ledger/accounts")
async def list_ledger_accounts(
    session: AsyncSession = Depends(get_session),
) -> dict:
    result = await session.scalars(
        select(LedgerAccount).order_by(LedgerAccount.account_code.asc())
    )
    return {
        "accounts": [
            {
                "account_code": account.account_code,
                "account_name": account.account_name,
                "account_type": account.account_type,
                "normal_balance": account.normal_balance,
            }
            for account in result.all()
        ]
    }


@router.post("/ledger/validate")
async def validate_ledger(
    payload: LedgerRequest,
    session: AsyncSession = Depends(get_session),
) -> dict[str, str | int]:
    try:
        lines = _domain_lines(payload)
        balanced_transaction(lines)
    except LedgerBalanceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    requested_accounts = {line.account_code for line in lines}
    existing_accounts = set(
        await session.scalars(
            select(LedgerAccount.account_code).where(
                LedgerAccount.account_code.in_(requested_accounts)
            )
        )
    )
    missing_accounts = requested_accounts - existing_accounts
    if missing_accounts:
        raise HTTPException(
            status_code=422,
            detail="Unknown ledger account codes: " + ", ".join(sorted(missing_accounts)),
        )

    return {
        "status": "validated_not_posted",
        "currency": lines[0].currency,
        "total_minor": sum(line.debit_minor for line in lines),
    }


@router.post("/ledger/transactions", status_code=201)
async def create_ledger_transaction(
    payload: LedgerRequest,
    idempotency_key: str = Header(
        ..., alias="Idempotency-Key", min_length=16, max_length=255
    ),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return await post_ledger_transaction(
            session,
            idempotency_key=idempotency_key,
            lines=_domain_lines(payload),
            description=payload.description,
        )
    except LedgerBalanceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LedgerIdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LedgerAccountNotFound as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/ledger/transactions/{transaction_id}")
async def get_ledger_transaction(
    transaction_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> dict:
    header = await session.get(LedgerTransaction, transaction_id)
    if header is None:
        raise HTTPException(status_code=404, detail="Ledger transaction not found")

    result = await session.scalars(
        select(LedgerEntry)
        .where(LedgerEntry.transaction_id == transaction_id)
        .order_by(LedgerEntry.created_at.asc(), LedgerEntry.id.asc())
    )
    entries = result.all()
    debit_total = sum(entry.debit_minor for entry in entries)
    credit_total = sum(entry.credit_minor for entry in entries)
    if (
        len(entries) < 2
        or debit_total != credit_total
        or debit_total != header.total_minor
        or debit_total <= 0
        or {entry.currency for entry in entries} != {header.currency}
    ):
        raise HTTPException(status_code=500, detail="Stored ledger transaction failed integrity checks")

    return {
        "transaction_id": str(transaction_id),
        "status": "posted",
        "description": header.description,
        "currency": header.currency,
        "total_minor": debit_total,
        "created_at": header.created_at.isoformat() if header.created_at else None,
        "entries": [
            {
                "account_code": entry.account_code,
                "debit_minor": entry.debit_minor,
                "credit_minor": entry.credit_minor,
                "currency": entry.currency,
            }
            for entry in entries
        ],
    }
