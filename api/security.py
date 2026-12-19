"""API key protection: named admin keys (full access) and a read-only key (GET only).

Keys come from the environment (.env):
    ADMIN_KEYS=assia:<key>,ahmad:<key>   one named key per administrator
    API_KEY=<key>                        optional single admin key (name: admin)
    READ_API_KEY=<key>                   read-only key (GET only)

The name behind the key used for a request is stored in `request.state.actor`;
the audit trail reads it to record who made each change.
"""

from __future__ import annotations

import hmac
import os
import re
from typing import Annotated

from dotenv import load_dotenv
from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader

load_dotenv()

HEADER_NAME = "X-API-Key"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
MIN_KEY_LENGTH = 16
LEGACY_ADMIN_NAME = "admin"
READ_ACTOR = "read"
NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,29}")

api_key_header = APIKeyHeader(name=HEADER_NAME, auto_error=False)


def admin_keys() -> dict[str, str]:
    """Return the admin keys as {name: key}.

    Raises ValueError if ADMIN_KEYS is badly written.
    """
    keys: dict[str, str] = {}
    for item in os.getenv("ADMIN_KEYS", "").split(","):
        item = item.strip()
        if not item:
            continue
        name, separator, key = item.partition(":")
        name, key = name.strip().lower(), key.strip()
        if not separator or not NAME_PATTERN.fullmatch(name):
            raise ValueError(
                "ADMIN_KEYS must look like assia:<key>,ahmad:<key> "
                "(names in lowercase letters, digits and underscores)."
            )
        if len(key) < MIN_KEY_LENGTH:
            raise ValueError(
                f"The key of '{name}' is too short "
                f"(minimum {MIN_KEY_LENGTH} characters)."
            )
        if name in keys:
            raise ValueError(f"The name '{name}' appears twice in ADMIN_KEYS.")
        keys[name] = key
    legacy = os.getenv("API_KEY", "")
    if legacy:
        if len(legacy) < MIN_KEY_LENGTH:
            raise ValueError(
                f"API_KEY is too short (minimum {MIN_KEY_LENGTH} characters)."
            )
        keys.setdefault(LEGACY_ADMIN_NAME, legacy)
    return keys


def ensure_configured() -> None:
    """Refuse to start without a strong admin key: the API must never run open."""
    try:
        keys = admin_keys()
    except ValueError as exc:
        raise RuntimeError(f"{exc} See .env.example.") from exc
    if not keys:
        raise RuntimeError(
            "No admin key found. Set ADMIN_KEYS (or API_KEY) in .env, "
            "see .env.example."
        )


def _same(given: str | None, expected: str | None) -> bool:
    """Compare two keys in constant time."""
    if not given or not expected:
        return False
    return hmac.compare_digest(given.encode(), expected.encode())


def require_api_key(
    request: Request,
    key: Annotated[str | None, Security(api_key_header)] = None,
) -> str:
    """Return the role of the caller ('admin' or 'read'), or refuse the request.

    For an admin the name of the key is saved in request.state.actor.
    """
    matched: str | None = None
    for name, expected in admin_keys().items():
        if _same(key, expected):
            matched = name  # no early exit: every key takes the same time
    if matched is not None:
        request.state.actor = matched
        return "admin"
    if _same(key, os.getenv("READ_API_KEY")):
        if request.method in SAFE_METHODS:
            request.state.actor = READ_ACTOR
            return "read"
        raise HTTPException(status_code=403, detail="This key is read-only")
    raise HTTPException(
        status_code=401,
        detail="Missing or invalid API key",
        headers={"WWW-Authenticate": "ApiKey"},
    )