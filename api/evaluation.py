"""Decision logic: is a feature active for a user, and why."""

from __future__ import annotations

import zlib
from typing import Any

import redis


class FeatureNotFoundError(Exception):
    """Raised when the requested feature does not exist."""


class UserNotFoundError(Exception):
    """Raised when the requested user does not exist."""


def rollout_number(user_id: str, feature_name: str) -> int:
    """Return a stable number from 0 to 99 for a user and a feature.

    Python's built-in hash() changes at every restart, so crc32 is used instead.
    """
    return zlib.crc32(f"{user_id}:{feature_name}".encode()) % 100


def _load_feature(client: redis.Redis, name: str) -> dict[str, str]:
    feature = client.hgetall(f"feature:{name}")
    if not feature:
        raise FeatureNotFoundError(name)
    return feature


def _check_user(client: redis.Redis, user_id: str) -> None:
    if not client.exists(f"user:{user_id}"):
        raise UserNotFoundError(user_id)


def _decide(
    client: redis.Redis, name: str, user_id: str, feature: dict[str, str]
) -> tuple[bool, str]:
    """Apply the rules in order and return (active, reason)."""
    if feature.get("enabled") != "true":
        return False, "feature_disabled"
    if client.sismember(f"feature:{name}:blocked", user_id):
        return False, "user_blocked"
    if client.sismember(f"feature:{name}:users", user_id):
        return True, "user_targeted"
    for group in sorted(client.smembers(f"feature:{name}:groups")):
        if client.sismember(f"group:{group}:members", user_id):
            return True, f"group_targeted:{group}"
    percentage = int(feature.get("rollout_percentage", "0"))
    if rollout_number(user_id, name) < percentage:
        return True, "rollout"
    return False, "outside_rollout"


def evaluate_feature(client: redis.Redis, name: str, user_id: str) -> dict[str, Any]:
    """Evaluate one feature for one user."""
    feature = _load_feature(client, name)
    _check_user(client, user_id)
    active, reason = _decide(client, name, user_id, feature)
    return {"feature": name, "user": user_id, "active": active, "reason": reason}


def evaluate_all(client: redis.Redis, user_id: str) -> dict[str, Any]:
    """Evaluate every feature for one user."""
    _check_user(client, user_id)
    results: dict[str, Any] = {}
    for name in sorted(client.smembers("features:all")):
        feature = _load_feature(client, name)
        active, reason = _decide(client, name, user_id, feature)
        results[name] = {"active": active, "reason": reason}
    return {"user": user_id, "features": results}


def feature_impact(client: redis.Redis, name: str) -> dict[str, Any]:
    """Count how many users currently see a feature.

    The lists are read once (SMEMBERS, SUNION) and compared in Python, so the
    cost is a handful of Redis calls instead of several calls per user.
    """
    feature = _load_feature(client, name)
    user_ids = client.smembers("users:all")
    active = 0
    if feature.get("enabled") == "true":
        blocked = client.smembers(f"feature:{name}:blocked")
        targeted = client.smembers(f"feature:{name}:users")
        group_keys = [
            f"group:{group}:members"
            for group in client.smembers(f"feature:{name}:groups")
        ]
        grouped = client.sunion(group_keys) if group_keys else set()
        percentage = int(feature.get("rollout_percentage", "0"))
        for user_id in user_ids:
            if user_id in blocked:
                continue
            if (
                user_id in targeted
                or user_id in grouped
                or rollout_number(user_id, name) < percentage
            ):
                active += 1
    total = len(user_ids)
    return {
        "feature": name,
        "total_users": total,
        "active_users": active,
        "percentage": round(100 * active / total, 1) if total else 0.0,
    }