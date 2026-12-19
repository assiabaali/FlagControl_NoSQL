"""Write operations on features and their targeting lists."""

from __future__ import annotations

from datetime import UTC, datetime

import redis

from api.evaluation import FeatureNotFoundError, UserNotFoundError

TARGET_FIELDS = ("users", "groups", "blocked")


class FeatureAlreadyExistsError(Exception):
    """Raised when creating a feature whose name is already used."""


class GroupNotFoundError(Exception):
    """Raised when the requested group does not exist."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _bool_text(value: bool) -> str:
    return "true" if value else "false"


def _require_feature(client: redis.Redis, name: str) -> None:
    if not client.exists(f"feature:{name}"):
        raise FeatureNotFoundError(name)


def create_feature(
    client: redis.Redis,
    name: str,
    description: str,
    enabled: bool,
    rollout: int,
) -> None:
    """Create a feature, or fail if the name already exists."""
    if client.exists(f"feature:{name}"):
        raise FeatureAlreadyExistsError(name)
    now = _now()
    pipe = client.pipeline()
    pipe.hset(
        f"feature:{name}",
        mapping={
            "name": name,
            "description": description,
            "enabled": _bool_text(enabled),
            "rollout_percentage": str(rollout),
            "created_at": now,
            "updated_at": now,
        },
    )
    pipe.sadd("features:all", name)
    pipe.execute()


def update_feature(
    client: redis.Redis,
    name: str,
    description: str | None = None,
    enabled: bool | None = None,
    rollout: int | None = None,
) -> None:
    """Change the fields that are given and refresh updated_at."""
    _require_feature(client, name)
    mapping: dict[str, str] = {"updated_at": _now()}
    if description is not None:
        mapping["description"] = description
    if enabled is not None:
        mapping["enabled"] = _bool_text(enabled)
    if rollout is not None:
        mapping["rollout_percentage"] = str(rollout)
    client.hset(f"feature:{name}", mapping=mapping)


def toggle_feature(client: redis.Redis, name: str) -> bool:
    """Flip the on/off switch and return the new state."""
    _require_feature(client, name)
    enabled = client.hget(f"feature:{name}", "enabled") != "true"
    client.hset(
        f"feature:{name}",
        mapping={"enabled": _bool_text(enabled), "updated_at": _now()},
    )
    return enabled


def delete_feature(client: redis.Redis, name: str) -> None:
    """Delete a feature with its targeting lists."""
    _require_feature(client, name)
    pipe = client.pipeline()
    pipe.delete(f"feature:{name}", *(f"feature:{name}:{f}" for f in TARGET_FIELDS))
    pipe.srem("features:all", name)
    pipe.execute()


def add_target(client: redis.Redis, name: str, field: str, value: str) -> None:
    """Add a user or a group to one targeting list of a feature."""
    _require_feature(client, name)
    if field == "groups":
        if not client.sismember("groups:all", value):
            raise GroupNotFoundError(value)
    elif not client.exists(f"user:{value}"):
        raise UserNotFoundError(value)
    client.sadd(f"feature:{name}:{field}", value)
    client.hset(f"feature:{name}", "updated_at", _now())


def remove_target(client: redis.Redis, name: str, field: str, value: str) -> None:
    """Remove a user or a group from one targeting list of a feature."""
    _require_feature(client, name)
    client.srem(f"feature:{name}:{field}", value)
    client.hset(f"feature:{name}", "updated_at", _now())