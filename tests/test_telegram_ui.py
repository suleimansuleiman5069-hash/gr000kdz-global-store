from types import SimpleNamespace
from uuid import uuid4

from app.telegram_ui import (
    COUNTRY_PAGE_SIZE,
    PAGE_SIZE,
    account_profile_text,
    category_keyboard,
    category_page_title,
    clamp_page,
    country_keyboard,
    format_minor_units,
    language_for,
    main_menu_keyboard,
    order_history_text,
    order_history_keyboard,
    order_detail_keyboard,
    order_created_keyboard,
    order_detail_text,
    product_detail_keyboard,
    product_detail_text,
    product_list_keyboard,
    tr,
)


def test_language_detection_supports_arabic_french_and_english_fallback() -> None:
    assert language_for("ar-DZ") == "ar"
    assert language_for("fr-FR") == "fr"
    assert language_for("en-US") == "en"
    assert language_for("de-DE") == "en"
    assert language_for(None) == "en"


def test_page_clamping_handles_empty_and_out_of_range_catalogs() -> None:
    assert clamp_page(0, 0) == 0
    assert clamp_page(-3, 20) == 0
    assert clamp_page(99, 20) == 3
    assert clamp_page(2, PAGE_SIZE * 2) == 1


def test_page_clamping_rejects_invalid_page_size() -> None:
    try:
        clamp_page(0, 10, page_size=0)
    except ValueError as exc:
        assert "positive" in str(exc)
    else:
        raise AssertionError("Expected invalid page size to be rejected")


def test_category_and_main_menu_keyboards_use_valid_callback_lengths() -> None:
    categories = category_keyboard(["digital", "course"], "ar", "DZ")
    menu = main_menu_keyboard("en")
    callbacks = [
        button.callback_data
        for row in categories.inline_keyboard + menu.inline_keyboard
        for button in row
        if button.callback_data
    ]
    assert "category:a:0:DZ" in callbacks
    assert "menu:destination" in callbacks
    assert callbacks
    assert all(len(value.encode("utf-8")) <= 64 for value in callbacks)


def test_country_keyboard_supports_worldwide_and_pagination() -> None:
    countries = [f"{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(COUNTRY_PAGE_SIZE + 1)]
    first = country_keyboard(countries, "en", 0)
    second = country_keyboard(countries, "en", 1)
    first_callbacks = [
        button.callback_data
        for row in first.inline_keyboard
        for button in row
        if button.callback_data
    ]
    second_callbacks = [
        button.callback_data
        for row in second.inline_keyboard
        for button in row
        if button.callback_data
    ]
    assert "country:WW" in first_callbacks
    assert "countries:1" in first_callbacks
    assert "country:BO" in second_callbacks


def test_product_list_keyboard_uses_stable_ids_country_and_pagination() -> None:
    products = [
        SimpleNamespace(
            id=uuid4(), title="A" * 70, base_price_minor=1234, currency="USD"
        )
    ]
    keyboard = product_list_keyboard(
        products, "en", "digital", 0, PAGE_SIZE + 1, "DZ"
    )
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    ]
    assert f"product:{products[0].id}:d:0:DZ" in callbacks
    assert "category:d:1:DZ" in callbacks
    assert "catalog:home:DZ" in callbacks
    assert all(len(value.encode("utf-8")) <= 64 for value in callbacks)


def test_product_detail_back_navigation_preserves_destination() -> None:
    keyboard = product_detail_keyboard("en", "digital", 2, "FR")
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    ]
    assert "category:d:2:FR" in callbacks
    assert "catalog:home:FR" in callbacks


def test_product_detail_order_action_requires_selected_country_and_stays_under_limit() -> None:
    product_id = str(uuid4())
    token = "aB_cD-123456789012"
    local = product_detail_keyboard(
        "ar", "digital", 0, "DZ", product_id=product_id, request_token=token
    )
    local_callbacks = [
        button.callback_data for row in local.inline_keyboard for button in row
        if button.callback_data
    ]
    assert f"order:{product_id}:DZ:{token}" in local_callbacks
    assert all(len(value.encode("utf-8")) <= 64 for value in local_callbacks)

    worldwide = product_detail_keyboard("en", "digital", 0, None)
    worldwide_callbacks = [
        button.callback_data for row in worldwide.inline_keyboard for button in row
        if button.callback_data
    ]
    assert "menu:destination" in worldwide_callbacks
    assert not any(value.startswith("order:") for value in worldwide_callbacks)


def test_product_detail_text_never_claims_checkout_is_available() -> None:
    product = SimpleNamespace(
        title="Example digital guide",
        product_type="digital",
        description="A public product description.",
        base_price_minor=999,
        currency="USD",
    )
    text = product_detail_text(product, "fr")
    assert "9.99 USD" in text
    assert "désactivés" in text
    assert "A public product description." in text


def test_translation_falls_back_to_english() -> None:
    assert tr("unknown", "catalog") == "Browse the catalog"


def test_minor_unit_formatting_avoids_float_rounding() -> None:
    assert format_minor_units(0) == "0.00"
    assert format_minor_units(1) == "0.01"
    assert format_minor_units(10925) == "109.25"
    assert format_minor_units(123456789) == "1234567.89"


def test_category_page_title_is_localized_and_identifies_page() -> None:
    assert category_page_title("all", 0, "en") == "All products — 1"
    assert category_page_title("digital", 1, "ar") == "رقمي — 2"


def test_telegram_bot_dispatcher_imports_without_starting_polling() -> None:
    from app.telegram_bot import dp

    assert dp is not None
    assert len(dp.message.handlers) >= 4
    assert len(dp.callback_query.handlers) >= 7


def test_account_profile_is_localized_and_uses_only_telegram_identity() -> None:
    arabic = account_profile_text(123456789, "customer_name", "ar")
    english = account_profile_text(123456789, None, "en")
    assert "123456789" in arabic
    assert "@customer_name" in arabic
    assert "123456789" in english
    assert "Not set" in english


def test_main_menu_exposes_customer_account_and_destination_callbacks() -> None:
    for language in ("en", "ar", "fr"):
        menu = main_menu_keyboard(language)
        callbacks = [
            button.callback_data
            for row in menu.inline_keyboard
            for button in row
            if button.callback_data
        ]
        assert "menu:account" in callbacks
        assert "menu:destination" in callbacks



def test_worldwide_product_callback_stays_within_telegram_limit() -> None:
    product = SimpleNamespace(
        id=uuid4(), title="Worldwide offer", base_price_minor=1000, currency="USD"
    )
    keyboard = product_list_keyboard(
        [product], "en", "physical", 100000, 100001, None
    )
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    ]
    assert f"product:{product.id}:p:100000:WW" in callbacks
    assert all(len(value.encode("utf-8")) <= 64 for value in callbacks)


def test_global_product_categories_have_arabic_and_french_labels() -> None:
    categories = [
        "telegram_account", "game_card", "connectivity", "mobile_topup",
        "internet_topup", "chat_service", "binance_service", "subscription", "software",
    ]
    arabic = category_keyboard(categories, "ar", "DZ")
    french = category_keyboard(categories, "fr", "FR")
    arabic_labels = [button.text for row in arabic.inline_keyboard for button in row]
    french_labels = [button.text for row in french.inline_keyboard for button in row]
    assert "حسابات Telegram" in arabic_labels
    assert "بطاقات الألعاب" in arabic_labels
    assert "Comptes Telegram" in french_labels
    assert "Cartes de jeu" in french_labels


def test_guide_subtype_is_displayed_as_guide_not_generic_digital() -> None:
    product = SimpleNamespace(
        title="Guide", product_type="digital",
        product_metadata={"display_type": "guide"},
        description="Description", base_price_minor=1000, currency="USD",
    )
    text = product_detail_text(product, "en")
    assert "Category: Guides" in text
    assert "Final price: 10.00 USD" in text


def test_long_category_tokens_keep_every_callback_within_telegram_limit() -> None:
    product = SimpleNamespace(
        id=uuid4(), title="Telegram account", base_price_minor=1000, currency="USD"
    )
    keyboard = product_list_keyboard(
        [product], "en", "telegram_account", 100000, 100001, "DZ"
    )
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    ]
    assert f"product:{product.id}:ta:100000:DZ" in callbacks
    assert all(len(value.encode("utf-8")) <= 64 for value in callbacks)


def test_order_history_is_localized_and_displays_only_order_summary() -> None:
    order = SimpleNamespace(
        id=uuid4(), status="PAYMENT_PENDING", product_sku="SKU-1",
        amount_minor=1234, currency="USD", destination_country="DZ",
        payment_status="unpaid", supplier_id=uuid4(),
    )
    arabic = order_history_text([order], "ar")
    english = order_history_text([order], "en")
    assert "أحدث طلباتك" in arabic
    assert "PAYMENT_PENDING" in arabic and "SKU-1" in arabic
    assert "12.34 USD" in english and "DZ" in english
    assert str(order.supplier_id) not in english
    assert "no orders" in order_history_text([], "en").lower()

    many_orders = [
        SimpleNamespace(
            id=uuid4(), status="PAYMENT_PENDING", product_sku=f"SKU-{index}",
            amount_minor=100, currency="USD", destination_country="DZ",
            payment_status="unpaid",
        )
        for index in range(12)
    ]
    recent = order_history_text(many_orders, "en")
    assert "SKU-9" in recent
    assert "SKU-10" not in recent
    assert "SKU-11" not in recent


def test_main_menu_exposes_order_history_in_all_supported_languages() -> None:
    for language in ("en", "ar", "fr"):
        callbacks = [
            button.callback_data
            for row in main_menu_keyboard(language).inline_keyboard
            for button in row
            if button.callback_data
        ]
        assert "menu:orders" in callbacks


def test_order_history_keyboard_uses_stable_order_ids_and_callback_limit() -> None:
    orders = [SimpleNamespace(id=uuid4(), status="PAYMENT_PENDING") for _ in range(10)]
    keyboard = order_history_keyboard(orders, "ar")
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    ]
    assert len([value for value in callbacks if value.startswith("orderview:")]) == 10
    assert "menu:home" in callbacks
    assert all(len(value.encode("utf-8")) <= 64 for value in callbacks)


def test_order_detail_text_shows_status_timeline_without_internal_metadata() -> None:
    order = {
        "id": str(uuid4()),
        "product_sku": "SKU-PRIVATE",
        "destination_country": "DZ",
        "status": "PAYMENT_PENDING",
        "payment_status": "unpaid",
        "amount_minor": 1234,
        "currency": "USD",
        "supplier_id": "must-not-appear",
        "timeline": [
            {"status": "CREATED", "created_at": "2026-12-26T10:00:00+00:00"},
            {"status": "PRICE_VALIDATED", "created_at": "2026-12-26T10:00:01+00:00"},
            {"status": "PAYMENT_PENDING", "created_at": "2026-12-26T10:00:02+00:00"},
        ],
    }
    arabic = order_detail_text(order, "ar")
    english = order_detail_text(order, "en")
    assert "SKU-PRIVATE" in arabic
    assert "بلد الوجهة: DZ" in arabic
    assert "CREATED" in english and "PRICE_VALIDATED" in english
    assert "must-not-appear" not in english
    assert "supplier" not in english.lower()
    callbacks = [
        button.callback_data
        for row in order_detail_keyboard("en").inline_keyboard
        for button in row
    ]
    assert callbacks == ["menu:orders"]


def test_order_confirmation_links_directly_to_owner_scoped_tracking() -> None:
    order_id = str(uuid4())
    keyboard = order_created_keyboard(order_id, "PAYMENT_PENDING", "ar")
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    ]
    assert callbacks == [f"orderview:{order_id}"]
    assert all(len(value.encode("utf-8")) <= 64 for value in callbacks)
