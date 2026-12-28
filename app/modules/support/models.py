# ruff: noqa: I001
from datetime import datetime
from uuid import UUID as PyUUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    func,
    Index,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class SupportTicket(Base):
    __tablename__ = "support_tickets"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open','in_progress','waiting_customer','resolved','closed')",
            name="support_ticket_status_ck",
        ),
        CheckConstraint(
            "priority IN ('low','normal','high','urgent')",
            name="support_ticket_priority_ck",
        ),
        Index("ix_support_tickets_status_updated", "status", "updated_at"),
        Index("ix_support_tickets_customer_created", "telegram_id", "created_at"),
    )

    id: Mapped[PyUUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    telegram_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False
    )
    order_id: Mapped[PyUUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT")
    )
    subject: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open", server_default="open")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="normal", server_default="normal")
    assigned_admin_id: Mapped[PyUUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("admin_users.id", ondelete="RESTRICT")
    )
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SupportTicketMessage(Base):
    __tablename__ = "support_ticket_messages"
    __table_args__ = (
        CheckConstraint(
            "sender_type IN ('customer','admin','system')",
            name="support_ticket_message_sender_ck",
        ),
        CheckConstraint("length(body) BETWEEN 1 AND 3500", name="support_ticket_message_body_ck"),
        CheckConstraint(
            "(sender_type = 'customer' AND sender_telegram_id IS NOT NULL AND admin_user_id IS NULL) "
            "OR (sender_type = 'admin' AND admin_user_id IS NOT NULL AND sender_telegram_id IS NULL) "
            "OR (sender_type = 'system' AND sender_telegram_id IS NULL AND admin_user_id IS NULL)",
            name="support_ticket_message_actor_ck",
        ),
        Index("ix_support_ticket_messages_ticket_created", "ticket_id", "created_at"),
    )

    id: Mapped[PyUUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    ticket_id: Mapped[PyUUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("support_tickets.id", ondelete="RESTRICT"), nullable=False
    )
    sender_type: Mapped[str] = mapped_column(String(16), nullable=False)
    sender_telegram_id: Mapped[int | None] = mapped_column(BigInteger)
    admin_user_id: Mapped[PyUUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("admin_users.id", ondelete="RESTRICT")
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
