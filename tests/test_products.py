from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_session
from app.main import app


@pytest.fixture
def product_client():
    product = SimpleNamespace(
        id=uuid4(),
        sku="SKU-PUBLIC-1",
        name="Public catalog item",
        category_id=None,
        price_minor=1250,
        currency="USD",
        status="active",
    )
    result = SimpleNamespace(
        scalars=lambda: SimpleNamespace(all=lambda: [product]),
        scalar_one_or_none=lambda: product,
    )
    session = SimpleNamespace(execute=AsyncMock(return_value=result))

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    with TestClient(app) as client:
        yield client, session, product
    app.dependency_overrides.pop(get_session, None)


def test_public_catalog_returns_only_database_result(product_client) -> None:
    client, session, product = product_client
    response = client.get("/products")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(product.id),
            "sku": product.sku,
            "name": product.name,
            "category_id": None,
            "price_minor": 1250,
            "currency": "USD",
        }
    ]
    session.execute.assert_awaited_once()


def test_public_product_detail_reads_database(product_client) -> None:
    client, _, product = product_client
    response = client.get(f"/products/{product.sku}")

    assert response.status_code == 200
    assert response.json()["sku"] == product.sku


def test_missing_public_product_returns_404(product_client) -> None:
    client, session, _ = product_client
    session.execute.return_value = SimpleNamespace(scalar_one_or_none=lambda: None)

    response = client.get("/products/UNKNOWN")

    assert response.status_code == 404
    assert response.json()["detail"] == "Product not found"
