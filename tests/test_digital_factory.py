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
