import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import delete, inspect, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.models import TelegramUser
from app.modules.users.service import upsert_telegram_user


def test_telegram_user_model_contains_minimal_identity_and_moderation_fields() -> None:
    columns = set(inspect(TelegramUser).columns.keys())
    assert columns == {
        "telegram_id",
        "username",
        "referral_code",
        "referred_by_telegram_id",
        "vip_level",
        "vip_expires_at",
        "agent_status",
        "account_status",
        "suspended_at",
        "suspended_by_admin_id",
        "suspension_reason",
        "created_at",
        "updated_at",
    }


@pytest.mark.asyncio
async def test_telegram_user_model_matches_postgres_schema(telegram_user_session) -> None:
    factory, _telegram_id = telegram_user_session
    engine = factory.kw["bind"]
    async with engine.connect() as connection:
        database_columns = await connection.run_sync(
            lambda sync_connection: {
                column["name"]
                for column in inspect(sync_connection).get_columns("telegram_users")
            }
        )

    model_columns = set(inspect(TelegramUser).columns.keys())
    assert database_columns == model_columns


@pytest_asyncio.fixture
async def telegram_user_session():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is only configured in the isolated PostgreSQL job")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    telegram_id = 8_000_000_000_000_000_000 + (uuid.uuid4().int % 100_000_000_000_000_000)
    try:
        yield factory, telegram_id
    finally:
        async with factory() as session:
            await session.execute(
                delete(TelegramUser).where(TelegramUser.telegram_id == telegram_id)
            )
            await session.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_telegram_start_registration_is_idempotent_and_updates_username(
    telegram_user_session,
) -> None:
    factory, telegram_id = telegram_user_session

    async with factory() as session, session.begin():
        first_id = await upsert_telegram_user(session, telegram_id, "@first_name")
    async with factory() as session, session.begin():
        replay_id = await upsert_telegram_user(session, telegram_id, "updated_name")

    assert first_id == telegram_id
    assert replay_id == telegram_id

    async with factory() as session:
        user = await session.scalar(
            select(TelegramUser).where(TelegramUser.telegram_id == telegram_id)
        )
        assert user is not None
        assert user.username == "updated_name"
