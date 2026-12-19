"""Temporary features: a feature can switch itself off after a delay (Redis TTL).

Keys used:
- `feature:{name}:ttl`  String with an EXPIRE: it exists while the feature is alive
- `feature:{name}` field `expires_at`  ISO date shown in the console
- `features:expiring`  Set of the features that have a pending expiry

When the `:ttl` key disappears (Redis deleted it at the end of the delay), the next
API call turns the feature off and writes the event in the audit stream.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import redis
from fastapi import Depends, FastAPI, Request
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware

from api import audit
from api.evaluation import FeatureNotFoundError

EXPIRING_SET = "features:expiring"
MAX_MINUTES = 60 * 24 * 30


class ExpiryUpdate(BaseModel):
    """Body of PUT /features/{name}/expiry."""

    minutes: int = Field(ge=1, le=MAX_MINUTES)


def marker_key(name: str) -> str:
    return f"feature:{name}:ttl"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def set_expiry(client: redis.Redis, name: str, minutes: int) -> str:
    """Make a feature expire after `minutes` (EXPIRE on a marker key)."""
    if not client.exists(f"feature:{name}"):
        raise FeatureNotFoundError(name)
    expires_at = (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat(
        timespec="seconds"
    )
    pipe = client.pipeline()
    pipe.set(marker_key(name), "1", ex=minutes * 60)
    pipe.hset(f"feature:{name}", "expires_at", expires_at)
    pipe.sadd(EXPIRING_SET, name)
    pipe.execute()
    return expires_at


def clear_expiry(client: redis.Redis, name: str) -> None:
    """Remove the pending expiry of a feature."""
    if not client.exists(f"feature:{name}"):
        raise FeatureNotFoundError(name)
    pipe = client.pipeline()
    pipe.delete(marker_key(name))
    pipe.hdel(f"feature:{name}", "expires_at")
    pipe.srem(EXPIRING_SET, name)
    pipe.execute()


def get_expiry(client: redis.Redis, name: str) -> dict[str, Any]:
    """Expiry date and remaining seconds (TTL) of a feature."""
    if not client.exists(f"feature:{name}"):
        raise FeatureNotFoundError(name)
    seconds = client.ttl(marker_key(name))
    if seconds is None or seconds < 0:
        return {"feature": name, "expires_at": None, "seconds_left": None}
    return {
        "feature": name,
        "expires_at": client.hget(f"feature:{name}", "expires_at"),
        "seconds_left": seconds,
    }


def expire_due_features(client: redis.Redis) -> list[str]:
    """Switch off the features whose delay is over. Returns their names."""
    expired = []
    for name in client.smembers(EXPIRING_SET):
        if not client.exists(f"feature:{name}"):
            client.srem(EXPIRING_SET, name)  # feature deleted meanwhile
            client.delete(marker_key(name))
            continue
        if client.exists(marker_key(name)):
            continue
        if not client.srem(EXPIRING_SET, name):
            continue  # another request already handled it
        pipe = client.pipeline()
        pipe.hset(f"feature:{name}", mapping={"enabled": "false", "updated_at": _now()})
        pipe.hdel(f"feature:{name}", "expires_at")
        pipe.execute()
        entry = {"action": "feature_expired", "target": name, "detail": "TTL elapsed"}
        audit.record(client, entry, actor="system")
        expired.append(name)
    return expired


class ExpirationMiddleware(BaseHTTPMiddleware):
    """Before each request, apply the expiries that are due."""

    def __init__(self, app: Any, client_factory: Callable[[], redis.Redis]) -> None:
        super().__init__(app)
        self.client_factory = client_factory

    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        overrides = request.app.dependency_overrides
        factory = overrides.get(self.client_factory, self.client_factory)
        try:
            expire_due_features(factory())
        except redis.RedisError:
            pass  # the real request will report the Redis problem itself
        return await call_next(request)


def register_expiry(app: FastAPI, get_redis: Callable[[], redis.Redis]) -> None:
    """Plug the expiry into the app: the middleware and the three routes."""
    app.add_middleware(ExpirationMiddleware, client_factory=get_redis)

    @app.get("/features/{name}/expiry")
    def read_expiry(
        name: str,
        client: redis.Redis = Depends(get_redis),  # noqa: B008
    ) -> dict[str, Any]:
        """Remaining time before a feature switches itself off."""
        return get_expiry(client, name)

    @app.put("/features/{name}/expiry")
    def put_expiry(
        name: str,
        body: ExpiryUpdate,
        client: redis.Redis = Depends(get_redis),  # noqa: B008
    ) -> dict[str, Any]:
        """Make a feature expire after a number of minutes."""
        set_expiry(client, name, body.minutes)
        return get_expiry(client, name)

    @app.delete("/features/{name}/expiry")
    def delete_expiry(
        name: str,
        client: redis.Redis = Depends(get_redis),  # noqa: B008
    ) -> dict[str, Any]:
        """Remove the expiry of a feature."""
        clear_expiry(client, name)
        return get_expiry(client, name)