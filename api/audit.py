"""Audit trail: every change made through the API is written to a Redis Stream.

Key `audit:log` (Stream). Each entry holds the fields
ts, actor, action, target, detail. The stream is capped so it cannot grow forever.
Each entry is also published on the Pub/Sub channel `flags:events`, so that the
client applications are told at once that something changed (see api/events.py).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import redis
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from api.pagination import TOTAL_HEADER

STREAM_KEY = "audit:log"
EVENTS_CHANNEL = "flags:events"
MAX_ENTRIES = 1000
DEFAULT_ACTOR = "admin"
MAX_LIMIT = 200
DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")

# (HTTP method, path pattern, action, target group, detail source)
# The detail is read from the request body field named in the last column.
ROUTES: list[tuple[str, str, str, str, str | None]] = [
    ("POST", r"^/features$", "feature_created", "", "name"),
    ("PUT", r"^/features/([^/]+)$", "feature_updated", "1", None),
    ("DELETE", r"^/features/([^/]+)$", "feature_deleted", "1", None),
    ("POST", r"^/features/([^/]+)/toggle$", "feature_toggled", "1", None),
    ("PUT", r"^/features/([^/]+)/rollout$", "rollout_changed", "1", "percentage"),
    ("POST", r"^/features/([^/]+)/users$", "user_targeted", "1", "user_id"),
    ("DELETE", r"^/features/([^/]+)/users/([^/]+)$", "user_untargeted", "1", "path2"),
    ("POST", r"^/features/([^/]+)/groups$", "group_targeted", "1", "group"),
    ("DELETE", r"^/features/([^/]+)/groups/([^/]+)$", "group_untargeted", "1", "path2"),
    ("POST", r"^/features/([^/]+)/blocked$", "user_blocked", "1", "user_id"),
    ("DELETE", r"^/features/([^/]+)/blocked/([^/]+)$", "user_unblocked", "1", "path2"),
    ("POST", r"^/users$", "user_created", "", "id"),
    ("PUT", r"^/users/([^/]+)$", "user_updated", "1", None),
    ("DELETE", r"^/users/([^/]+)$", "user_deleted", "1", None),
    ("POST", r"^/groups$", "group_created", "", "name"),
    ("DELETE", r"^/groups/([^/]+)$", "group_deleted", "1", None),
    ("POST", r"^/groups/([^/]+)/members$", "member_added", "1", "user_id"),
    ("DELETE", r"^/groups/([^/]+)/members/([^/]+)$", "member_removed", "1", "path2"),
    ("PUT", r"^/features/([^/]+)/expiry$", "expiry_set", "1", "minutes"),
    ("DELETE", r"^/features/([^/]+)/expiry$", "expiry_cleared", "1", None),
]


def describe(method: str, path: str, body: dict[str, Any]) -> dict[str, str] | None:
    """Turn an API call into an audit entry (None if it is not a change)."""
    for route_method, pattern, action, target_group, detail_key in ROUTES:
        if method != route_method:
            continue
        match = re.match(pattern, path)
        if not match:
            continue
        target = match.group(1) if target_group else str(body.get(detail_key, ""))
        if detail_key == "path2":
            detail = match.group(2)
        elif target_group and detail_key:
            detail = str(body.get(detail_key, ""))
        else:
            detail = ""
        if action == "feature_updated":
            detail = ", ".join(f"{key}={value}" for key, value in body.items())
        if action in {"feature_created", "user_created", "group_created"}:
            detail = ""
        return {"action": action, "target": target, "detail": detail}
    return None


def record(
    client: redis.Redis, entry: dict[str, str], actor: str = DEFAULT_ACTOR
) -> None:
    fields = {"ts": datetime.now(UTC).isoformat(timespec="seconds"), "actor": actor}
    fields.update(entry)
    client.xadd(STREAM_KEY, fields, maxlen=MAX_ENTRIES, approximate=False)
    message = {"action": entry.get("action", ""), "target": entry.get("target", "")}
    try:
        client.publish(EVENTS_CHANNEL, json.dumps(message))
    except redis.RedisError:
        pass  # nobody is listening or Redis hiccuped: the change itself is saved


def read(client: redis.Redis, limit: int = 50) -> list[dict[str, str]]:
    """Newest entries first (XREVRANGE)."""
    rows = client.xrevrange(STREAM_KEY, count=limit)
    return [{"id": entry_id, **fields} for entry_id, fields in rows]


def search(
    client: redis.Redis,
    limit: int = 50,
    offset: int = 0,
    actor: str = "",
    action: str = "",
    target: str = "",
    query: str = "",
    since: str = "",
    until: str = "",
) -> tuple[list[dict[str, str]], int]:
    """One page of the entries that match every filter, and the total that match.

    The stream holds at most MAX_ENTRIES entries, so reading it whole is cheap.
    `since` and `until` are dates (YYYY-MM-DD), both included.
    """
    needle = query.strip().lower()
    matching = []
    for entry in read(client, MAX_ENTRIES):
        day = entry.get("ts", "")[:10]
        if actor and entry.get("actor") != actor:
            continue
        if action and entry.get("action") != action:
            continue
        if target and entry.get("target") != target:
            continue
        if since and day < since:
            continue
        if until and day > until:
            continue
        if needle:
            text = " ".join(
                entry.get(key, "") for key in ("actor", "action", "target", "detail")
            )
            if needle not in text.lower():
                continue
        matching.append(entry)
    return matching[offset : offset + limit], len(matching)


def facets(client: redis.Redis) -> dict[str, list[str]]:
    """The values found in the log, to fill the filter lists of a screen."""
    entries = read(client, MAX_ENTRIES)
    return {
        "actors": sorted({e["actor"] for e in entries if e.get("actor")}),
        "actions": sorted({e["action"] for e in entries if e.get("action")}),
        "targets": sorted({e["target"] for e in entries if e.get("target")}),
    }


class AuditMiddleware(BaseHTTPMiddleware):
    """Log successful changes (POST, PUT, DELETE) into the audit stream.

    `client_factory` is the same function the routes use to get Redis, so a test
    that overrides it with a fake Redis also redirects the audit trail.
    The actor is the name behind the API key (set by api.security).
    """

    def __init__(self, app: Any, client_factory: Callable[[], redis.Redis]) -> None:
        super().__init__(app)
        self.client_factory = client_factory

    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        body: dict[str, Any] = {}
        if request.method in {"POST", "PUT", "DELETE"}:
            raw = await request.body()
            if raw:
                try:
                    parsed = json.loads(raw)
                    body = parsed if isinstance(parsed, dict) else {}
                except ValueError:
                    body = {}
        response = await call_next(request)
        if request.method != "GET" and response.status_code < 400:
            entry = describe(request.method, request.url.path, body)
            if entry is not None:
                actor = getattr(request.state, "actor", DEFAULT_ACTOR)
                overrides = request.app.dependency_overrides
                factory = overrides.get(self.client_factory, self.client_factory)
                try:
                    record(factory(), entry, actor)
                except redis.RedisError:
                    pass  # the audit trail must never break a real request
        return response


def register_audit(app: FastAPI, get_redis: Callable[[], redis.Redis]) -> None:
    """Plug the audit trail into the app: the middleware and the audit routes."""
    from api.events import register_events  # here to avoid a circular import

    app.add_middleware(AuditMiddleware, client_factory=get_redis)
    register_events(app, get_redis)

    @app.get("/audit")
    def list_audit(
        response: Response,
        limit: int = 50,
        offset: int = 0,
        actor: str = "",
        action: str = "",
        target: str = "",
        q: str = "",
        since: str = "",
        until: str = "",
        client: redis.Redis = Depends(get_redis),  # noqa: B008
    ) -> list[dict[str, str]]:
        """Changes, newest first, with filters and pages (X-Total-Count)."""
        for name, day in (("since", since), ("until", until)):
            if day and not DATE_PATTERN.fullmatch(day):
                raise HTTPException(422, f"'{name}' must look like 2026-12-15")
        rows, total = search(
            client,
            limit=max(1, min(limit, MAX_LIMIT)),
            offset=max(0, offset),
            actor=actor,
            action=action,
            target=target,
            query=q,
            since=since,
            until=until,
        )
        response.headers[TOTAL_HEADER] = str(total)
        return rows

    @app.get("/audit/facets")
    def audit_facets(
        client: redis.Redis = Depends(get_redis),  # noqa: B008
    ) -> dict[str, list[str]]:
        """Who, what and which features appear in the log (for filter lists)."""
        return facets(client)