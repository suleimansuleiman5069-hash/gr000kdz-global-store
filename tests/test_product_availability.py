from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.modules.products.router import ProductAvailabilityUpdate
from app.modules.products.service import (
    is_product_available,
    normalize_country_code,
)


def product(metadata):
    return SimpleNamespace(product_metadata=metadata)


def test_unverified_or_unknown_availability_is_never_customer_visible() -> None:
    assert not is_product_available(product({}), "DZ")
    assert not is_product_available(product({"availability_scope": "worldwide"}), "DZ")
    assert not is_product_available(
        product({"availability_verified": True, "availability_scope": "unknown"}), "DZ"
    )


def test_verified_worldwide_product_is_visible_without_country() -> None:
    item = product({
        "availability_verified": True,
        "availability_scope": "worldwide",
        "available_countries": [],
        "excluded_countries": [],
    })
    assert is_product_available(item)
    assert is_product_available(item, "dz")


def test_worldwide_exclusions_require_a_known_destination() -> None:
    item = product({
        "availability_verified": True,
        "availability_scope": "worldwide",
        "excluded_countries": ["US"],
    })
    assert not is_product_available(item)
    assert not is_product_available(item, "us")
    assert is_product_available(item, "DZ")


def test_country_limited_product_requires_matching_country() -> None:
    item = product({
        "availability_verified": True,
        "availability_scope": "countries",
        "available_countries": ["DZ", "FR"],
    })
    assert not is_product_available(item)
    assert is_product_available(item, "dz")
    assert is_product_available(item, "FR")
    assert not is_product_available(item, "US")


def test_country_codes_are_normalized_and_validated() -> None:
    assert normalize_country_code(" dz ") == "DZ"
    assert normalize_country_code(None) is None
    with pytest.raises(ValueError):
        normalize_country_code("DZA")


def test_verified_country_scope_requires_a_nonempty_allow_list() -> None:
    with pytest.raises(ValidationError):
        ProductAvailabilityUpdate(
            availability_verified=True,
            availability_scope="countries",
            available_countries=[],
        )


def test_availability_update_normalizes_country_codes() -> None:
    payload = ProductAvailabilityUpdate(
        availability_verified=True,
        availability_scope="countries",
        available_countries=["dz", "fr"],
    )
    assert payload.available_countries == ["DZ", "FR"]


def test_availability_update_rejects_conflicting_country_lists() -> None:
    with pytest.raises(ValidationError):
        ProductAvailabilityUpdate(
            availability_verified=True,
            availability_scope="countries",
            available_countries=["DZ"],
            excluded_countries=["dz"],
        )


def test_worldwide_scope_does_not_accept_an_allow_list() -> None:
    with pytest.raises(ValidationError):
        ProductAvailabilityUpdate(
            availability_verified=True,
            availability_scope="worldwide",
            available_countries=["DZ"],
        )
