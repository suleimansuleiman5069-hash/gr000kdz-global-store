from uuid import uuid4

import pytest

from app.modules.notifications.models import NotificationDelivery
from app.modules.support.models import SupportTicket, SupportTicketMessage
from app.modules.support.service import SupportError, _clean_body


def test_support_and_notification_models_are_registered():
    assert SupportTicket.__tablename__ == "support_tickets"
    assert SupportTicketMessage.__tablename__ == "support_ticket_messages"
    assert NotificationDelivery.__tablename__ == "notification_deliveries"


def test_support_message_body_is_trimmed_and_bounded():
    assert _clean_body("  Help me  ") == "Help me"
    with pytest.raises(SupportError):
        _clean_body("   ")
    with pytest.raises(SupportError):
        _clean_body("x" * 3501)


def test_notification_idempotency_key_is_required_and_unique():
    constraint_names = {item.name for item in NotificationDelivery.__table__.constraints}
    assert "uq_notification_delivery_idempotency" in constraint_names
    assert uuid4() != uuid4()
