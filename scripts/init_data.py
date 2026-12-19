"""Fill Redis with fictitious users, groups and the six ShopFlow features.

Run from the project root: uv run python -m scripts.init_data
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import redis

from api.redis_client import get_client

USER_COUNT = 50
COUNTRIES = ["MA", "FR", "ES", "BE"]
MANAGED_PREFIXES = ("feature:", "features:", "group:", "groups:", "user:", "users:")


def user_id(number: int) -> str:
    """Return the id of a fictitious user, for example user_05."""
    return f"user_{number:02d}"


GROUPS: dict[str, list[str]] = {
    "employees": [user_id(n) for n in range(1, 4)],
    "premium": [user_id(n) for n in range(4, 16)],
    "beta_testers": [user_id(n) for n in range(16, 21)],
}

FEATURES: list[dict[str, Any]] = [
    {
        "name": "promo_banner",
        "description": "Banner '-20% this week' at the top of the page",
        "rollout": 0,
        "groups": ["premium"],
        "users": [],
        "blocked": [],
    },
    {
        "name": "express_delivery",
        "description": "'24h delivery' option at checkout",
        "rollout": 10,
        "groups": [],
        "users": [],
        "blocked": ["user_22"],
    },
    {
        "name": "customer_reviews",
        "description": "Stars and comments under each product",
        "rollout": 0,
        "groups": [],
        "users": ["user_21", "user_23", "user_30", "user_35", "user_40"],
        "blocked": [],
    },
    {
        "name": "wishlist",
        "description": "Heart button on each product",
        "rollout": 0,
        "groups": ["employees"],
        "users": [],
        "blocked": [],
    },
    {
        "name": "advanced_filters",
        "description": "Price and category filters on the catalog",
        "rollout": 100,
        "groups": [],
        "users": [],
        "blocked": [],
    },
    {
        "name": "product_comparison",
        "description": "'Compare' button between two products",
        "rollout": 0,
        "groups": ["beta_testers"],
        "users": [],
        "blocked": [],
    },
]


def reset_data(client: redis.Redis) -> int:
    """Delete every key managed by FlagControl and return how many were removed."""
    removed = 0
    for prefix in MANAGED_PREFIXES:
        for key in client.scan_iter(match=f"{prefix}*"):
            removed += client.delete(key)
    return removed


def load_all(client: redis.Redis) -> None:
    """Reset the managed keys, then write users, groups and features."""
    reset_data(client)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    pipe = client.pipeline()

    for number in range(1, USER_COUNT + 1):
        uid = user_id(number)
        pipe.hset(
            f"user:{uid}",
            mapping={
                "id": uid,
                "name": f"User {number:02d}",
                "plan": "premium" if 4 <= number <= 15 else "standard",
                "country": COUNTRIES[number % len(COUNTRIES)],
            },
        )
        pipe.sadd("users:all", uid)

    for group, members in GROUPS.items():
        pipe.sadd("groups:all", group)
        pipe.sadd(f"group:{group}:members", *members)

    for feature in FEATURES:
        name = feature["name"]
        pipe.hset(
            f"feature:{name}",
            mapping={
                "name": name,
                "description": feature["description"],
                "enabled": "true",
                "rollout_percentage": str(feature["rollout"]),
                "created_at": now,
                "updated_at": now,
            },
        )
        pipe.sadd("features:all", name)
        for field in ("users", "groups", "blocked"):
            if feature[field]:
                pipe.sadd(f"feature:{name}:{field}", *feature[field])

    pipe.execute()


def main() -> None:
    """Connect to Redis and load the fictitious data."""
    client = get_client()
    client.ping()
    load_all(client)
    print(
        f"Loaded {USER_COUNT} users, {len(GROUPS)} groups "
        f"and {len(FEATURES)} features."
    )


if __name__ == "__main__":
    main()