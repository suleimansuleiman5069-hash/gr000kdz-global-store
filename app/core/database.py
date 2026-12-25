from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    pass


class _DBState:
    engine: AsyncEngine | None = None
    session_factory: async_sessionmaker[AsyncSession] | None = None


_state = _DBState()


def get_engine() -> AsyncEngine:
    if _state.engine is None:
        _state.engine = create_async_engine(settings.database_url, pool_pre_ping=True)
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
