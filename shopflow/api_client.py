"""Minimal API client for ShopFlow: it only asks questions, it never decides."""

from __future__ import annotations

import os
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")
READ_API_KEY = os.getenv("READ_API_KEY", "")
TIMEOUT = 10


class ApiError(Exception):
    """Raised when the API cannot be reached or answers with an error."""


def _get(path: str) -> Any:
    try:
        response = requests.get(
            f"{API_URL}{path}",
            headers={"X-API-Key": READ_API_KEY},
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        raise ApiError(f"API not reachable at {API_URL}") from exc
    if response.status_code in (401, 403):
        raise ApiError("Access refused. Check READ_API_KEY in .env")
    if response.status_code >= 400:
        raise ApiError(f"API error {response.status_code} on {path}")
    return response.json()


def list_users() -> list[dict[str, Any]]:
    return _get("/users")


def evaluate_user(user_id: str) -> dict[str, Any]:
    return _get(f"/evaluate/user/{user_id}")