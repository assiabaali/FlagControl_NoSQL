"""Tests for the evaluation rules, using an in-memory fake Redis."""

from __future__ import annotations

from collections.abc import Iterator

import fakeredis
import pytest
from fastapi.testclient import TestClient

from api.evaluation import rollout_number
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


def active_users(client: TestClient, feature: str) -> set[str]:
    return {
        f"user_{n:02d}"
        for n in range(1, 51)
        if evaluate(client, feature, f"user_{n:02d}")["active"]
    }


def test_rollout_number_is_stable_and_in_range() -> None:
    first = rollout_number("user_05", "express_delivery")
    assert first == rollout_number("user_05", "express_delivery")
    assert 0 <= first <= 99


def test_group_targeting(client: TestClient) -> None:
    premium = evaluate(client, "promo_banner", "user_05")
    assert premium["active"] is True
    assert premium["reason"] == "group_targeted:premium"
    standard = evaluate(client, "promo_banner", "user_30")
    assert standard["active"] is False
    assert standard["reason"] == "outside_rollout"


def test_user_targeting(client: TestClient) -> None:
    targeted = evaluate(client, "customer_reviews", "user_21")
    assert targeted["active"] is True
    assert targeted["reason"] == "user_targeted"
    other = evaluate(client, "customer_reviews", "user_22")
    assert other["active"] is False


def test_blocked_user_never_sees_feature(
    client: TestClient, fake: fakeredis.FakeRedis
) -> None:
    fake.hset("feature:express_delivery", "rollout_percentage", "100")
    blocked = evaluate(client, "express_delivery", "user_22")
    assert blocked["active"] is False
    assert blocked["reason"] == "user_blocked"
    assert evaluate(client, "express_delivery", "user_01")["active"] is True


def test_disabled_feature_is_inactive_for_everyone(
    client: TestClient, fake: fakeredis.FakeRedis
) -> None:
    fake.hset("feature:promo_banner", "enabled", "false")
    result = evaluate(client, "promo_banner", "user_05")
    assert result["active"] is False
    assert result["reason"] == "feature_disabled"


def test_rollout_is_stable_and_only_grows(
    client: TestClient, fake: fakeredis.FakeRedis
) -> None:
    fake.hset("feature:express_delivery", "rollout_percentage", "10")
    at_10 = active_users(client, "express_delivery")
    assert at_10 == active_users(client, "express_delivery")
    fake.hset("feature:express_delivery", "rollout_percentage", "50")
    at_50 = active_users(client, "express_delivery")
    assert at_10 <= at_50
    assert len(at_50) > len(at_10)


def test_everyone_except_blocked_at_100_percent(
    client: TestClient, fake: fakeredis.FakeRedis
) -> None:
    fake.hset("feature:express_delivery", "rollout_percentage", "100")
    assert len(active_users(client, "express_delivery")) == 49
    assert len(active_users(client, "advanced_filters")) == 50


def test_evaluate_all_features_for_one_user(client: TestClient) -> None:
    data = client.get("/evaluate/user/user_05").json()
    assert data["user"] == "user_05"
    assert len(data["features"]) == 6
    assert data["features"]["promo_banner"]["active"] is True
    assert data["features"]["advanced_filters"]["active"] is True


def test_impact(client: TestClient, fake: fakeredis.FakeRedis) -> None:
    fake.hset("feature:express_delivery", "rollout_percentage", "100")
    data = client.get("/features/express_delivery/impact").json()
    assert data["total_users"] == 50
    assert data["active_users"] == 49
    assert data["percentage"] == 98.0


def test_unknown_feature_or_user_returns_404(client: TestClient) -> None:
    unknown_feature = client.get(
        "/evaluate", params={"feature": "nope", "user": "user_01"}
    )
    assert unknown_feature.status_code == 404
    unknown_user = client.get(
        "/evaluate", params={"feature": "wishlist", "user": "nobody"}
    )
    assert unknown_user.status_code == 404