"""Tests of the audit trail (Redis Stream `audit:log`)."""

from datetime import UTC, datetime, timedelta

import fakeredis
import pytest
import redis
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.testclient import TestClient

from api import audit


def deny_without_key(request: Request, x_api_key: str = Header(default="")) -> None:
    """Stand-in for the real key check: the key is also the name of the actor."""
    if x_api_key not in {"secret", "assia-key"}:
        raise HTTPException(status_code=401, detail="Invalid API key")
    request.state.actor = "assia" if x_api_key == "assia-key" else "admin"


@pytest.fixture
def fake() -> redis.Redis:
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def client(fake: redis.Redis) -> TestClient:
    def get_redis() -> redis.Redis:
        raise AssertionError("must be overridden")

    app = FastAPI(dependencies=[Depends(deny_without_key)])
    app.dependency_overrides[get_redis] = lambda: fake
    audit.register_audit(app, get_redis)

    @app.put("/features/{name}/rollout")
    def rollout(name: str, body: dict) -> dict:
        return {"ok": True}

    @app.post("/features/{name}/users")
    def target(name: str, body: dict) -> dict:
        return {"ok": True}

    @app.delete("/features/{name}")
    def delete(name: str) -> dict:
        return {"ok": True}

    @app.get("/features/{name}")
    def read_one(name: str) -> dict:
        return {"ok": True}

    @app.delete("/features/{name}/missing", status_code=404)
    def missing(name: str) -> dict:
        return {}

    return TestClient(app, headers={"x-api-key": "secret"})


def test_changes_are_logged_newest_first(client: TestClient) -> None:
    client.put("/features/promo/rollout", json={"percentage": 40})
    client.post(
        "/features/promo/users",
        json={"user_id": "user_05"},
        headers={"x-api-key": "assia-key"},
    )
    client.delete("/features/promo")
    rows = client.get("/audit").json()
    assert [row["action"] for row in rows] == [
        "feature_deleted",
        "user_targeted",
        "rollout_changed",
    ]
    assert rows[1]["actor"] == "assia"
    assert rows[1]["detail"] == "user_05"
    assert rows[2]["target"] == "promo"
    assert rows[2]["detail"] == "40"


def test_entries_are_stored_in_a_redis_stream(
    client: TestClient, fake: redis.Redis
) -> None:
    client.put("/features/promo/rollout", json={"percentage": 40})
    assert fake.type(audit.STREAM_KEY) == "stream"
    assert fake.xlen(audit.STREAM_KEY) == 1


def test_reads_and_failed_calls_are_not_logged(client: TestClient) -> None:
    client.get("/features/promo")
    client.delete("/features/promo/missing")
    assert client.get("/audit").json() == []


def test_limit_is_respected(client: TestClient) -> None:
    for percentage in range(5):
        client.put("/features/promo/rollout", json={"percentage": percentage})
    assert len(client.get("/audit?limit=2").json()) == 2


def test_audit_route_requires_the_api_key(client: TestClient) -> None:
    anonymous = TestClient(client.app)
    assert anonymous.get("/audit").status_code == 401


def test_describe_ignores_unknown_routes() -> None:
    assert audit.describe("GET", "/features", {}) is None
    assert audit.describe("POST", "/unknown", {}) is None


def make_changes(client: TestClient) -> None:
    """Five changes: three by admin on promo, two by assia on wishlist."""
    client.put("/features/promo/rollout", json={"percentage": 10})
    client.put("/features/promo/rollout", json={"percentage": 20})
    client.delete("/features/promo")
    assia = {"x-api-key": "assia-key"}
    client.post("/features/wishlist/users", json={"user_id": "user_05"}, headers=assia)
    client.post("/features/wishlist/users", json={"user_id": "user_07"}, headers=assia)


def test_filter_by_actor(client: TestClient) -> None:
    make_changes(client)
    response = client.get("/audit?actor=assia")
    assert {row["actor"] for row in response.json()} == {"assia"}
    assert response.headers["X-Total-Count"] == "2"


def test_filter_by_action_and_target(client: TestClient) -> None:
    make_changes(client)
    rows = client.get("/audit?action=rollout_changed&target=promo").json()
    assert [row["detail"] for row in rows] == ["20", "10"]
    assert client.get("/audit?action=rollout_changed&target=wishlist").json() == []


def test_text_search_looks_in_every_column(client: TestClient) -> None:
    make_changes(client)
    assert len(client.get("/audit?q=USER_07").json()) == 1
    assert len(client.get("/audit?q=promo").json()) == 3


def test_filters_can_be_combined(client: TestClient) -> None:
    make_changes(client)
    rows = client.get("/audit?actor=admin&q=rollout").json()
    assert len(rows) == 2


def test_pages_with_the_total_in_a_header(client: TestClient) -> None:
    make_changes(client)
    first = client.get("/audit?limit=2&offset=0")
    last = client.get("/audit?limit=2&offset=4")
    assert len(first.json()) == 2
    assert first.headers["X-Total-Count"] == "5"
    assert len(last.json()) == 1
    everything = [row["id"] for row in client.get("/audit?limit=5").json()]
    paged: list[str] = []
    for offset in (0, 2, 4):
        page = client.get(f"/audit?limit=2&offset={offset}").json()
        paged += [row["id"] for row in page]
    assert paged == everything


def test_period_filter_uses_whole_days(client: TestClient) -> None:
    make_changes(client)
    today = datetime.now(UTC).date()
    tomorrow = (today + timedelta(days=1)).isoformat()
    yesterday = (today - timedelta(days=1)).isoformat()
    assert len(client.get(f"/audit?since={today.isoformat()}").json()) == 5
    assert len(client.get(f"/audit?until={today.isoformat()}").json()) == 5
    assert client.get(f"/audit?since={tomorrow}").json() == []
    assert client.get(f"/audit?until={yesterday}").json() == []


def test_bad_date_is_refused(client: TestClient) -> None:
    assert client.get("/audit?since=15/12/2026").status_code == 422


def test_facets_list_the_values_of_the_log(client: TestClient) -> None:
    make_changes(client)
    assert client.get("/audit/facets").json() == {
        "actors": ["admin", "assia"],
        "actions": [
            "feature_deleted",
            "rollout_changed",
            "user_targeted",
        ],
        "targets": ["promo", "wishlist"],
    }