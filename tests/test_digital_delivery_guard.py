from uuid import uuid4

import pytest

from app.core.config import settings
from app.modules.digital_delivery.service import (
    deliver_pending_digital_order,
    enqueue_digital_delivery,
)


@pytest.mark.asyncio
async def test_digital_delivery_fails_closed_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "digital_delivery_enabled", False)

    assert await enqueue_digital_delivery(None, order=None, product=None) is False
    assert await deliver_pending_digital_order(None, order_id=uuid4()) is False
