from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from agenthive.domain.enums import Role
from agenthive.security.passwords import MAX_PASSWORD_LENGTH, validate_password_strength


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    # No strength check on login (would leak policy details); only length bounds.
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - OAuth token type, not a secret
    expires_at: datetime


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    role: Role
    active: bool
    created_at: datetime


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(max_length=MAX_PASSWORD_LENGTH)
    role: Role = Role.ANALYST

    @field_validator("password")
    @classmethod
    def _strength(cls, v: str) -> str:
        validate_password_strength(v)
        return v


class UserPage(BaseModel):
    items: list[UserOut]
    next_cursor: uuid.UUID | None
