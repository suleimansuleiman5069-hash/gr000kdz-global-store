from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import get_session
from app.main import app

client = TestClient(app)


def test_readiness_reports_database_available() -> None:
    session = SimpleNamespace(execute=AsyncMock())

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = client.get("/health/ready")
    finally:
        app.dependency_overrides.pop(get_session, None)

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
    session.execute.assert_awaited_once()


def test_readiness_fails_closed_when_database_is_unavailable() -> None:
    session = SimpleNamespace(execute=AsyncMock(side_effect=SQLAlchemyError("offline")))

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = client.get("/health/ready")
    finally:
        app.dependency_overrides.pop(get_session, None)

    assert response.status_code == 503
    assert response.json() == {"detail": "database unavailable"}


def test_liveness_does_not_claim_database_readiness() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
