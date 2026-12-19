"""Tests of the live events (Redis Pub/Sub relayed as Server-Sent Events)."""

import json
from collections.abc import Iterator

import fakeredis
import pytest
import redis
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import audit, events
from api.expiry import EXPIRING_SET, marker_key


@pytest.fixture
def fake() -> redis.Redis:
    return fakeredis.FakeRedis(decode_responses=True)


def read_event(stream: Iterator[str]) -> dict[str, str]:
    """Next `data:` line of the stream, as a dict (comments are skipped)."""
    for chunk in stream:
        if chunk.startswith("data:"):
            return json.loads(chunk.removeprefix("data:").strip())
    raise AssertionError("the stream ended")


def test_a_recorded_change_is_published(fake: redis.Redis) -> None:
    stream = events.event_stream(fake, poll=0.05)
    assert next(stream).startswith(": connected")  # subscribed from now on
    audit.record(fake, {"action": "feature_toggled", "target": "promo", "detail": ""})
    assert read_event(stream) == {"action": "feature_toggled", "target": "promo"}
    stream.close()


def test_the_message_does_not_carry_the_detail(fake: redis.Redis) -> None:
    stream = events.event_stream(fake, poll=0.05)
    next(stream)
    entry = {"action": "user_targeted", "target": "promo", "detail": "user_05"}
    audit.record(fake, entry, actor="assia")
    assert "user_05" not in json.dumps(read_event(stream))
    stream.close()


def test_changes_before_the_subscription_are_not_replayed(fake: redis.Redis) -> None:
    audit.record(fake, {"action": "feature_toggled", "target": "old", "detail": ""})
    stream = events.event_stream(fake, poll=0.05)
    next(stream)
    audit.record(fake, {"action": "feature_toggled", "target": "new", "detail": ""})
    assert read_event(stream)["target"] == "new"
    stream.close()


def test_the_stream_sends_keep_alive_comments(fake: redis.Redis) -> None:
    stream = events.event_stream(fake, ping_every=0.1, poll=0.05)
    assert next(stream).startswith(": connected")
    assert next(stream) == ": ping\n\n"
    stream.close()


def test_a_connected_client_applies_due_expiries(fake: redis.Redis) -> None:
    fake.hset("feature:promo", mapping={"enabled": "true", "rollout_percentage": "1"})
    fake.sadd(EXPIRING_SET, "promo")  # no marker key: its delay is over
    assert not fake.exists(marker_key("promo"))
    stream = events.event_stream(fake, sweep_every=0.05, poll=0.05)
    next(stream)
    assert read_event(stream) == {"action": "feature_expired", "target": "promo"}
    assert fake.hget("feature:promo", "enabled") == "false"
    stream.close()


def test_events_route_streams_server_sent_events(
    fake: redis.Redis, monkeypatch: pytest.MonkeyPatch
) -> None:
    def finite_stream(client: redis.Redis) -> Iterator[str]:
        yield ": connected\n\n"
        yield 'data: {"action": "feature_toggled", "target": "promo"}\n\n'

    monkeypatch.setattr(events, "event_stream", finite_stream)

    def get_redis() -> redis.Redis:
        raise AssertionError("must be overridden")

    app = FastAPI()
    app.dependency_overrides[get_redis] = lambda: fake
    events.register_events(app, get_redis)
    response = TestClient(app).get("/events")
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "feature_toggled" in response.text