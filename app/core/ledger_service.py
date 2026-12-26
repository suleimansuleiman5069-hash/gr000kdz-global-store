import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ledger import LedgerLine, balanced_transaction
from app.core.models import AuditEvent, IdempotencyRecord, LedgerEntry

LEDGER_IDEMPOTENCY_SCOPE = "ledger.post"


class LedgerIdempotencyConflict(ValueError):
    pass


def _idempotency_storage_key(key: str) -> str:
    return "ledger:" + hashlib.sha256(key.encode("utf-8")).hexdigest()


def _request_hash(lines: list[LedgerLine], description: str | None) -> str:
    payload = {
        "description": description,
        "lines": [
            {
                "account_code": line.account_code,
                "debit_minor": line.debit_minor,
                "credit_minor": line.credit_minor,
                "currency": line.currency,
            }
            for line in lines
        ],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def post_ledger_transaction(
    session: AsyncSession,
    *,
    idempotency_key: str,
    lines: list[LedgerLine],
    description: str | None = None,
) -> dict[str, Any]:
    transaction_id = balanced_transaction(lines)
    storage_key = _idempotency_storage_key(idempotency_key)
    request_hash = _request_hash(lines, description)
    currency = lines[0].currency
    total_minor = sum(line.debit_minor for line in lines)
    response = {
        "transaction_id": str(transaction_id),
        "status": "posted",
        "currency": currency,
        "total_minor": total_minor,
        "line_count": len(lines),
    }

    async with session.begin():
        inserted = await session.execute(
            pg_insert(IdempotencyRecord)
            .values(
                key=storage_key,
                scope=LEDGER_IDEMPOTENCY_SCOPE,
                request_hash=request_hash,
            )
            .on_conflict_do_nothing(index_elements=[IdempotencyRecord.key])
            .returning(IdempotencyRecord.key)
        )
        claimed_key = inserted.scalar_one_or_none()

        if claimed_key is None:
            existing = await session.scalar(
                select(IdempotencyRecord).where(IdempotencyRecord.key == storage_key)
            )
            if existing is None:
                raise RuntimeError("idempotency record disappeared during conflict resolution")
            if existing.scope != LEDGER_IDEMPOTENCY_SCOPE or existing.request_hash != request_hash:
                raise LedgerIdempotencyConflict(
                    "Idempotency-Key was already used with a different ledger request"
                )
            if existing.response_status != 201 or not existing.response_body:
                raise RuntimeError("idempotent ledger result is incomplete")
            return existing.response_body

        session.add_all(
            [
                LedgerEntry(
                    transaction_id=transaction_id,
                    account_code=line.account_code,
                    debit_minor=line.debit_minor,
                    credit_minor=line.credit_minor,
                    currency=line.currency,
                )
                for line in lines
            ]
        )
        session.add(
            AuditEvent(
                actor_id="admin_api",
                action="ledger.transaction.posted",
                resource_type="ledger_transaction",
                resource_id=str(transaction_id),
                event_metadata={
                    "currency": currency,
                    "total_minor": total_minor,
                    "line_count": len(lines),
                    "description": description,
                    "idempotency_key_sha256": hashlib.sha256(
                        idempotency_key.encode("utf-8")
                    ).hexdigest(),
                },
            )
        )
        await session.flush()
        await session.execute(
            update(IdempotencyRecord)
            .where(IdempotencyRecord.key == storage_key)
            .values(response_status=201, response_body=response)
        )

    return response
