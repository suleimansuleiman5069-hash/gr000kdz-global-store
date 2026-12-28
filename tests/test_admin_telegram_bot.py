from app.admin_telegram_bot import (
    admin_keyboard,
    configured_admin_ids,
    is_authorized_admin,
)
from app.core.config import settings


def test_admin_allowlist_empty_fails_closed(monkeypatch) -> None:
    monkeypatch.setattr(settings, "admin_telegram_ids", "")
    assert configured_admin_ids() == frozenset()
    assert not is_authorized_admin(123456789)


def test_admin_allowlist_parses_numeric_ids(monkeypatch) -> None:
    monkeypatch.setattr(settings, "admin_telegram_ids", "123456789, 987654321,123456789")
    assert configured_admin_ids() == frozenset({123456789, 987654321})
    assert is_authorized_admin(123456789)
    assert not is_authorized_admin(111111111)


def test_admin_allowlist_rejects_malformed_configuration(monkeypatch) -> None:
    monkeypatch.setattr(settings, "admin_telegram_ids", "123456789,not-a-number")
    assert configured_admin_ids() == frozenset()
    assert not is_authorized_admin(123456789)


def test_admin_keyboard_exposes_only_read_only_sections() -> None:
    keyboard = admin_keyboard()
    callbacks = {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    }
    assert callbacks == {
        "admin:orders",
        "admin:payments",
        "admin:suppliers",
        "admin:delivery",
        "admin:loyalty",
        "admin:overview",
    }
