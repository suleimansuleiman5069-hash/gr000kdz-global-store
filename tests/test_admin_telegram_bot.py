from app.admin_telegram_bot import admin_dp
from app.modules.admin.bot import admin_dp as control_center_dispatcher


def test_polling_runner_reuses_the_existing_admin_dispatcher() -> None:
    assert admin_dp is control_center_dispatcher


def test_admin_dispatcher_has_existing_authenticated_handlers() -> None:
    # The runner must reuse the existing MFA/RBAC control center rather than
    # introducing a second static Telegram-ID allowlist.
    assert admin_dp.message.handlers
    assert admin_dp.callback_query.handlers
