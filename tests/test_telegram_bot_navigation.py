from app.core.config import settings
from app.telegram_bot import _country_from_token, _payments_label


def test_worldwide_token_is_preserved_for_order_creation():
    assert _country_from_token("WW") == "WW"


def test_payment_status_is_localized(monkeypatch):
    monkeypatch.setattr(settings, "payments_enabled", False)
    assert _payments_label("en") == "disabled"
    assert _payments_label("ar") == "معطل"
    assert _payments_label("fr") == "désactivé"
