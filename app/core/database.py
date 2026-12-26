from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    pass


class _DBState:
    engine: AsyncEngine | None = None
    session_factory: async_sessionmaker[AsyncSession] | None = None


_state = _DBState()


def _async_database_url(value: str) -> str:
    if not value:
        raise RuntimeError("DATABASE_URL is required for database operations")
    if value.startswith("postgres://"):
        return value.replace("postgres://", "postgresql+asyncpg://", 1)
    if value.startswith("postgresql://"):
        return value.replace("postgresql://", "postgresql+asyncpg://", 1)
    if not value.startswith("postgresql+asyncpg://"):
        raise RuntimeError("DATABASE_URL must use PostgreSQL with asyncpg")
    return value


def get_engine() -> AsyncEngine:
    if _state.engine is None:
        _state.engine = create_async_engine(
            _async_database_url(settings.database_url),
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
        )
        _state.session_factory = async_sessionmaker(
            _state.engine, expire_on_commit=False, class_=AsyncSession
        )
    return _state.engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    if _state.session_factory is None:
        get_engine()
    factory = _state.session_factory
    if factory is None:
        raise RuntimeError("session factory failed to initialize")
    return factory


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def database_is_ready() -> bool:
    try:
        async with get_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except (SQLAlchemyError, RuntimeError):
        return False
