"""Tests of the pagination on the real list routes of the API."""

import fakeredis
import pytest
from fastapi.testclient import TestClient

from api.main import app, get_redis
from api.pagination import TOTAL_HEADER


@pytest.fixture
def client():
    fake = fakeredis.FakeRedis(decode_responses=True)
    for number in range(1, 13):
        user_id = f"user_{number:02d}"
        fake.hset(
            f"user:{user_id}",
            mapping={
                "id": user_id,
                "name": f"User {number:02d}",
                "plan": "standard",
                "country": "MA",
            },
        )
        fake.sadd("users:all", user_id)
    for name in ("alpha", "bravo", "charlie"):
        fake.hset(
            f"feature:{name}",
            mapping={
                "name": name,
                "description": "",
                "enabled": "true",
                "rollout_percentage": "0",
            },
        )
        fake.sadd("features:all", name)
    for name in ("employees", "premium"):
        fake.sadd("groups:all", name)
    app.dependency_overrides[get_redis] = lambda: fake
    yield TestClient(app)
    app.dependency_overrides.pop(get_redis, None)


def test_users_without_limit_return_everything(client: TestClient) -> None:
    response = client.get("/users")
    assert len(response.json()) == 12
    assert response.headers[TOTAL_HEADER] == "12"


def test_users_page(client: TestClient) -> None:
    response = client.get("/users?limit=5&offset=5")
    assert [user["id"] for user in response.json()] == [
        f"user_{n:02d}" for n in range(6, 11)
    ]
    assert response.headers[TOTAL_HEADER] == "12"


def test_features_page(client: TestClient) -> None:
    response = client.get("/features?limit=2")
    assert [feature["name"] for feature in response.json()] == ["alpha", "bravo"]
    assert response.headers[TOTAL_HEADER] == "3"


def test_groups_page(client: TestClient) -> None:
    response = client.get("/groups?limit=1&offset=1")
    assert [group["name"] for group in response.json()] == ["premium"]
    assert response.headers[TOTAL_HEADER] == "2"