"""Tests for feature management, targeting, groups and users."""

from __future__ import annotations

from collections.abc import Iterator

import fakeredis
import pytest
from fastapi.testclient import TestClient

from api.main import app, get_redis
from scripts.init_data import load_all


@pytest.fixture
def fake() -> fakeredis.FakeRedis:
    server = fakeredis.FakeRedis(decode_responses=True)
    load_all(server)
    return server


@pytest.fixture
def client(fake: fakeredis.FakeRedis) -> Iterator[TestClient]:
    app.dependency_overrides[get_redis] = lambda: fake
    yield TestClient(app)
    app.dependency_overrides.clear()


def evaluate(client: TestClient, feature: str, user: str) -> dict:
    response = client.get("/evaluate", params={"feature": feature, "user": user})
    assert response.status_code == 200
    return response.json()


def test_create_feature(client: TestClient, fake: fakeredis.FakeRedis) -> None:
    response = client.post(
        "/features", json={"name": "dark_mode", "description": "Dark theme"}
    )
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "dark_mode"
    assert data["enabled"] is False
    assert data["rollout_percentage"] == 0
    assert fake.sismember("features:all", "dark_mode")
    assert len(client.get("/features").json()) == 7


def test_create_duplicate_returns_409(client: TestClient) -> None:
    response = client.post("/features", json={"name": "wishlist"})
    assert response.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Bad Name"},
        {"name": ""},
        {"name": "ok_name", "rollout_percentage": 150},
        {"name": "ok_name", "rollout_percentage": -1},
    ],
)
def test_invalid_input_returns_422(client: TestClient, body: dict) -> None:
    assert client.post("/features", json=body).status_code == 422


def test_update_feature(client: TestClient) -> None:
    response = client.put(
        "/features/wishlist",
        json={"description": "New text", "enabled": False, "rollout_percentage": 30},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["description"] == "New text"
    assert data["enabled"] is False
    assert data["rollout_percentage"] == 30
    assert client.put("/features/nope", json={"enabled": True}).status_code == 404


def test_update_with_invalid_rollout_returns_422(client: TestClient) -> None:
    response = client.put("/features/wishlist", json={"rollout_percentage": 101})
    assert response.status_code == 422


def test_toggle_flips_and_changes_evaluation(client: TestClient) -> None:
    assert evaluate(client, "promo_banner", "user_05")["active"] is True
    first = client.post("/features/promo_banner/toggle").json()
    assert first == {"name": "promo_banner", "enabled": False}
    result = evaluate(client, "promo_banner", "user_05")
    assert result["active"] is False
    assert result["reason"] == "feature_disabled"
    second = client.post("/features/promo_banner/toggle").json()
    assert second["enabled"] is True


def test_set_rollout_changes_evaluation(client: TestClient) -> None:
    response = client.put(
        "/features/express_delivery/rollout", json={"percentage": 100}
    )
    assert response.status_code == 200
    assert response.json() == {"name": "express_delivery", "rollout_percentage": 100}
    assert evaluate(client, "express_delivery", "user_01")["active"] is True
    bad = client.put("/features/express_delivery/rollout", json={"percentage": 200})
    assert bad.status_code == 422


def test_delete_feature_removes_everything(
    client: TestClient, fake: fakeredis.FakeRedis
) -> None:
    assert client.delete("/features/express_delivery").status_code == 204
    assert client.get("/features/express_delivery").status_code == 404
    assert not fake.sismember("features:all", "express_delivery")
    assert fake.exists("feature:express_delivery:blocked") == 0
    assert client.delete("/features/express_delivery").status_code == 404


def test_target_and_untarget_user(client: TestClient) -> None:
    assert evaluate(client, "wishlist", "user_30")["active"] is False
    response = client.post("/features/wishlist/users", json={"user_id": "user_30"})
    assert response.status_code == 200
    assert "user_30" in response.json()["users"]
    assert evaluate(client, "wishlist", "user_30")["reason"] == "user_targeted"
    removed = client.delete("/features/wishlist/users/user_30")
    assert "user_30" not in removed.json()["users"]
    assert evaluate(client, "wishlist", "user_30")["active"] is False


def test_target_group(client: TestClient) -> None:
    client.post("/features/wishlist/groups", json={"group": "premium"})
    result = evaluate(client, "wishlist", "user_05")
    assert result["active"] is True
    assert result["reason"] == "group_targeted:premium"
    client.delete("/features/wishlist/groups/premium")
    assert evaluate(client, "wishlist", "user_05")["active"] is False


def test_block_and_unblock_user(client: TestClient) -> None:
    client.post("/features/promo_banner/blocked", json={"user_id": "user_05"})
    result = evaluate(client, "promo_banner", "user_05")
    assert result["active"] is False
    assert result["reason"] == "user_blocked"
    client.delete("/features/promo_banner/blocked/user_05")
    assert evaluate(client, "promo_banner", "user_05")["active"] is True


def test_target_unknown_user_or_group_returns_404(client: TestClient) -> None:
    unknown_user = client.post("/features/wishlist/users", json={"user_id": "ghost"})
    assert unknown_user.status_code == 404
    unknown_group = client.post("/features/wishlist/groups", json={"group": "ghosts"})
    assert unknown_group.status_code == 404
    on_unknown_feature = client.post(
        "/features/nope/users", json={"user_id": "user_01"}
    )
    assert on_unknown_feature.status_code == 404


def test_groups_and_users_endpoints(client: TestClient) -> None:
    groups = client.get("/groups").json()
    assert [g["name"] for g in groups] == ["beta_testers", "employees", "premium"]
    assert groups[2]["members_count"] == 12
    members = client.get("/groups/premium").json()["members"]
    assert len(members) == 12
    assert client.get("/groups/nope").status_code == 404
    assert len(client.get("/users").json()) == 50
    assert client.get("/users/user_05").json()["plan"] == "premium"
    assert client.get("/users/nope").status_code == 404


def test_openapi_documentation_is_generated(client: TestClient) -> None:
    assert client.get("/openapi.json").status_code == 200