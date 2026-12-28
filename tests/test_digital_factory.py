from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_digital_factory_write_requires_admin_secret() -> None:
    response = client.post(
        "/digital-factory/drafts",
        json={
            "sku": "dig-guide-001",
            "title": "Intro to Exchange Basics",
            "description": "Educational overview",
            "product_type": "course",
            "license_type": "original",
            "quality_passed": True,
            "rights_cleared": True,
            "base_price_minor": 1999,
        },
    )
    assert response.status_code == 503


def test_digital_factory_publish_requires_admin_secret() -> None:
    response = client.post("/digital-factory/drafts/dig-guide-001/publish")
    assert response.status_code == 503


def test_digital_factory_draft_listing_requires_admin_secret() -> None:
    response = client.get("/digital-factory/drafts")
    assert response.status_code == 503



def test_digital_product_publishability_requires_all_commercial_gates() -> None:
    from types import SimpleNamespace

    from app.modules.digital_factory.router import _is_publishable

    asset = SimpleNamespace(quality_passed=True, rights_cleared=True)
    product = SimpleNamespace(
        base_price_minor=1999,
        product_metadata={
            "pricing_verified": True,
            "pricing_source_offer_id": "offer-verified-001",
            "pricing_verified_cost_reference": "supplier-check-001",
            "availability_verified": True,
            "availability_verification_reference": "market-check-2026-001",
            "availability_scope": "countries",
            "available_countries": ["DZ"],
            "excluded_countries": [],
        },
    )
    assert _is_publishable(product, asset)
    product.product_metadata["pricing_verified"] = False
    assert not _is_publishable(product, asset)
    product.product_metadata["pricing_verified"] = True
    product.product_metadata["available_countries"] = []
    assert not _is_publishable(product, asset)
    product.product_metadata["available_countries"] = ["DZ"]
    asset.rights_cleared = False
    assert not _is_publishable(product, asset)



def test_digital_factory_accepts_software_as_a_rights_gated_digital_product() -> None:
    from app.modules.digital_factory.router import ProductDraft

    draft = ProductDraft(
        sku="soft-001",
        title="Productivity Software",
        product_type="software",
        license_type="commercially_licensed",
    )
    assert draft.product_type == "software"
