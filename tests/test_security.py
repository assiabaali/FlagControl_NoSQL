"""Tests for API key protection."""

from __future__ import annotations

import os
from collections.abc import Iterator

import fakeredis
import pytest
from fastapi.testclient import TestClient

from api.main import app, get_redis
from api.security import MIN_KEY_LENGTH, ensure_configured, require_api_key

ADMIN = {"X-API-Key": os.environ["API_KEY"]}
READ = {"X-API-Key": os.environ["READ_API_KEY"]}


@pytest.fixture
def secured() -> Iterator[TestClient]:
    """A client where the real key check is active."""
    fake = fakeredis.FakeRedis(decode_responses=True)
    app.dependency_overrides.pop(require_api_key, None)
    app.dependency_overrides[get_redis] = lambda: fake
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_request_without_key_is_refused(secured: TestClient) -> None:
    for response in (secured.get("/features"), secured.post("/features/a/toggle")):
        assert response.status_code == 401
        assert response.json() == {"detail": "Missing or invalid API key"}


def test_wrong_key_is_refused(secured: TestClient) -> None:
    response = secured.get("/features", headers={"X-API-Key": "not-the-key"})
    assert response.status_code == 401


def test_admin_key_can_read_and_write(secured: TestClient) -> None:
    assert secured.get("/features", headers=ADMIN).status_code == 200
    toggle = secured.post("/features/wishlist/toggle", headers=ADMIN)
    assert toggle.status_code in (200, 404)
    created = secured.post("/features", headers=ADMIN, json={"name": "dark_mode"})
    assert created.status_code == 201


def test_read_key_can_only_read(secured: TestClient) -> None:
    assert secured.get("/features", headers=READ).status_code == 200
    for response in (
        secured.post("/features", headers=READ, json={"name": "dark_mode"}),
        secured.post("/features/wishlist/toggle", headers=READ),
        secured.delete("/features/wishlist", headers=READ),
        secured.post("/users", headers=READ, json={"id": "user_90", "name": "X"}),
    ):
        assert response.status_code == 403
        assert response.json() == {"detail": "This key is read-only"}


def test_documentation_stays_public_and_offers_authorize(
    secured: TestClient,
) -> None:
    assert secured.get("/docs").status_code == 200
    schema = secured.get("/openapi.json")
    assert schema.status_code == 200
    schemes = schema.json()["components"]["securitySchemes"]
    assert any(scheme.get("name") == "X-API-Key" for scheme in schemes.values())


def test_api_refuses_to_start_without_a_strong_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="API_KEY"):
        ensure_configured()
    monkeypatch.setenv("API_KEY", "x" * (MIN_KEY_LENGTH - 1))
    with pytest.raises(RuntimeError):
        ensure_configured()
    monkeypatch.setenv("API_KEY", "x" * MIN_KEY_LENGTH)
    ensure_configured()