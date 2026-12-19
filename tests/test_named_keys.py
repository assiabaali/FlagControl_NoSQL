"""Tests of the named admin keys: who made a change is read from the key used."""

import fakeredis
import pytest
import redis
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from api import audit, security

ASSIA_KEY = "assia-key-0123456789abcdef"
AHMAD_KEY = "ahmad-key-0123456789abcdef"
OLD_KEY = "legacy-key-0123456789abcdef"
READ_KEY = "read-key-0123456789abcdef"


@pytest.fixture(autouse=True)
def keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_KEYS", f"assia:{ASSIA_KEY},ahmad:{AHMAD_KEY}")
    monkeypatch.setenv("API_KEY", OLD_KEY)
    monkeypatch.setenv("READ_API_KEY", READ_KEY)


@pytest.fixture
def fake() -> redis.Redis:
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def client(fake: redis.Redis) -> TestClient:
    def get_redis() -> redis.Redis:
        raise AssertionError("must be overridden")

    app = FastAPI(dependencies=[Depends(security.require_api_key)])
    app.dependency_overrides[get_redis] = lambda: fake
    audit.register_audit(app, get_redis)

    @app.post("/features/{name}/toggle")
    def toggle(name: str) -> dict:
        return {"ok": True}

    return TestClient(app)


def last_actor(client: TestClient, key: str) -> str:
    return client.get("/audit", headers={"X-API-Key": key}).json()[0]["actor"]


def test_each_key_gives_its_own_name(client: TestClient) -> None:
    client.post("/features/promo/toggle", headers={"X-API-Key": ASSIA_KEY})
    assert last_actor(client, ASSIA_KEY) == "assia"
    client.post("/features/promo/toggle", headers={"X-API-Key": AHMAD_KEY})
    assert last_actor(client, ASSIA_KEY) == "ahmad"


def test_old_single_key_is_called_admin(client: TestClient) -> None:
    client.post("/features/promo/toggle", headers={"X-API-Key": OLD_KEY})
    assert last_actor(client, OLD_KEY) == "admin"


def test_a_fake_actor_header_is_ignored(client: TestClient) -> None:
    client.post(
        "/features/promo/toggle",
        headers={"X-API-Key": ASSIA_KEY, "X-Actor": "ahmad"},
    )
    assert last_actor(client, ASSIA_KEY) == "assia"


def test_unknown_key_is_refused_and_not_logged(
    client: TestClient, fake: redis.Redis
) -> None:
    response = client.post("/features/promo/toggle", headers={"X-API-Key": "nope"})
    assert response.status_code == 401
    assert fake.xlen(audit.STREAM_KEY) == 0


def test_read_key_can_read_but_not_change(
    client: TestClient, fake: redis.Redis
) -> None:
    assert client.get("/audit", headers={"X-API-Key": READ_KEY}).status_code == 200
    response = client.post("/features/promo/toggle", headers={"X-API-Key": READ_KEY})
    assert response.status_code == 403
    assert fake.xlen(audit.STREAM_KEY) == 0


def test_names_are_lowercased_and_listed() -> None:
    assert security.admin_keys() == {
        "assia": ASSIA_KEY,
        "ahmad": AHMAD_KEY,
        "admin": OLD_KEY,
    }


@pytest.mark.parametrize(
    "value",
    ["assia", "Assia Ben:" + ASSIA_KEY, "assia:short", f"a:{ASSIA_KEY},a:{AHMAD_KEY}"],
)
def test_bad_admin_keys_stop_the_start(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("ADMIN_KEYS", value)
    with pytest.raises(RuntimeError):
        security.ensure_configured()


def test_start_needs_at_least_one_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_KEYS", "")
    monkeypatch.setenv("API_KEY", "")
    with pytest.raises(RuntimeError):
        security.ensure_configured()


def test_old_key_alone_still_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_KEYS", "")
    security.ensure_configured()