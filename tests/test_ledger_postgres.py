import os
import uuid

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.ledger import LedgerLine
from app.core.ledger_service import (
    LedgerAccountNotFound,
    LedgerIdempotencyConflict,
    post_ledger_transaction,
)
from app.core.models import AuditEvent, LedgerAccount, LedgerEntry, LedgerTransaction
from app.modules.payments.ledger import (
    PAYMENT_CLEARING_ACCOUNT,
    UNFULFILLED_ORDERS_ACCOUNT,
    post_fulfillment_revenue,
    post_payment_capture,
    post_payment_refund,
)
from app.modules.accounting.router import (
    LedgerAccountInput,
    LedgerLineInput,
    LedgerRequest,
    create_ledger_account,
    validate_ledger,
)


@pytest_asyncio.fixture
async def db_session():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as setup_session:
        await setup_session.execute(
            pg_insert(LedgerAccount)
            .values(
                [
                    {
                        "account_code": "cash",
                        "account_name": "Cash",
                        "account_type": "asset",
                        "normal_balance": "debit",
                    },
                    {
                        "account_code": "sales",
                        "account_name": "Sales Revenue",
                        "account_type": "revenue",
                        "normal_balance": "credit",
                    },
                ]
            )
            .on_conflict_do_nothing(index_elements=[LedgerAccount.account_code])
        )
        await setup_session.commit()

    async with factory() as session:
        yield session
    await engine.dispose()


async def _count(session, model) -> int:
    value = await session.scalar(select(func.count()).select_from(model))
    await session.rollback()
    return value


@pytest.mark.asyncio
async def test_ledger_posting_is_atomic_and_idempotent(db_session):
    before_entries = await _count(db_session, LedgerEntry)
    before_headers = await _count(db_session, LedgerTransaction)
    before_audits = await _count(db_session, AuditEvent)
    lines = [
        LedgerLine("cash", debit_minor=1250, currency="USD"),
        LedgerLine("sales", credit_minor=1250, currency="USD"),
    ]
    first = await post_ledger_transaction(
        db_session,
        idempotency_key="ledger-test-key-0001",
        lines=lines,
        description="Integration test posting",
    )
    replay = await post_ledger_transaction(
        db_session,
        idempotency_key="ledger-test-key-0001",
        lines=lines,
        description="Integration test posting",
    )

    assert first == replay
    assert first["status"] == "posted"
    assert first["total_minor"] == 1250
    assert await _count(db_session, LedgerEntry) == before_entries + 2
    assert await _count(db_session, LedgerTransaction) == before_headers + 1
    assert await _count(db_session, AuditEvent) == before_audits + 1


@pytest.mark.asyncio
async def test_idempotency_key_cannot_be_reused_for_different_ledger_input(db_session):
    before_entries = await _count(db_session, LedgerEntry)
    before_headers = await _count(db_session, LedgerTransaction)
    await post_ledger_transaction(
        db_session,
        idempotency_key="ledger-test-key-0002",
        lines=[
            LedgerLine("cash", debit_minor=500),
            LedgerLine("sales", credit_minor=500),
        ],
    )

    with pytest.raises(LedgerIdempotencyConflict):
        await post_ledger_transaction(
            db_session,
            idempotency_key="ledger-test-key-0002",
            lines=[
                LedgerLine("cash", debit_minor=700),
                LedgerLine("sales", credit_minor=700),
            ],
        )

    assert await _count(db_session, LedgerEntry) == before_entries + 2
    assert await _count(db_session, LedgerTransaction) == before_headers + 1


@pytest.mark.asyncio
async def test_database_rejects_unbalanced_direct_ledger_insert(db_session):
    before_entries = await _count(db_session, LedgerEntry)
    before_headers = await _count(db_session, LedgerTransaction)
    transaction_id = uuid.uuid4()
    with pytest.raises(IntegrityError) as error:
        async with db_session.begin():
            db_session.add(
                LedgerTransaction(
                    id=transaction_id,
                    idempotency_key="ledger:" + "1" * 64,
                    request_hash="0" * 64,
                    currency="USD",
                    total_minor=900,
                )
            )
            await db_session.flush()
            db_session.add(
                LedgerEntry(
                    transaction_id=transaction_id,
                    account_code="cash",
                    debit_minor=900,
                    credit_minor=0,
                    currency="USD",
                )
            )
            await db_session.flush()

    assert "does not match its balanced header" in str(error.value)
    await db_session.rollback()
    assert await _count(db_session, LedgerEntry) == before_entries
    assert await _count(db_session, LedgerTransaction) == before_headers


@pytest.mark.asyncio
async def test_database_rejects_mutation_of_posted_ledger_entries(db_session):
    posted = await post_ledger_transaction(
        db_session,
        idempotency_key="ledger-test-key-0003",
        lines=[
            LedgerLine("cash", debit_minor=1000),
            LedgerLine("sales", credit_minor=1000),
        ],
    )
    transaction_id = posted["transaction_id"]

    with pytest.raises(DBAPIError):
        async with db_session.begin():
            await db_session.execute(
                update(LedgerEntry)
                .where(LedgerEntry.transaction_id == transaction_id)
                .values(debit_minor=0)
            )

    await db_session.rollback()
    entries = await db_session.scalars(
        select(LedgerEntry).where(LedgerEntry.transaction_id == transaction_id)
    )
    assert sum(entry.debit_minor for entry in entries.all()) == 1000


@pytest.mark.asyncio
async def test_database_rejects_mutation_of_posted_transaction_header(db_session):
    posted = await post_ledger_transaction(
        db_session,
        idempotency_key="ledger-test-key-0004",
        lines=[
            LedgerLine("cash", debit_minor=1500),
            LedgerLine("sales", credit_minor=1500),
        ],
    )
    transaction_id = uuid.UUID(posted["transaction_id"])

    with pytest.raises(DBAPIError):
        async with db_session.begin():
            await db_session.execute(
                update(LedgerTransaction)
                .where(LedgerTransaction.id == transaction_id)
                .values(total_minor=1)
            )

    await db_session.rollback()
    header = await db_session.get(LedgerTransaction, transaction_id)
    assert header is not None
    assert header.total_minor == 1500


@pytest.mark.asyncio
async def test_ledger_transaction_headers_are_private_by_default(db_session):
    result = await db_session.execute(
        text(
            """
            SELECT c.relname AS table_name,
                   c.relrowsecurity AS rls_enabled,
                   CASE WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon')
                        THEN has_table_privilege('anon', c.oid, 'SELECT')
                        ELSE false END AS anon_select,
                   CASE WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated')
                        THEN has_table_privilege('authenticated', c.oid, 'SELECT')
                        ELSE false END AS authenticated_select
              FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = 'public'
               AND c.relname IN ('ledger_transactions', 'ledger_entries', 'ledger_accounts')
            """
        )
    )
    rows = result.mappings().all()
    assert {row["table_name"] for row in rows} == {
        "ledger_transactions",
        "ledger_entries",
        "ledger_accounts",
    }
    for row in rows:
        assert row["rls_enabled"] is True
        assert row["anon_select"] is False
        assert row["authenticated_select"] is False
    await db_session.rollback()


@pytest.mark.asyncio
async def test_ledger_posting_rejects_unregistered_account_codes(db_session):
    before_entries = await _count(db_session, LedgerEntry)
    before_headers = await _count(db_session, LedgerTransaction)
    with pytest.raises(LedgerAccountNotFound):
        await post_ledger_transaction(
            db_session,
            idempotency_key="ledger-test-key-0005",
            lines=[
                LedgerLine("cash", debit_minor=250),
                LedgerLine("unknown", credit_minor=250),
            ],
        )

    assert await _count(db_session, LedgerEntry) == before_entries
    assert await _count(db_session, LedgerTransaction) == before_headers


@pytest.mark.asyncio
async def test_database_rejects_mutation_of_chart_of_accounts(db_session):
    with pytest.raises(DBAPIError):
        async with db_session.begin():
            await db_session.execute(
                update(LedgerAccount)
                .where(LedgerAccount.account_code == "cash")
                .values(account_name="Altered Cash")
            )

    await db_session.rollback()
    account = await db_session.get(LedgerAccount, "cash")
    assert account is not None
    assert account.account_name == "Cash"


@pytest.mark.asyncio
async def test_chart_account_registration_is_idempotent_and_immutable(db_session):
    before_audits = await _count(db_session, AuditEvent)
    account = LedgerAccountInput(
        account_code="clearing",
        account_name="  Clearing Account  ",
        account_type="asset",
        normal_balance="debit",
    )
    first = await create_ledger_account(account, db_session)
    replay = await create_ledger_account(account, db_session)

    assert first == replay
    assert first["account_name"] == "Clearing Account"
    assert await _count(db_session, AuditEvent) == before_audits + 1

    changed = LedgerAccountInput(
        account_code="clearing",
        account_name="Different Account",
        account_type="asset",
        normal_balance="debit",
    )
    with pytest.raises(HTTPException) as error:
        await create_ledger_account(changed, db_session)
    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_ledger_dry_run_checks_registered_accounts_without_posting(db_session):
    before_entries = await _count(db_session, LedgerEntry)
    before_headers = await _count(db_session, LedgerTransaction)
    valid = LedgerRequest(
        lines=[
            LedgerLineInput(account_code="cash", debit_minor=300, currency="USD"),
            LedgerLineInput(account_code="sales", credit_minor=300, currency="USD"),
        ]
    )
    result = await validate_ledger(valid, db_session)
    assert result["status"] == "validated_not_posted"
    assert await _count(db_session, LedgerEntry) == before_entries
    assert await _count(db_session, LedgerTransaction) == before_headers

    invalid = LedgerRequest(
        lines=[
            LedgerLineInput(account_code="cash", debit_minor=300, currency="USD"),
            LedgerLineInput(account_code="missing", credit_minor=300, currency="USD"),
        ]
    )
    with pytest.raises(HTTPException) as error:
        await validate_ledger(invalid, db_session)
    assert error.value.status_code == 422


@pytest.mark.asyncio
async def test_ledger_posting_uses_savepoint_inside_existing_domain_transaction(db_session):
    await db_session.scalar(select(1))
    assert db_session.in_transaction()

    posted = await post_ledger_transaction(
        db_session,
        idempotency_key="ledger-nested-transaction-test-0001",
        lines=[
            LedgerLine("cash", debit_minor=640, currency="USD"),
            LedgerLine("sales", credit_minor=640, currency="USD"),
        ],
        description="Nested transaction integration test",
    )
    transaction_id = uuid.UUID(posted["transaction_id"])

    assert db_session.in_transaction()
    await db_session.rollback()

    persisted_count = await db_session.scalar(
        select(func.count()).select_from(LedgerTransaction).where(
            LedgerTransaction.id == transaction_id
        )
    )
    assert persisted_count == 0



@pytest.mark.asyncio
async def test_payment_capture_and_refund_journals_are_double_entry_and_idempotent(db_session):
    order_id = uuid.uuid4()
    capture = await post_payment_capture(
        db_session,
        order_id=order_id,
        payment_id="payment-ledger-test-001",
        amount_minor=1250,
        currency="USD",
    )
    capture_replay = await post_payment_capture(
        db_session,
        order_id=order_id,
        payment_id="payment-ledger-test-001",
        amount_minor=1250,
        currency="USD",
    )
    assert capture["transaction_id"] == capture_replay["transaction_id"]
    assert capture_replay["idempotent_replay"] is True
    capture_entries = (await db_session.scalars(
        select(LedgerEntry).where(LedgerEntry.transaction_id == uuid.UUID(capture["transaction_id"]))
    )).all()
    assert {(entry.account_code, entry.debit_minor, entry.credit_minor) for entry in capture_entries} == {
        (PAYMENT_CLEARING_ACCOUNT, 1250, 0),
        (UNFULFILLED_ORDERS_ACCOUNT, 0, 1250),
    }

    refund = await post_payment_refund(
        db_session,
        order_id=order_id,
        payment_id="payment-ledger-test-001",
        amount_minor=1250,
        currency="USD",
    )
    refund_replay = await post_payment_refund(
        db_session,
        order_id=order_id,
        payment_id="payment-ledger-test-001",
        amount_minor=1250,
        currency="USD",
    )
    assert refund["transaction_id"] == refund_replay["transaction_id"]
    assert refund_replay["idempotent_replay"] is True
    refund_entries = (await db_session.scalars(
        select(LedgerEntry).where(LedgerEntry.transaction_id == uuid.UUID(refund["transaction_id"]))
    )).all()
    assert {(entry.account_code, entry.debit_minor, entry.credit_minor) for entry in refund_entries} == {
        (UNFULFILLED_ORDERS_ACCOUNT, 1250, 0),
        (PAYMENT_CLEARING_ACCOUNT, 0, 1250),
    }


@pytest.mark.asyncio
async def test_completed_fulfillment_releases_customer_liability_to_sales(db_session):
    order_id = uuid.uuid4()
    result = await post_fulfillment_revenue(
        db_session, order_id=order_id, amount_minor=2500, currency="USD"
    )
    replay = await post_fulfillment_revenue(
        db_session, order_id=order_id, amount_minor=2500, currency="USD"
    )
    assert result["transaction_id"] == replay["transaction_id"]
    assert replay["idempotent_replay"] is True
    entries = (await db_session.scalars(
        select(LedgerEntry).where(LedgerEntry.transaction_id == uuid.UUID(result["transaction_id"]))
    )).all()
    assert {(entry.account_code, entry.debit_minor, entry.credit_minor) for entry in entries} == {
        (UNFULFILLED_ORDERS_ACCOUNT, 2500, 0),
        ("REVENUE:SALES", 0, 2500),
    }
