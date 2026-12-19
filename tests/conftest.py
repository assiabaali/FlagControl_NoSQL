"""Shared test setup: test API keys, and authentication bypassed by default."""

import os

import pytest

os.environ.setdefault("API_KEY", "test-admin-key-0123456789abcdef")
os.environ.setdefault("READ_API_KEY", "test-read-key-0123456789abcdef")


@pytest.fixture(autouse=True)
def isolate_from_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests must not depend on the keys written in a developer's .env."""
    monkeypatch.delenv("ADMIN_KEYS", raising=False)


@pytest.fixture(autouse=True)
def bypass_auth():
    """Existing tests do not send a key: the check is replaced by a stub."""
    from api.main import app
    from api.security import require_api_key

    app.dependency_overrides[require_api_key] = lambda: "admin"
    yield
    app.dependency_overrides.pop(require_api_key, None)