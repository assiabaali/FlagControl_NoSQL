"""Redis connection shared by the API and the scripts."""

from __future__ import annotations

import os
from functools import lru_cache

import redis
from dotenv import load_dotenv

load_dotenv()


@lru_cache(maxsize=1)
def get_client() -> redis.Redis:
    """Return a Redis client configured from environment variables."""
    return redis.Redis(
        host=os.getenv("REDIS_HOST", "127.0.0.1"),
        port=int(os.getenv("REDIS_PORT", "6379")),
        password=os.getenv("REDIS_PASSWORD") or None,
        decode_responses=True,
    )