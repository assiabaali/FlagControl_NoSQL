"""Create and delete users and groups, and manage group members."""

from __future__ import annotations

import redis

from api.evaluation import UserNotFoundError
from api.management import GroupNotFoundError


class UserAlreadyExistsError(Exception):
    """Raised when creating a user whose id is already used."""


class GroupAlreadyExistsError(Exception):
    """Raised when creating a group whose name is already used."""


def _require_user(client: redis.Redis, user_id: str) -> None:
    if not client.exists(f"user:{user_id}"):
        raise UserNotFoundError(user_id)


def _require_group(client: redis.Redis, name: str) -> None:
    if not client.sismember("groups:all", name):
        raise GroupNotFoundError(name)


def create_user(
    client: redis.Redis, user_id: str, name: str, plan: str, country: str
) -> None:
    """Create a user, or fail if the id already exists."""
    if client.exists(f"user:{user_id}"):
        raise UserAlreadyExistsError(user_id)
    pipe = client.pipeline()
    pipe.hset(
        f"user:{user_id}",
        mapping={"id": user_id, "name": name, "plan": plan, "country": country},
    )
    pipe.sadd("users:all", user_id)
    pipe.execute()


def update_user(
    client: redis.Redis,
    user_id: str,
    name: str | None = None,
    plan: str | None = None,
    country: str | None = None,
) -> None:
    """Change the fields that are given."""
    _require_user(client, user_id)
    changes = {
        key: value
        for key, value in (("name", name), ("plan", plan), ("country", country))
        if value is not None
    }
    if changes:
        client.hset(f"user:{user_id}", mapping=changes)


def delete_user(client: redis.Redis, user_id: str) -> None:
    """Delete a user and remove them from every group and targeting list."""
    _require_user(client, user_id)
    pipe = client.pipeline()
    pipe.delete(f"user:{user_id}")
    pipe.srem("users:all", user_id)
    for group in client.smembers("groups:all"):
        pipe.srem(f"group:{group}:members", user_id)
    for feature in client.smembers("features:all"):
        pipe.srem(f"feature:{feature}:users", user_id)
        pipe.srem(f"feature:{feature}:blocked", user_id)
    pipe.execute()


def create_group(client: redis.Redis, name: str) -> None:
    """Create an empty group, or fail if the name already exists."""
    if client.sismember("groups:all", name):
        raise GroupAlreadyExistsError(name)
    client.sadd("groups:all", name)


def delete_group(client: redis.Redis, name: str) -> None:
    """Delete a group and stop targeting it in every feature."""
    _require_group(client, name)
    pipe = client.pipeline()
    pipe.delete(f"group:{name}:members")
    pipe.srem("groups:all", name)
    for feature in client.smembers("features:all"):
        pipe.srem(f"feature:{feature}:groups", name)
    pipe.execute()


def add_member(client: redis.Redis, name: str, user_id: str) -> None:
    """Add an existing user to an existing group."""
    _require_group(client, name)
    _require_user(client, user_id)
    client.sadd(f"group:{name}:members", user_id)


def remove_member(client: redis.Redis, name: str, user_id: str) -> None:
    """Remove a user from a group."""
    _require_group(client, name)
    client.srem(f"group:{name}:members", user_id)