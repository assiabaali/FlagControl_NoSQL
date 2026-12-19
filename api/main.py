"""FlagControl API: features, targeting, evaluation, groups and users."""

from __future__ import annotations

from typing import Annotated, Any

import redis
from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse

from api import management
from api.audit import register_audit
from api.directory_routes import register_directory_routes
from api.evaluation import (
    FeatureNotFoundError,
    UserNotFoundError,
    evaluate_all,
    evaluate_feature,
    feature_impact,
)
from api.expiry import register_expiry
from api.management import FeatureAlreadyExistsError, GroupNotFoundError
from api.models import FeatureCreate, FeatureUpdate, GroupRef, RolloutUpdate, UserRef
from api.pagination import PageParams, page_params, select_page
from api.redis_client import get_client
from api.security import ensure_configured, require_api_key

ensure_configured()
app = FastAPI(title="FlagControl API", dependencies=[Depends(require_api_key)])


def get_redis() -> redis.Redis:
    """Dependency returning the shared Redis client."""
    return get_client()


RedisDep = Annotated[redis.Redis, Depends(get_redis)]
Page = Annotated[PageParams, Depends(page_params)]
register_directory_routes(app, get_redis)
register_audit(app, get_redis)
register_expiry(app, get_redis)


def _error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


@app.exception_handler(redis.ConnectionError)
async def redis_unavailable(
    _request: Request, _exc: redis.ConnectionError
) -> JSONResponse:
    """Return a clean 503 when Redis cannot be reached."""
    return _error(503, "Redis is unavailable")


@app.exception_handler(FeatureNotFoundError)
async def feature_not_found(
    _request: Request, exc: FeatureNotFoundError
) -> JSONResponse:
    """Return a 404 when a feature does not exist."""
    return _error(404, f"Feature '{exc}' not found")


@app.exception_handler(UserNotFoundError)
async def user_not_found(_request: Request, exc: UserNotFoundError) -> JSONResponse:
    """Return a 404 when a user does not exist."""
    return _error(404, f"User '{exc}' not found")


@app.exception_handler(GroupNotFoundError)
async def group_not_found(_request: Request, exc: GroupNotFoundError) -> JSONResponse:
    """Return a 404 when a group does not exist."""
    return _error(404, f"Group '{exc}' not found")


@app.exception_handler(FeatureAlreadyExistsError)
async def feature_exists(
    _request: Request, exc: FeatureAlreadyExistsError
) -> JSONResponse:
    """Return a 409 when a feature name is already used."""
    return _error(409, f"Feature '{exc}' already exists")


def to_feature(raw: dict[str, str]) -> dict[str, Any]:
    """Convert the text fields stored in Redis into typed values."""
    return {
        "name": raw["name"],
        "description": raw.get("description", ""),
        "enabled": raw.get("enabled") == "true",
        "rollout_percentage": int(raw.get("rollout_percentage", "0")),
        "created_at": raw.get("created_at"),
        "updated_at": raw.get("updated_at"),
    }


def build_detail(client: redis.Redis, name: str) -> dict[str, Any]:
    """Return one feature with its targeting lists."""
    raw = client.hgetall(f"feature:{name}")
    if not raw:
        raise FeatureNotFoundError(name)
    return {
        **to_feature(raw),
        "users": sorted(client.smembers(f"feature:{name}:users")),
        "groups": sorted(client.smembers(f"feature:{name}:groups")),
        "blocked": sorted(client.smembers(f"feature:{name}:blocked")),
    }


@app.get("/health")
def health(client: RedisDep) -> dict[str, Any]:
    """Check that the API and Redis both answer."""
    return {"status": "ok", "redis": bool(client.ping())}


# ---------------------------------------------------------------- features


@app.get("/features")
def list_features(
    client: RedisDep, page: Page, response: Response
) -> list[dict[str, Any]]:
    """List the features (all of them, or one page with limit and offset)."""
    names = select_page(sorted(client.smembers("features:all")), page, response)
    return [to_feature(client.hgetall(f"feature:{name}")) for name in names]


@app.post("/features", status_code=201)
def create_feature(body: FeatureCreate, client: RedisDep) -> dict[str, Any]:
    """Create a feature."""
    management.create_feature(
        client, body.name, body.description, body.enabled, body.rollout_percentage
    )
    return build_detail(client, body.name)


@app.get("/features/{name}")
def get_feature(name: str, client: RedisDep) -> dict[str, Any]:
    """Return one feature with its targeting lists."""
    return build_detail(client, name)


@app.put("/features/{name}")
def update_feature(
    name: str, body: FeatureUpdate, client: RedisDep
) -> dict[str, Any]:
    """Update the description, the switch or the rollout of a feature."""
    management.update_feature(
        client,
        name,
        description=body.description,
        enabled=body.enabled,
        rollout=body.rollout_percentage,
    )
    return build_detail(client, name)


@app.delete("/features/{name}", status_code=204)
def delete_feature(name: str, client: RedisDep) -> None:
    """Delete a feature and its targeting lists."""
    management.delete_feature(client, name)


@app.post("/features/{name}/toggle")
def toggle_feature(name: str, client: RedisDep) -> dict[str, Any]:
    """Flip the on/off switch of a feature."""
    return {"name": name, "enabled": management.toggle_feature(client, name)}


@app.put("/features/{name}/rollout")
def set_rollout(name: str, body: RolloutUpdate, client: RedisDep) -> dict[str, Any]:
    """Change the rollout percentage of a feature."""
    management.update_feature(client, name, rollout=body.percentage)
    return {"name": name, "rollout_percentage": body.percentage}


@app.get("/features/{name}/impact")
def get_impact(name: str, client: RedisDep) -> dict[str, Any]:
    """Count how many users see the feature."""
    return feature_impact(client, name)


# ---------------------------------------------------------------- targeting


@app.post("/features/{name}/users")
def target_user(name: str, body: UserRef, client: RedisDep) -> dict[str, Any]:
    """Target one user."""
    management.add_target(client, name, "users", body.user_id)
    return build_detail(client, name)


@app.delete("/features/{name}/users/{user_id}")
def untarget_user(name: str, user_id: str, client: RedisDep) -> dict[str, Any]:
    """Stop targeting one user."""
    management.remove_target(client, name, "users", user_id)
    return build_detail(client, name)


@app.post("/features/{name}/groups")
def target_group(name: str, body: GroupRef, client: RedisDep) -> dict[str, Any]:
    """Target one group."""
    management.add_target(client, name, "groups", body.group)
    return build_detail(client, name)


@app.delete("/features/{name}/groups/{group}")
def untarget_group(name: str, group: str, client: RedisDep) -> dict[str, Any]:
    """Stop targeting one group."""
    management.remove_target(client, name, "groups", group)
    return build_detail(client, name)


@app.post("/features/{name}/blocked")
def block_user(name: str, body: UserRef, client: RedisDep) -> dict[str, Any]:
    """Block one user: they never see the feature."""
    management.add_target(client, name, "blocked", body.user_id)
    return build_detail(client, name)


@app.delete("/features/{name}/blocked/{user_id}")
def unblock_user(name: str, user_id: str, client: RedisDep) -> dict[str, Any]:
    """Unblock one user."""
    management.remove_target(client, name, "blocked", user_id)
    return build_detail(client, name)


# ---------------------------------------------------------------- evaluation


@app.get("/evaluate")
def evaluate(feature: str, user: str, client: RedisDep) -> dict[str, Any]:
    """Tell if a feature is active for a user, with the reason."""
    return evaluate_feature(client, feature, user)


@app.get("/evaluate/user/{user_id}")
def evaluate_user(user_id: str, client: RedisDep) -> dict[str, Any]:
    """Evaluate every feature for one user in a single call."""
    return evaluate_all(client, user_id)


# ---------------------------------------------------------------- groups, users


@app.get("/groups")
def list_groups(
    client: RedisDep, page: Page, response: Response
) -> list[dict[str, Any]]:
    """List the groups with their number of members (with limit and offset)."""
    names = select_page(sorted(client.smembers("groups:all")), page, response)
    return [
        {"name": name, "members_count": client.scard(f"group:{name}:members")}
        for name in names
    ]


@app.get("/groups/{name}")
def get_group(name: str, client: RedisDep) -> dict[str, Any]:
    """Return one group with its members."""
    if not client.sismember("groups:all", name):
        raise GroupNotFoundError(name)
    return {"name": name, "members": sorted(client.smembers(f"group:{name}:members"))}


@app.get("/users")
def list_users(
    client: RedisDep, page: Page, response: Response
) -> list[dict[str, str]]:
    """List the users (all of them, or one page with limit and offset)."""
    ids = select_page(sorted(client.smembers("users:all")), page, response)
    pipe = client.pipeline()
    for user_id in ids:
        pipe.hgetall(f"user:{user_id}")
    return pipe.execute()


@app.get("/users/{user_id}")
def get_user(user_id: str, client: RedisDep) -> dict[str, str]:
    """Return one user."""
    user = client.hgetall(f"user:{user_id}")
    if not user:
        raise UserNotFoundError(user_id)
    return user