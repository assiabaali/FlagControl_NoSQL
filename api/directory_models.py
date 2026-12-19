"""Request bodies for users and groups, with input validation."""

from typing import Literal

from pydantic import BaseModel, Field

from api.models import NAME_PATTERN, USER_PATTERN


class UserCreate(BaseModel):
    """Body used to create a user."""

    id: str = Field(pattern=USER_PATTERN)
    name: str = Field(min_length=1, max_length=50)
    plan: Literal["standard", "premium"] = "standard"
    country: str = Field(default="MA", pattern=r"^[A-Z]{2}$")


class UserUpdate(BaseModel):
    """Body used to update a user: every field is optional."""

    name: str | None = Field(default=None, min_length=1, max_length=50)
    plan: Literal["standard", "premium"] | None = None
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")


class GroupCreate(BaseModel):
    """Body used to create a group."""

    name: str = Field(pattern=NAME_PATTERN)