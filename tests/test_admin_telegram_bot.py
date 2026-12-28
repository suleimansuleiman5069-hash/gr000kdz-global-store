from app.admin_telegram_bot import admin_dp
from app.modules.admin.bot import admin_dp as control_center_dispatcher


def test_polling_runner_reuses_the_existing_admin_dispatcher() -> None:
    assert admin_dp is control_center_dispatcher


def test_admin_dispatcher_has_existing_authenticated_handlers() -> None:
    # The runner must reuse the existing MFA/RBAC control center rather than
    # introducing a second static Telegram-ID allowlist.
    assert admin_dp.message.handlers
    assert admin_dp.callback_query.handlers


def test_admin_operations_commands_are_registered() -> None:
    import app.modules.admin.bot as admin_bot

    expected = (
        "admin_product_create", "admin_product_update", "admin_product_publish",
        "admin_supplier_create", "admin_supplier_offer_verify", "admin_orders",
        "admin_order_fail", "admin_customer_detail", "admin_agent_review",
        "admin_reports", "admin_finance_report", "admin_notification_detail",
        "admin_customer_suspend", "admin_customer_unsuspend",
    )
    assert all(callable(getattr(admin_bot, name, None)) for name in expected)
