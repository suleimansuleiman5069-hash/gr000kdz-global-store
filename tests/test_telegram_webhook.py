from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import app.modules.telegram.router as telegram_router
from app.core.config import settings
from app.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_telegram_webhook_fails_closed_when_credentials_are_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "telegram_bot_token", None)
    monkeypatch.setattr(settings, "telegram_webhook_secret", None)

    response = client.post("/webhooks/telegram", json={"update_id": 1})

    assert response.status_code == 503
    assert response.json() == {"detail": "Telegram webhook is not configured"}


def test_telegram_webhook_rejects_invalid_secret_before_processing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "telegram_bot_token", "123456:synthetic-test-token")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "A" * 32)
    feed_update = AsyncMock()
    monkeypatch.setattr(telegram_router.dp, "feed_update", feed_update)

    response = client.post(
        "/webhooks/telegram",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": "B" * 32},
    )

    assert response.status_code == 401
    feed_update.assert_not_awaited()


def test_telegram_webhook_rejects_oversized_payload_before_dispatch(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "telegram_bot_token", "123456:synthetic-test-token")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "A" * 32)
    feed_update = AsyncMock()
    monkeypatch.setattr(telegram_router.dp, "feed_update", feed_update)

    response = client.post(
        "/webhooks/telegram",
        content=b"{}",
        headers={
            "Content-Type": "application/json",
            "Content-Length": str(1_048_577),
            "X-Telegram-Bot-Api-Secret-Token": "A" * 32,
        },
    )

    assert response.status_code == 413
    feed_update.assert_not_awaited()


def test_telegram_webhook_caps_streamed_body_without_content_length(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "telegram_bot_token", "123456:synthetic-test-token")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "A" * 32)
    feed_update = AsyncMock()
    monkeypatch.setattr(telegram_router.dp, "feed_update", feed_update)

    response = client.post(
        "/webhooks/telegram",
        content=iter([b" " * 1_048_577]),
        headers={
            "Content-Type": "application/json",
            "Transfer-Encoding": "chunked",
            "X-Telegram-Bot-Api-Secret-Token": "A" * 32,
        },
    )

    assert response.status_code == 413
    feed_update.assert_not_awaited()


def test_telegram_webhook_rejects_non_json_content_type(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "telegram_bot_token", "123456:synthetic-test-token")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "A" * 32)

    response = client.post(
        "/webhooks/telegram",
        content="update_id=42",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Telegram-Bot-Api-Secret-Token": "A" * 32,
        },
    )

    assert response.status_code == 415


def test_telegram_webhook_rejects_malformed_update_payload(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "telegram_bot_token", "123456:synthetic-test-token")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "A" * 32)

    response = client.post(
        "/webhooks/telegram",
        content='["not", "an", "object"]',
        headers={
            "Content-Type": "application/json",
            "X-Telegram-Bot-Api-Secret-Token": "A" * 32,
        },
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid Telegram update payload"}


def test_telegram_webhook_validates_and_dispatches_authenticated_update(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "C" * 48
    monkeypatch.setattr(settings, "telegram_bot_token", "123456:synthetic-test-token")
    monkeypatch.setattr(settings, "telegram_webhook_secret", secret)

    close_session = AsyncMock()
    fake_bot = SimpleNamespace(session=SimpleNamespace(close=close_session))
    monkeypatch.setattr(telegram_router, "Bot", lambda token: fake_bot)

    parsed_update = object()
    monkeypatch.setattr(
        telegram_router.Update,
        "model_validate",
        staticmethod(lambda payload, context: parsed_update),
    )
    feed_update = AsyncMock()
    monkeypatch.setattr(telegram_router.dp, "feed_update", feed_update)

    response = client.post(
        "/webhooks/telegram",
        json={"update_id": 42},
        headers={"X-Telegram-Bot-Api-Secret-Token": secret},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    feed_update.assert_awaited_once_with(fake_bot, parsed_update)
    close_session.assert_awaited_once()
