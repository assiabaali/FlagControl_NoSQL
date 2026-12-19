"""Tests of the feature expiry (Redis TTL)."""

import time

import fakeredis
import pytest
import redis
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from api import audit, expiry
from api.evaluation import FeatureNotFoundError


@pytest.fixture
def fake() -> redis.Redis:
    client = fakeredis.FakeRedis(decode_responses=True)
    client.hset("feature:promo", mapping={"name": "promo", "enabled": "true"})
    client.sadd("features:all", "promo")
    return client


@pytest.fixture
def client(fake: redis.Redis) -> TestClient:
    def get_redis() -> redis.Redis:
        raise AssertionError("must be overridden")

    app = FastAPI()
    app.dependency_overrides[get_redis] = lambda: fake

    @app.exception_handler(FeatureNotFoundError)
    async def not_found(_request, exc: FeatureNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    audit.register_audit(app, get_redis)
    expiry.register_expiry(app, get_redis)
    return TestClient(app)


def test_set_expiry_uses_a_redis_ttl(client: TestClient, fake: redis.Redis) -> None:
    response = client.put("/features/promo/expiry", json={"minutes": 5})
    assert response.status_code == 200
    body = response.json()
    assert 0 < body["seconds_left"] <= 300
    assert body["expires_at"] is not None
    assert 0 < fake.ttl("feature:promo:ttl") <= 300
    assert fake.sismember("features:expiring", "promo")


def test_feature_is_switched_off_when_the_ttl_is_over(
    client: TestClient, fake: redis.Redis
) -> None:
    client.put("/features/promo/expiry", json={"minutes": 5})
    fake.delete("feature:promo:ttl")  # what Redis does at the end of the delay
    client.get("/features/promo/expiry")  # any request applies the expiry
    assert fake.hget("feature:promo", "enabled") == "false"
    assert fake.hget("feature:promo", "expires_at") is None
    assert not fake.sismember("features:expiring", "promo")
    last = audit.read(fake, 1)[0]
    assert last["action"] == "feature_expired"
    assert last["actor"] == "system"
    assert last["target"] == "promo"


def test_real_redis_expiration(client: TestClient, fake: redis.Redis) -> None:
    client.put("/features/promo/expiry", json={"minutes": 5})
    fake.set("feature:promo:ttl", "1", ex=1)  # shorten the delay for the test
    time.sleep(1.2)
    client.get("/features/promo/expiry")
    assert fake.hget("feature:promo", "enabled") == "false"


def test_clear_expiry_keeps_the_feature_on(
    client: TestClient, fake: redis.Redis
) -> None:
    client.put("/features/promo/expiry", json={"minutes": 5})
    body = client.delete("/features/promo/expiry").json()
    assert body["seconds_left"] is None
    assert not fake.exists("feature:promo:ttl")
    client.get("/features/promo/expiry")
    assert fake.hget("feature:promo", "enabled") == "true"


def test_expiry_is_written_in_the_audit_trail(client: TestClient) -> None:
    client.put("/features/promo/expiry", json={"minutes": 30})
    row = client.get("/audit").json()[0]
    assert row["action"] == "expiry_set"
    assert row["detail"] == "30"


def test_unknown_feature_and_bad_duration(client: TestClient) -> None:
    assert client.put("/features/nope/expiry", json={"minutes": 5}).status_code == 404
    assert client.put("/features/promo/expiry", json={"minutes": 0}).status_code == 422


def test_deleted_feature_is_cleaned_up(client: TestClient, fake: redis.Redis) -> None:
    client.put("/features/promo/expiry", json={"minutes": 5})
    fake.delete("feature:promo")
    client.get("/audit")
    assert not fake.sismember("features:expiring", "promo")
    assert not fake.exists("feature:promo:ttl")