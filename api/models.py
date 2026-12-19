"""Request bodies with input validation."""

from __future__ import annotations

from pydantic import BaseModel, Field

NAME_PATTERN = r"^[a-z][a-z0-9_]{0,49}$"
USER_PATTERN = r"^[A-Za-z0-9_-]{1,50}$"


class FeatureCreate(BaseModel):
    """Body used to create a feature."""

    name: str = Field(pattern=NAME_PATTERN)
    description: str = Field(default="", max_length=200)
    enabled: bool = False
    rollout_percentage: int = Field(default=0, ge=0, le=100)


class FeatureUpdate(BaseModel):
    """Body used to update a feature: every field is optional."""

    description: str | None = Field(default=None, max_length=200)
    enabled: bool | None = None
    rollout_percentage: int | None = Field(default=None, ge=0, le=100)


class RolloutUpdate(BaseModel):
    """Body used to change only the rollout percentage."""

    percentage: int = Field(ge=0, le=100)


class UserRef(BaseModel):
    """Body that designates a user."""

    user_id: str = Field(pattern=USER_PATTERN)


class GroupRef(BaseModel):
    """Body that designates a group."""

    group: str = Field(pattern=NAME_PATTERN)