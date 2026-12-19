"""Routes to manage users and groups. They are added to the main app."""

from collections.abc import Callable
from typing import Annotated, Any

import redis
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from api import directory
from api.directory import GroupAlreadyExistsError, UserAlreadyExistsError
from api.directory_models import GroupCreate, UserCreate, UserUpdate
from api.models import UserRef


def _conflict(message: str) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": message})


def register_directory_routes(
    app: FastAPI, get_redis: Callable[[], redis.Redis]
) -> None:
    """Add the user and group management routes and their error handlers."""
    redis_dep = Annotated[redis.Redis, Depends(get_redis)]

    @app.exception_handler(UserAlreadyExistsError)
    async def user_exists(_request: Request, exc: UserAlreadyExistsError):
        return _conflict(f"User '{exc}' already exists")

    @app.exception_handler(GroupAlreadyExistsError)
    async def group_exists(_request: Request, exc: GroupAlreadyExistsError):
        return _conflict(f"Group '{exc}' already exists")

    def group_detail(client: redis.Redis, name: str) -> dict[str, Any]:
        members = sorted(client.smembers(f"group:{name}:members"))
        return {"name": name, "members": members}

    @app.post("/users", status_code=201)
    def create_user(body: UserCreate, client: redis_dep) -> dict[str, str]:
        """Create a user."""
        directory.create_user(client, body.id, body.name, body.plan, body.country)
        return client.hgetall(f"user:{body.id}")

    @app.put("/users/{user_id}")
    def update_user(
        user_id: str, body: UserUpdate, client: redis_dep
    ) -> dict[str, str]:
        """Change the name, plan or country of a user."""
        directory.update_user(
            client, user_id, name=body.name, plan=body.plan, country=body.country
        )
        return client.hgetall(f"user:{user_id}")

    @app.delete("/users/{user_id}", status_code=204)
    def delete_user(user_id: str, client: redis_dep) -> None:
        """Delete a user everywhere (groups and targeting lists)."""
        directory.delete_user(client, user_id)

    @app.post("/groups", status_code=201)
    def create_group(body: GroupCreate, client: redis_dep) -> dict[str, Any]:
        """Create an empty group."""
        directory.create_group(client, body.name)
        return group_detail(client, body.name)

    @app.delete("/groups/{name}", status_code=204)
    def delete_group(name: str, client: redis_dep) -> None:
        """Delete a group and stop targeting it."""
        directory.delete_group(client, name)

    @app.post("/groups/{name}/members")
    def add_member(name: str, body: UserRef, client: redis_dep) -> dict[str, Any]:
        """Add a user to a group."""
        directory.add_member(client, name, body.user_id)
        return group_detail(client, name)

    @app.delete("/groups/{name}/members/{user_id}")
    def remove_member(name: str, user_id: str, client: redis_dep) -> dict[str, Any]:
        """Remove a user from a group."""
        directory.remove_member(client, name, user_id)
        return group_detail(client, name)