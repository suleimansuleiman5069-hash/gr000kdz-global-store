from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import TelegramUser


async def upsert_telegram_user(
    session: AsyncSession, telegram_id: int, username: str | None
) -> int:
    """Persist only Telegram's stable numeric ID and current public username."""
    normalized_username = username.strip().lstrip("@")[:64] if username else None
    statement = (
        pg_insert(TelegramUser)
        .values(telegram_id=telegram_id, username=normalized_username)
        .on_conflict_do_update(
            index_elements=[TelegramUser.telegram_id],
            set_={"username": normalized_username, "updated_at": func.now()},
        )
        .returning(TelegramUser.telegram_id)
    )
    result = await session.execute(statement)
    return result.scalar_one()
