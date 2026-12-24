import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_INTEGRATION_TESTS") != "1",
    reason="requires the isolated PostgreSQL integration-test database",
)


@pytest.fixture
async def database_engine():
    test_engine = create_async_engine(settings.database_url, poolclass=NullPool)
    yield test_engine
    await test_engine.dispose()


async def create_posted_transaction(
    database_engine: AsyncEngine, amount_minor: int = 1000
):
    transaction_id = uuid4()
    async with database_engine.begin() as connection:
        await connection.execute(
            text(
                """
                INSERT INTO ledger_transactions
                    (id, idempotency_key, reference_type, reference_id,
                     amount_minor, currency, status)
                VALUES
                    (:id, :key, 'test', :reference_id, :amount, 'USD', 'pending')
                """
            ),
            {
                "id": transaction_id,
                "key": f"test-{transaction_id}",
                "reference_id": str(transaction_id),
                "amount": amount_minor,
            },
        )
        await connection.execute(
            text(
                """
                INSERT INTO ledger_entries
                    (id, transaction_id, account_code, debit_minor, credit_minor, currency)
                VALUES
                    (:debit_id, :transaction_id, 'cash', :amount, 0, 'USD'),
                    (:credit_id, :transaction_id, 'sales', 0, :amount, 'USD')
                """
            ),
            {
                "debit_id": uuid4(),
                "credit_id": uuid4(),
                "transaction_id": transaction_id,
                "amount": amount_minor,
            },
        )
        await connection.execute(
            text("UPDATE ledger_transactions SET status = 'posted' WHERE id = :id"),
            {"id": transaction_id},
        )
    return transaction_id


@pytest.mark.asyncio
async def test_posted_ledger_rejects_new_entries(database_engine: AsyncEngine) -> None:
    transaction_id = await create_posted_transaction(database_engine)

    with pytest.raises(DBAPIError):
        async with database_engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    INSERT INTO ledger_entries
                        (id, transaction_id, account_code, debit_minor, credit_minor, currency)
                    VALUES (:id, :transaction_id, 'adjustment', 1, 0, 'USD')
                    """
                ),
                {"id": uuid4(), "transaction_id": transaction_id},
            )


@pytest.mark.asyncio
async def test_posted_ledger_transaction_is_immutable(database_engine: AsyncEngine) -> None:
    transaction_id = await create_posted_transaction(database_engine)

    with pytest.raises(DBAPIError):
        async with database_engine.begin() as connection:
            await connection.execute(
                text("UPDATE ledger_transactions SET amount_minor = 2000 WHERE id = :id"),
                {"id": transaction_id},
            )


@pytest.mark.asyncio
async def test_unbalanced_transaction_cannot_be_posted(database_engine: AsyncEngine) -> None:
    transaction_id = uuid4()

    with pytest.raises(DBAPIError):
        async with database_engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    INSERT INTO ledger_transactions
                        (id, idempotency_key, reference_type, reference_id,
                         amount_minor, currency, status)
                    VALUES (:id, :key, 'test', :reference_id, 1000, 'USD', 'pending')
                    """
                ),
                {
                    "id": transaction_id,
                    "key": f"unbalanced-{transaction_id}",
                    "reference_id": str(transaction_id),
                },
            )
            await connection.execute(
                text(
                    """
                    INSERT INTO ledger_entries
                        (id, transaction_id, account_code, debit_minor, credit_minor, currency)
                    VALUES
                        (:id, :transaction_id, 'cash', 1000, 0, 'USD'),
                        (:credit_id, :transaction_id, 'sales', 0, 900, 'USD')
                    """
                ),
                {
                    "id": uuid4(),
                    "credit_id": uuid4(),
                    "transaction_id": transaction_id,
                },
            )
            await connection.execute(
                text("UPDATE ledger_transactions SET status = 'posted' WHERE id = :id"),
                {"id": transaction_id},
            )

@pytest.mark.asyncio
async def test_commerce_and_financial_tables_have_row_level_security(
    database_engine: AsyncEngine,
) -> None:
    async with database_engine.connect() as connection:
        result = await connection.execute(
            text(
                """
                SELECT relname
                FROM pg_class
                WHERE relnamespace = 'public'::regnamespace
                  AND relrowsecurity
                  AND relname IN (
                    'audit_events',
                    'idempotency_records',
                    'ledger_entries',
                    'ledger_transactions',
                    'suppliers',
                    'categories',
                    'products'
                  )
                """
            )
        )

    protected_tables = set(result.scalars().all())
    assert protected_tables == {
        "audit_events",
        "idempotency_records",
        "ledger_entries",
        "ledger_transactions",
        "suppliers",
        "categories",
        "products",
    }
