"""Authentication, CSRF verification and authorization dependencies."""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.permissions import SCHOOL_ADMIN, STUDENT, SYSTEM_ADMIN, TEACHER
from app.core.security import constant_time_equals, hash_token
from app.db.session import get_db
from app.models import Student, User, UserSession

DB = Annotated[Session, Depends(get_db)]

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_HEADER = "x-csrf-token"


def _extract_token(request: Request) -> tuple[str | None, bool]:
    """Return (token, via_cookie). Bearer header takes precedence and needs no CSRF token."""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None, False
    cookie = request.cookies.get(settings.session_cookie_name)
    return cookie, True


def get_current_session(request: Request, db: DB) -> UserSession:
    token, via_cookie = _extract_token(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required.")
    session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    now = datetime.now(timezone.utc)
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired. Please sign in again.")
    if not session.user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This account has been deactivated.")
    if via_cookie and request.method not in SAFE_METHODS:
        header = request.headers.get(CSRF_HEADER, "")
        if not header or not constant_time_equals(hash_token(header), session.csrf_hash):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing or invalid CSRF token.")
    if now - session.last_seen_at > timedelta(minutes=5):
        session.last_seen_at = now
        db.commit()
    request.state.user_id = session.user_id
    return session


def get_current_user(session: Annotated[UserSession, Depends(get_current_session)]) -> User:
    return session.user


CurrentUser = Annotated[User, Depends(get_current_user)]

_PASSWORD_CHANGE_ALLOWED = {"/api/auth/me", "/api/auth/change-password", "/api/auth/logout"}


def get_active_user(request: Request, user: CurrentUser) -> User:
    if user.must_change_password and request.url.path not in _PASSWORD_CHANGE_ALLOWED:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You must change your password before continuing.")
    return user


ActiveUser = Annotated[User, Depends(get_active_user)]


def require_permission(*codes: str, any_of: bool = False) -> Callable[[User], User]:
    def checker(user: ActiveUser) -> User:
        granted = user.role.permission_codes
        ok = any(c in granted for c in codes) if any_of else all(c in granted for c in codes)
        if not ok:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to perform this action.")
        return user

    return checker


def require_role(*roles: str) -> Callable[[User], User]:
    def checker(user: ActiveUser) -> User:
        if user.role_code not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This area is not available for your role.")
        return user

    return checker


def is_sysadmin(user: User) -> bool:
    return user.role_code == SYSTEM_ADMIN


def is_school_admin(user: User) -> bool:
    return user.role_code == SCHOOL_ADMIN


def is_teacher(user: User) -> bool:
    return user.role_code == TEACHER


def is_student(user: User) -> bool:
    return user.role_code == STUDENT


def current_student(db: Session, user: User) -> Student:
    student = db.scalar(select(Student).where(Student.user_id == user.id, Student.is_archived.is_(False)))
    if student is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No learner record is linked to this account.")
    return student


def not_found(entity: str = "Record") -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{entity} not found.")


def forbidden(message: str = "You do not have access to this record.") -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, message)
