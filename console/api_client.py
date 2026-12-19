"""Thin client for the FlagControl API: the console never touches Redis."""

from __future__ import annotations

import os
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")
# The key of the person who runs this console; the API turns it into a name.
API_KEY = os.getenv("MY_ADMIN_KEY") or os.getenv("API_KEY", "")
TIMEOUT = 10
TOTAL_HEADER = "X-Total-Count"

TARGET_BODY_KEY = {"users": "user_id", "blocked": "user_id", "groups": "group"}


class ApiError(Exception):
    """Raised when the API cannot be reached or answers with an error."""


def _detail(response: requests.Response) -> str:
    try:
        detail = response.json().get("detail", response.text)
    except ValueError:
        return response.text
    if isinstance(detail, list):
        return "; ".join(str(item.get("msg", item)) for item in detail)
    return str(detail)


def _request(method: str, path: str, **kwargs: Any) -> requests.Response:
    try:
        response = requests.request(
            method,
            f"{API_URL}{path}",
            headers={"X-API-Key": API_KEY},
            timeout=TIMEOUT,
            **kwargs,
        )
    except requests.RequestException as exc:
        raise ApiError(
            f"API not reachable at {API_URL} ({type(exc).__name__})"
        ) from exc
    if response.status_code in (401, 403):
        raise ApiError(
            f"Access refused ({_detail(response)}). Check MY_ADMIN_KEY in .env"
        )
    if response.status_code >= 400:
        raise ApiError(_detail(response))
    return response


def _call(method: str, path: str, **kwargs: Any) -> Any:
    response = _request(method, path, **kwargs)
    if response.status_code == 204:
        return None
    return response.json()


def health() -> dict[str, Any]:
    return _call("GET", "/health")


def list_features() -> list[dict[str, Any]]:
    return _call("GET", "/features")


def get_feature(name: str) -> dict[str, Any]:
    return _call("GET", f"/features/{name}")


def create_feature(
    name: str, description: str, enabled: bool, rollout: int
) -> dict[str, Any]:
    body = {
        "name": name,
        "description": description,
        "enabled": enabled,
        "rollout_percentage": rollout,
    }
    return _call("POST", "/features", json=body)


def delete_feature(name: str) -> None:
    _call("DELETE", f"/features/{name}")


def toggle_feature(name: str) -> dict[str, Any]:
    return _call("POST", f"/features/{name}/toggle")


def set_rollout(name: str, percentage: int) -> dict[str, Any]:
    return _call("PUT", f"/features/{name}/rollout", json={"percentage": percentage})


def get_impact(name: str) -> dict[str, Any]:
    return _call("GET", f"/features/{name}/impact")


def add_target(name: str, kind: str, value: str) -> dict[str, Any]:
    body = {TARGET_BODY_KEY[kind]: value}
    return _call("POST", f"/features/{name}/{kind}", json=body)


def remove_target(name: str, kind: str, value: str) -> dict[str, Any]:
    return _call("DELETE", f"/features/{name}/{kind}/{value}")


def evaluate(feature: str, user: str) -> dict[str, Any]:
    return _call("GET", "/evaluate", params={"feature": feature, "user": user})


def evaluate_user(user_id: str) -> dict[str, Any]:
    return _call("GET", f"/evaluate/user/{user_id}")


def list_users() -> list[dict[str, Any]]:
    return _call("GET", "/users")


def list_groups() -> list[dict[str, Any]]:
    return _call("GET", "/groups")


def get_group(name: str) -> dict[str, Any]:
    return _call("GET", f"/groups/{name}")


def create_user(user_id: str, name: str, plan: str, country: str) -> dict[str, Any]:
    body = {"id": user_id, "name": name, "plan": plan, "country": country}
    return _call("POST", "/users", json=body)


def delete_user(user_id: str) -> None:
    _call("DELETE", f"/users/{user_id}")


def create_group(name: str) -> dict[str, Any]:
    return _call("POST", "/groups", json={"name": name})


def delete_group(name: str) -> None:
    _call("DELETE", f"/groups/{name}")


def add_member(group: str, user_id: str) -> dict[str, Any]:
    return _call("POST", f"/groups/{group}/members", json={"user_id": user_id})


def remove_member(group: str, user_id: str) -> dict[str, Any]:
    return _call("DELETE", f"/groups/{group}/members/{user_id}")


def get_audit_page(
    limit: int = 25,
    offset: int = 0,
    q: str = "",
    actor: str = "",
    action: str = "",
    target: str = "",
    since: str = "",
    until: str = "",
) -> tuple[list[dict[str, Any]], int]:
    """One page of the change log (newest first) and the total that match."""
    params = {
        "limit": limit,
        "offset": offset,
        "q": q,
        "actor": actor,
        "action": action,
        "target": target,
        "since": since,
        "until": until,
    }
    response = _request("GET", "/audit", params=params)
    return response.json(), int(response.headers.get(TOTAL_HEADER, 0))


def get_audit_facets() -> dict[str, list[str]]:
    """Who, what and which targets appear in the log, to fill the filter lists."""
    return _call("GET", "/audit/facets")


def get_expiry(name: str) -> dict[str, Any]:
    """Expiry date and seconds left before a feature switches itself off."""
    return _call("GET", f"/features/{name}/expiry")


def set_expiry(name: str, minutes: int) -> dict[str, Any]:
    return _call("PUT", f"/features/{name}/expiry", json={"minutes": minutes})


def clear_expiry(name: str) -> dict[str, Any]:
    return _call("DELETE", f"/features/{name}/expiry")