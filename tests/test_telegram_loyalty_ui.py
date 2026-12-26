from uuid import uuid4

from app.telegram_ui import (
    invoice_link_keyboard,
    main_menu_keyboard,
    order_created_keyboard,
    order_detail_keyboard,
    rewards_keyboard,
    rewards_text,
)


def _callbacks(keyboard):
    return [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    ]


def test_rewards_menu_and_referral_summary_are_localized():
    summary = {
        "referral_code": "ABCD1234",
        "referral_link": "https://t.me/GR000KDZ_GLOBAL_STORE_BOT?start=ref_ABCD1234",
        "points": 45,
        "qualified_referrals": 4,
        "pending_referrals": 2,
        "vip_level": 1,
        "vip_expires_at": "2027-02-24T00:00:00+00:00",
        "agent_status": "none",
    }
    for language in ("en", "ar", "fr"):
        rendered = rewards_text(summary, language)
        assert "45" in rendered
        assert "ABCD1234" in rendered
        assert "https://t.me/GR000KDZ_GLOBAL_STORE_BOT" in rendered
        callbacks = _callbacks(rewards_keyboard(language))
        assert "reward:credit" in callbacks
        assert "reward:usdt" in callbacks
        assert "agent:apply" in callbacks


def test_main_menu_exposes_rewards_and_order_history():
    for language in ("en", "ar", "fr"):
        callbacks = _callbacks(main_menu_keyboard(language))
        assert "menu:rewards" in callbacks
        assert "menu:orders" in callbacks


def test_order_payment_and_discount_callbacks_fit_telegram_limit():
    order_id = str(uuid4())
    created = order_created_keyboard(
        order_id, "PAYMENT_PENDING", "en", payment_available=True
    )
    callbacks = _callbacks(created)
    assert f"orderview:{order_id}" in callbacks
    assert f"payorder:{order_id}" in callbacks
    detail = order_detail_keyboard(
        "ar",
        order_id=order_id,
        payment_available=True,
        discount_available=True,
    )
    detail_callbacks = _callbacks(detail)
    assert f"payorder:{order_id}" in detail_callbacks
    assert f"redeemdiscount:{order_id}" in detail_callbacks
    assert all(len(value.encode("utf-8")) <= 64 for value in callbacks + detail_callbacks)


def test_invoice_keyboard_requires_https():
    keyboard = invoice_link_keyboard("https://payments.example/invoice", "en")
    assert keyboard.inline_keyboard[0][0].url == "https://payments.example/invoice"
