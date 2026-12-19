"""Tests for the read-only endpoints, using an in-memory fake Redis."""

from __future__ import annotations

from collections.abc import Iterator

import fakeredis
import pytest
from fastapi.testclient import TestClient

from api.main import app, get_redis
from scripts.init_data import load_all


@pytest.fixture
def client() -> Iterator[TestClient]:
    fake = fakeredis.FakeRedis(decode_responses=True)
    load_all(fake)
    app.dependency_overrides[get_redis] = lambda: fake
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "redis": True}


def test_list_features_returns_six(client: TestClient) -> None:
    response = client.get("/features")
    assert response.status_code == 200
    names = [feature["name"] for feature in response.json()]
    assert len(names) == 6
    assert "express_delivery" in names


def test_feature_detail_has_targeting(client: TestClient) -> None:
    data = client.get("/features/express_delivery").json()
    assert data["enabled"] is True
    assert data["rollout_percentage"] == 10
    assert data["blocked"] == ["user_22"]
    promo = client.get("/features/promo_banner").json()
    assert promo["groups"] == ["premium"]


def test_unknown_feature_returns_404(client: TestClient) -> None:
    response = client.get("/features/does_not_exist")
    assert response.status_code == 404