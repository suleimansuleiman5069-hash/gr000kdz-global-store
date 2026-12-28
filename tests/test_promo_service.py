from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.modules.promotions.service import (
    PromoCodeError,
    calculate_discount_minor,
    effective_promo_status,
    normalize_promo_code,
    validate_promo_scope,
)


def test_promo_code_normalization_and_validation():
    assert normalize_promo_code("  welcome_20 ") == "WELCOME_20"
    with pytest.raises(PromoCodeError):
        normalize_promo_code("x!")


def test_percentage_discount_uses_basis_points_and_cap():
    code = SimpleNamespace(
        discount_type="percent",
        discount_value=2000,
        currency="USD",
        min_order_minor=1000,
        max_discount_minor=1500,
    )
    assert calculate_discount_minor(code, order_amount_minor=10000, currency="USD") == 1500


def test_fixed_discount_cannot_break_minimum_payable_floor():
    code = SimpleNamespace(
        discount_type="fixed",
        discount_value=900,
        currency="USD",
        min_order_minor=0,
        max_discount_minor=None,
    )
    with pytest.raises(PromoCodeError):
        calculate_discount_minor(
            code, order_amount_minor=1000, currency="USD", min_payable_minor=200
        )


def test_promo_effective_status_tracks_schedule_expiry_and_usage():
    now = datetime.now(UTC)
    code = SimpleNamespace(
        status="active",
        starts_at=now + timedelta(hours=1),
        expires_at=now + timedelta(days=1),
        max_total_uses=10,
    )
    assert effective_promo_status(code, now=now) == "scheduled"
    code.starts_at = now - timedelta(hours=1)
    assert effective_promo_status(code, now=now, used_count=10) == "exhausted"
    code.expires_at = now - timedelta(seconds=1)
    assert effective_promo_status(code, now=now) == "expired"


def test_promo_scope_restricts_product_country_and_segment():
    code = SimpleNamespace(scope={
        "product_skus": ["DATA-5GB"],
        "countries": ["DZ"],
        "customer_segments": ["new_customer"],
    })
    validate_promo_scope(
        code, product_sku="DATA-5GB", country="dz", customer_segment="new_customer"
    )
    with pytest.raises(PromoCodeError):
        validate_promo_scope(
            code, product_sku="OTHER", country="DZ", customer_segment="new_customer"
        )
