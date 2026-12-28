from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import TelegramUser
from app.modules.support.models import SupportTicket, SupportTicketMessage


class SupportError(ValueError):
    pass


def _clean_body(value: str) -> str:
    body = value.strip()
    if not 1 <= len(body) <= 3500:
        raise SupportError("Message must contain 1–3500 characters.")
    return body


async def create_customer_ticket(
    session: AsyncSession, *, telegram_id: int, body: str, order_id: UUID | None = None
) -> SupportTicket:
    customer = await session.scalar(
        select(TelegramUser).where(TelegramUser.telegram_id == telegram_id)
    )
    if customer is None:
        raise SupportError("Customer profile is not initialized. Send /start first.")
    message = _clean_body(body)
    ticket = SupportTicket(
        telegram_id=telegram_id,
        order_id=order_id,
        subject=message[:160],
        status="open",
        priority="normal",
        last_message_at=datetime.now(UTC),
    )
    session.add(ticket)
    await session.flush()
    session.add(SupportTicketMessage(
        ticket_id=ticket.id,
        sender_type="customer",
        sender_telegram_id=telegram_id,
        body=message,
    ))
    await session.flush()
    return ticket


async def add_customer_ticket_message(
    session: AsyncSession, *, telegram_id: int, ticket_id: UUID, body: str
) -> SupportTicketMessage:
    ticket = await session.scalar(
        select(SupportTicket).where(
            SupportTicket.id == ticket_id,
            SupportTicket.telegram_id == telegram_id,
        ).with_for_update()
    )
    if ticket is None:
        raise SupportError("Ticket was not found for this Telegram account.")
    if ticket.status in {"resolved", "closed"}:
        raise SupportError("This ticket is closed. Open a new support ticket.")
    message = SupportTicketMessage(
        ticket_id=ticket.id,
        sender_type="customer",
        sender_telegram_id=telegram_id,
        body=_clean_body(body),
    )
    ticket.status = "open"
    ticket.last_message_at = datetime.now(UTC)
    session.add(message)
    await session.flush()
    return message


async def list_support_tickets(
    session: AsyncSession, *, statuses: tuple[str, ...] = ("open", "in_progress", "waiting_customer"), limit: int = 20
) -> list[SupportTicket]:
    return list((await session.scalars(
        select(SupportTicket)
        .where(SupportTicket.status.in_(statuses))
        .order_by(desc(SupportTicket.last_message_at))
        .limit(min(max(limit, 1), 50))
    )).all())


async def get_support_ticket(
    session: AsyncSession, *, ticket_id: UUID, telegram_id: int | None = None
) -> tuple[SupportTicket, list[SupportTicketMessage]] | None:
    query = select(SupportTicket).where(SupportTicket.id == ticket_id)
    if telegram_id is not None:
        query = query.where(SupportTicket.telegram_id == telegram_id)
    ticket = await session.scalar(query)
    if ticket is None:
        return None
    messages = list((await session.scalars(
        select(SupportTicketMessage)
        .where(SupportTicketMessage.ticket_id == ticket.id)
        .order_by(SupportTicketMessage.created_at.asc())
        .limit(100)
    )).all())
    return ticket, messages


async def add_admin_ticket_message(
    session: AsyncSession, *, ticket_id: UUID, admin_user_id: UUID, body: str
) -> tuple[SupportTicket, SupportTicketMessage]:
    ticket = await session.scalar(
        select(SupportTicket).where(SupportTicket.id == ticket_id).with_for_update()
    )
    if ticket is None:
        raise SupportError("Ticket was not found.")
    if ticket.status == "closed":
        raise SupportError("Closed tickets cannot receive replies.")
    message = SupportTicketMessage(
        ticket_id=ticket.id,
        sender_type="admin",
        admin_user_id=admin_user_id,
        body=_clean_body(body),
    )
    ticket.status = "waiting_customer"
    ticket.last_message_at = datetime.now(UTC)
    session.add(message)
    await session.flush()
    return ticket, message


async def set_ticket_status(
    session: AsyncSession, *, ticket_id: UUID, status: str
) -> SupportTicket:
    if status not in {"open", "in_progress", "waiting_customer", "resolved", "closed"}:
        raise SupportError("Unsupported ticket status.")
    ticket = await session.scalar(
        select(SupportTicket).where(SupportTicket.id == ticket_id).with_for_update()
    )
    if ticket is None:
        raise SupportError("Ticket was not found.")
    ticket.status = status
    ticket.updated_at = datetime.now(UTC)
    await session.flush()
    return ticket
