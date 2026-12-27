import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ledger import LedgerLine, balanced_transaction
from app.core.models import AuditEvent, LedgerAccount, LedgerEntry, LedgerTransaction


class LedgerIdempotencyConflict(ValueError):
    pass


class LedgerAccountNotFound(ValueError):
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


def _transaction_view(
    transaction_id: uuid.UUID,
    currency: str,
    total_minor: int,
    line_count: int,
) -> dict[str, Any]:
    return {
        "transaction_id": str(transaction_id),
        "status": "posted",
        "currency": currency,
        "total_minor": total_minor,
        "line_count": line_count,
    }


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

    transaction_context = session.begin_nested() if session.in_transaction() else session.begin()
    async with transaction_context:
        inserted = await session.execute(
            pg_insert(LedgerTransaction)
            .values(
                id=transaction_id,
                idempotency_key=storage_key,
                request_hash=request_hash,
                description=description,
                currency=currency,
                total_minor=total_minor,
            )
            .on_conflict_do_nothing(index_elements=[LedgerTransaction.idempotency_key])
            .returning(LedgerTransaction.id)
        )
        claimed_id = inserted.scalar_one_or_none()

        if claimed_id is None:
            existing = await session.scalar(
                select(LedgerTransaction).where(
                    LedgerTransaction.idempotency_key == storage_key
                )
            )
            if existing is None:
                raise RuntimeError("ledger idempotency record disappeared during conflict resolution")
            if existing.request_hash != request_hash:
                raise LedgerIdempotencyConflict(
                    "Idempotency-Key was already used with a different ledger request"
                )
            line_count = await session.scalar(
                select(func.count())
                .select_from(LedgerEntry)
                .where(LedgerEntry.transaction_id == existing.id)
            )
            if not line_count or line_count < 2:
                raise RuntimeError("persisted ledger transaction is incomplete")
            return _transaction_view(
                existing.id, existing.currency, existing.total_minor, line_count
            )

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
            raise LedgerAccountNotFound(
                "Unknown ledger account codes: " + ", ".join(sorted(missing_accounts))
            )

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

    return _transaction_view(transaction_id, currency, total_minor, len(lines))
