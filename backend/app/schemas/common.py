from __future__ import annotations

from datetime import datetime
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

T = TypeVar("T")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class Message(BaseModel):
    message: str


class SchoolBrief(ORM):
    id: int
    name: str
    school_code: str | None = None


class UserOut(ORM):
    id: int
    username: str
    email: str | None
    full_name: str
    role: str
    role_name: str
    school: SchoolBrief | None
    is_active: bool
    must_change_password: bool
    last_login_at: datetime | None
    created_at: datetime
    permissions: list[str] = []

    @classmethod
    def from_user(cls, user) -> UserOut:  # type: ignore[no-untyped-def]
        return cls(
            id=user.id,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            role=user.role.code,
            role_name=user.role.name,
            school=SchoolBrief.model_validate(user.school) if user.school else None,
            is_active=user.is_active,
            must_change_password=user.must_change_password,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
            permissions=sorted(user.role.permission_codes),
        )


Trimmed = Annotated[str, StringConstraints(strip_whitespace=True)]


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=255, description="Username, e-mail or LRN")
    password: str = Field(min_length=1, max_length=128)
    issue_bearer: bool = False


class LoginResponse(BaseModel):
    user: UserOut
    csrf_token: str
    access_token: str | None = None
    expires_at: datetime


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class ForgotPasswordRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=255)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=8, max_length=128)


class ProfileUpdate(BaseModel):
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
    email: EmailStr | None = None


class SessionOut(ORM):
    id: int
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    ip_address: str | None
    user_agent: str | None
    current: bool = False
