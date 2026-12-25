from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_digital_factory_requires_quality_gates() -> None:
    sku = "dig-guide-001"
    create = client.post(
        "/digital-factory/drafts",
        json={
            "sku": sku,
            "title": "Intro to Exchange Basics",
            "description": "Educational overview",
            "product_type": "course",
            "license_type": "original",
            "quality_passed": False,
            "rights_cleared": False,
            "base_price_minor": 1999,
        },
    )
    assert create.status_code == 201
    blocked = client.post(f"/digital-factory/drafts/{sku}/publish")
    assert blocked.status_code == 422


def test_digital_factory_blocks_internal_content() -> None:
    sku = "dig-bad-001"
    client.post(
        "/digital-factory/drafts",
        json={
            "sku": sku,
            "title": "Internal admin-tool export",
            "description": "supplier-secret dump",
            "product_type": "script",
            "license_type": "original",
            "quality_passed": True,
            "rights_cleared": True,
            "base_price_minor": 999,
        },
    )
    resp = client.post(f"/digital-factory/drafts/{sku}/publish")
    assert resp.status_code == 422
