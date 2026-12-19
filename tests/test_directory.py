"""Tests for user and group management, using an in-memory fake Redis."""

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


def test_create_user(client: TestClient, fake: fakeredis.FakeRedis) -> None:
    body = {"id": "user_51", "name": "Sara Alami", "plan": "premium", "country": "FR"}
    response = client.post("/users", json=body)
    assert response.status_code == 201
    assert response.json() == body
    assert fake.sismember("users:all", "user_51")
    assert len(client.get("/users").json()) == 51


def test_create_user_defaults(client: TestClient) -> None:
    response = client.post("/users", json={"id": "user_52", "name": "Omar"})
    assert response.status_code == 201
    assert response.json()["plan"] == "standard"
    assert response.json()["country"] == "MA"


def test_create_duplicate_user_returns_409(client: TestClient) -> None:
    response = client.post("/users", json={"id": "user_05", "name": "Again"})
    assert response.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"id": "bad id", "name": "X"},
        {"id": "user_60", "name": ""},
        {"id": "user_60", "name": "X", "plan": "gold"},
        {"id": "user_60", "name": "X", "country": "ma"},
    ],
)
def test_invalid_user_returns_422(client: TestClient, body: dict) -> None:
    assert client.post("/users", json=body).status_code == 422


def test_update_user(client: TestClient) -> None:
    response = client.put("/users/user_30", json={"plan": "premium", "country": "ES"})
    assert response.status_code == 200
    assert response.json()["plan"] == "premium"
    assert response.json()["country"] == "ES"
    assert response.json()["name"] == "User 30"
    assert client.put("/users/nobody", json={"plan": "premium"}).status_code == 404


def test_delete_user_removes_every_trace(
    client: TestClient, fake: fakeredis.FakeRedis
) -> None:
    client.post("/features/wishlist/users", json={"user_id": "user_05"})
    client.post("/features/wishlist/blocked", json={"user_id": "user_05"})
    assert client.delete("/users/user_05").status_code == 204
    assert client.get("/users/user_05").status_code == 404
    assert not fake.sismember("users:all", "user_05")
    assert not fake.sismember("group:premium:members", "user_05")
    wishlist = client.get("/features/wishlist").json()
    assert "user_05" not in wishlist["users"]
    assert "user_05" not in wishlist["blocked"]
    assert client.get("/groups/premium").json()["members"].count("user_05") == 0
    assert len(client.get("/groups/premium").json()["members"]) == 11
    assert client.delete("/users/user_05").status_code == 404
    assert (
        client.get("/evaluate", params={"feature": "wishlist", "user": "user_05"})
    ).status_code == 404


def test_delete_user_updates_impact(client: TestClient) -> None:
    before = client.get("/features/promo_banner/impact").json()
    client.delete("/users/user_05")
    after = client.get("/features/promo_banner/impact").json()
    assert after["total_users"] == before["total_users"] - 1
    assert after["active_users"] == before["active_users"] - 1


def test_create_group(client: TestClient) -> None:
    response = client.post("/groups", json={"name": "vip"})
    assert response.status_code == 201
    assert response.json() == {"name": "vip", "members": []}
    names = [group["name"] for group in client.get("/groups").json()]
    assert "vip" in names
    assert client.get("/groups/vip").json()["members"] == []


def test_create_duplicate_or_invalid_group(client: TestClient) -> None:
    assert client.post("/groups", json={"name": "premium"}).status_code == 409
    assert client.post("/groups", json={"name": "Bad Name"}).status_code == 422


def test_add_and_remove_members(client: TestClient) -> None:
    client.post("/groups", json={"name": "vip"})
    added = client.post("/groups/vip/members", json={"user_id": "user_30"})
    assert added.status_code == 200
    assert added.json()["members"] == ["user_30"]
    client.post("/groups/vip/members", json={"user_id": "user_31"})
    assert client.get("/groups/vip").json()["members"] == ["user_30", "user_31"]
    removed = client.delete("/groups/vip/members/user_30")
    assert removed.json()["members"] == ["user_31"]


def test_members_of_unknown_group_or_user_return_404(client: TestClient) -> None:
    client.post("/groups", json={"name": "vip"})
    unknown_user = client.post("/groups/vip/members", json={"user_id": "ghost"})
    assert unknown_user.status_code == 404
    unknown_group = client.post("/groups/ghosts/members", json={"user_id": "user_01"})
    assert unknown_group.status_code == 404
    assert client.delete("/groups/ghosts/members/user_01").status_code == 404


def test_new_group_can_be_targeted(client: TestClient) -> None:
    client.post("/groups", json={"name": "vip"})
    client.post("/groups/vip/members", json={"user_id": "user_30"})
    client.post("/features/wishlist/groups", json={"group": "vip"})
    result = evaluate(client, "wishlist", "user_30")
    assert result["active"] is True
    assert result["reason"] == "group_targeted:vip"
    assert evaluate(client, "wishlist", "user_31")["active"] is False


def test_delete_group_stops_targeting(
    client: TestClient, fake: fakeredis.FakeRedis
) -> None:
    client.post("/groups", json={"name": "vip"})
    client.post("/groups/vip/members", json={"user_id": "user_30"})
    client.post("/features/wishlist/groups", json={"group": "vip"})
    assert client.delete("/groups/vip").status_code == 204
    assert client.get("/groups/vip").status_code == 404
    assert "vip" not in client.get("/features/wishlist").json()["groups"]
    assert fake.exists("group:vip:members") == 0
    assert evaluate(client, "wishlist", "user_30")["active"] is False
    assert client.delete("/groups/vip").status_code == 404


def test_delete_existing_group_updates_features(client: TestClient) -> None:
    assert client.delete("/groups/premium").status_code == 204
    assert client.get("/features/promo_banner").json()["groups"] == []
    assert evaluate(client, "promo_banner", "user_05")["active"] is False