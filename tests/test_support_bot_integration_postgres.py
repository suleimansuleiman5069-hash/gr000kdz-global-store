from __future__ import annotations

import os
import re
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.modules.admin.models import (
    AdminPermission,
    AdminRole,
    AdminRolePermission,
    AdminSession,
    AdminUser,
    AdminUserRole,
)
from app.modules.notifications.models import NotificationDelivery
from app.modules.support.models import SupportTicket, SupportTicketMessage


def _message(telegram_id: int, text: str) -> SimpleNamespace:
    return SimpleNamespace(
        from_user=SimpleNamespace(id=telegram_id),
        chat=SimpleNamespace(type="private"),
        text=text,
        answer=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_store_and_admin_bots_share_support_ticket_and_notification_database(monkeypatch):
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    from app import telegram_bot as store_bot
    from app.modules.admin import bot as admin_bot

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    customer_id = 8_500_000_000_000_000_000 + (uuid4().int % 500_000_000_000_000_000)
    admin_telegram_id = 8_000_000_000_000_000_000 + (uuid4().int % 500_000_000_000_000_000)
    admin_id = uuid4()
    role_id = uuid4()
    role_code = f"it_support_{uuid4().hex[:12]}"
    now = datetime.now(UTC)

    monkeypatch.setattr(store_bot, "get_session_factory", lambda: factory)
    monkeypatch.setattr(admin_bot, "get_session_factory", lambda: factory)

    async def fake_delivery(
        session, *, recipient_telegram_id: int, message: str, idempotency_key: str
    ) -> NotificationDelivery:
        record = NotificationDelivery(
            idempotency_key=idempotency_key,
            recipient_telegram_id=recipient_telegram_id,
            message=message,
            status="sent",
            attempt_count=1,
            last_attempt_at=now,
            sent_at=now,
        )
        session.add(record)
        await session.commit()
        await session.refresh(record)
        return record

    monkeypatch.setattr(admin_bot, "deliver_telegram_notification", fake_delivery)

    try:
        async with factory() as session, session.begin():
            session.add(AdminRole(
                id=role_id,
                code=role_code,
                name="Support integration test",
                description="Ephemeral role for bot integration coverage",
                is_system=False,
            ))
            for code in ("support.read", "support.manage"):
                permission = await session.get(AdminPermission, code)
                if permission is None:
                    session.add(AdminPermission(code=code, description=code))
            await session.flush()
            session.add_all([
                AdminRolePermission(role_id=role_id, permission_code="support.read"),
                AdminRolePermission(role_id=role_id, permission_code="support.manage"),
            ])
            admin = AdminUser(
                id=admin_id,
                telegram_user_id=admin_telegram_id,
                display_name="Support integration test",
                status="active",
            )
            session.add(admin)
            await session.flush()
            session.add(AdminUserRole(user_id=admin_id, role_id=role_id, granted_by=admin_id))
            session.add(AdminSession(
                user_id=admin_id,
                token_hash=uuid4().hex + uuid4().hex,
                expires_at=now + timedelta(hours=1),
            ))
            from app.core.models import TelegramUser
            session.add(TelegramUser(telegram_id=customer_id, username=f"it_{uuid4().hex[:10]}"))

        customer_open = _message(customer_id, "/support I need help with an order")
        await store_bot.support(customer_open)
        created_text = customer_open.answer.await_args.args[0]
        ticket_id = re.search(
            r"Your support ticket was created: ([0-9a-f-]{36})", created_text
        )
        assert ticket_id is not None
        ticket_uuid = UUID(ticket_id.group(1))

        admin_read = _message(admin_telegram_id, f"/support-ticket {ticket_uuid}")
        await admin_bot.admin_support_ticket(admin_read)
        assert "I need help with an order" in admin_read.answer.await_args.args[0]

        admin_reply = _message(admin_telegram_id, f"/support-reply {ticket_uuid} We have received your request.")
        await admin_bot.admin_support_reply(admin_reply)
        assert "SENT" in admin_reply.answer.await_args.args[0]

        customer_read = _message(customer_id, f"/support-ticket {ticket_uuid}")
        await store_bot.support_ticket_detail(customer_read)
        assert "We have received your request." in customer_read.answer.await_args.args[0]

        customer_reply = _message(customer_id, f"/support-reply {ticket_uuid} Additional order details.")
        await store_bot.support_reply(customer_reply)
        assert "message was added" in customer_reply.answer.await_args.args[0].lower()

        admin_history = _message(admin_telegram_id, f"/support-ticket {ticket_uuid}")
        await admin_bot.admin_support_ticket(admin_history)
        history_text = admin_history.answer.await_args.args[0]
        assert "We have received your request." in history_text
        assert "Additional order details." in history_text

        wrong_customer = _message(customer_id + 1, f"/support-ticket {ticket_uuid}")
        await store_bot.support_ticket_detail(wrong_customer)
        assert "not found" in wrong_customer.answer.await_args.args[0].lower()

        async with factory() as session:
            ticket = await session.get(SupportTicket, ticket_uuid)
            messages = (await session.scalars(
                select(SupportTicketMessage)
                .where(SupportTicketMessage.ticket_id == ticket_uuid)
                .order_by(SupportTicketMessage.created_at.asc())
            )).all()
            notification = await session.scalar(select(NotificationDelivery).where(
                NotificationDelivery.idempotency_key.like(f"support-ticket:{ticket_uuid}:message:%")
            ))
            assert ticket is not None and ticket.status == "open"
            assert len(messages) == 3
            assert {item.sender_type for item in messages} == {"customer", "admin"}
            assert {item.body for item in messages} >= {
                "I need help with an order",
                "We have received your request.",
                "Additional order details.",
            }
            assert notification is not None
            assert notification.recipient_telegram_id == customer_id
            assert notification.status == "sent"
    finally:
        await engine.dispose()
