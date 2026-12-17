from __future__ import annotations

import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, or_, select

from app.api.deps import DB, ActiveUser, CurrentUser, get_current_session, not_found
from app.core.config import settings
from app.core.logging import logger
from app.core.rate_limit import client_ip, enforce
from app.core.security import (
    dummy_verify,
    hash_password,
    hash_token,
    new_token,
    password_problems,
    verify_password,
)
from app.models import PasswordResetToken, Student, User, UserSession
from app.schemas.common import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LoginResponse,
    Message,
    ProfileUpdate,
    ResetPasswordRequest,
    SessionOut,
    UserOut,
)
from app.services.audit import audit
from app.services.settings_service import get_setting

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _find_user(db, identifier: str) -> User | None:
    ident = identifier.strip()
    user = db.scalar(
        select(User).where(or_(func.lower(User.username) == ident.lower(), func.lower(User.email) == ident.lower()))
    )
    if user is None and ident.isdigit():
        student = db.scalar(select(Student).where(Student.lrn == ident, Student.user_id.is_not(None)))
        if student is not None:
            user = db.get(User, student.user_id)
    return user


def _set_auth_cookies(response: Response, token: str, csrf: str, expires_at: datetime) -> None:
    max_age = int((expires_at - datetime.now(timezone.utc)).total_seconds())
    common = {"secure": settings.cookie_secure, "samesite": "lax", "path": "/", "max_age": max_age}
    response.set_cookie(settings.session_cookie_name, token, httponly=True, **common)
    response.set_cookie(settings.csrf_cookie_name, csrf, httponly=False, **common)


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, request: Request, response: Response, db: DB) -> LoginResponse:
    enforce(request, "login", settings.rate_limit_login_ip_per_minute)
    enforce(request, "login-id", settings.rate_limit_login_per_minute, identity=payload.identifier.lower())
    sec = get_setting(db, "security")
    user = _find_user(db, payload.identifier)
    now = datetime.now(timezone.utc)
    generic_error = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password.")
    if user is None:
        dummy_verify()
        audit(db, None, "auth.login_failed", "user", None, {"identifier": payload.identifier[:80]}, request)
        db.commit()
        raise generic_error
    if user.locked_until and user.locked_until > now:
        raise HTTPException(status.HTTP_423_LOCKED, "Account temporarily locked after repeated failed sign-ins. Try again later.")
    if not verify_password(payload.password, user.password_hash):
        user.failed_login_count += 1
        if user.failed_login_count >= int(sec["max_failed_logins"]):
            user.locked_until = now + timedelta(minutes=int(sec["lockout_minutes"]))
            user.failed_login_count = 0
            audit(db, user, "auth.account_locked", "user", user.id, None, request)
        audit(db, user, "auth.login_failed", "user", user.id, None, request)
        db.commit()
        raise generic_error
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been deactivated. Contact your administrator.")

    token, csrf = new_token(), new_token(24)
    expires_at = now + timedelta(hours=int(sec.get("session_ttl_hours") or settings.session_ttl_hours))
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            csrf_hash=hash_token(csrf),
            expires_at=expires_at,
            ip_address=client_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:300],
        )
    )
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    audit(db, user, "auth.login", "user", user.id, None, request)
    db.commit()
    db.refresh(user)
    if payload.issue_bearer:
        return LoginResponse(user=UserOut.from_user(user), csrf_token=csrf, access_token=token, expires_at=expires_at)
    _set_auth_cookies(response, token, csrf, expires_at)
    return LoginResponse(user=UserOut.from_user(user), csrf_token=csrf, expires_at=expires_at)


@router.post("/logout", response_model=Message)
def logout(request: Request, response: Response, db: DB, session: UserSession = Depends(get_current_session)) -> Message:
    session.revoked_at = datetime.now(timezone.utc)
    audit(db, session.user, "auth.logout", "user", session.user_id, None, request)
    db.commit()
    _clear_auth_cookies(response)
    return Message(message="Signed out.")


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    return UserOut.from_user(user)


@router.get("/csrf")
def csrf_token(request: Request, response: Response, db: DB, session: UserSession = Depends(get_current_session)) -> dict:
    """Rotate the CSRF token for the current cookie session (e.g. after a page reload)."""
    csrf = new_token(24)
    session.csrf_hash = hash_token(csrf)
    db.commit()
    cookie_token = request.cookies.get(settings.session_cookie_name)
    if cookie_token:
        _set_auth_cookies(response, cookie_token, csrf, session.expires_at)
    return {"csrf_token": csrf}


@router.put("/profile", response_model=UserOut)
def update_profile(payload: ProfileUpdate, request: Request, db: DB, user: ActiveUser) -> UserOut:
    if payload.email:
        clash = db.scalar(select(User).where(func.lower(User.email) == payload.email.lower(), User.id != user.id))
        if clash:
            raise HTTPException(status.HTTP_409_CONFLICT, "That e-mail address is already in use.")
    user.full_name = payload.full_name
    user.email = payload.email.lower() if payload.email else None
    audit(db, user, "user.profile_updated", "user", user.id, None, request)
    db.commit()
    db.refresh(user)
    return UserOut.from_user(user)


@router.post("/change-password", response_model=Message)
def change_password(
    payload: ChangePasswordRequest, request: Request, db: DB, user: CurrentUser,
    session: UserSession = Depends(get_current_session),
) -> Message:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect.")
    problems = password_problems(payload.new_password)
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(problems))
    if verify_password(payload.new_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "New password must be different from the current password.")
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    # revoke all other sessions
    now = datetime.now(timezone.utc)
    for other in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.id != session.id,
                                                      UserSession.revoked_at.is_(None))):
        other.revoked_at = now
    audit(db, user, "auth.password_changed", "user", user.id, None, request)
    db.commit()
    return Message(message="Password updated. Other sessions were signed out.")


def _send_reset_email(user: User, link: str) -> bool:
    if not settings.smtp_host or not user.email:
        return False
    msg = EmailMessage()
    msg["Subject"] = "ASSESSIFY password reset"
    msg["From"] = settings.smtp_from
    msg["To"] = user.email
    msg.set_content(
        f"Hello {user.full_name},\n\nUse this link within {settings.password_reset_ttl_minutes} minutes to reset "
        f"your password:\n{link}\n\nIf you did not request this, you can ignore this message."
    )
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            smtp.starttls()
            if settings.smtp_user and settings.smtp_password:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException) as exc:
        logger.error("password reset e-mail failed", extra={"error": str(exc)})
        return False


@router.post("/forgot-password", response_model=Message)
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: DB) -> Message:
    enforce(request, "forgot", 5)
    generic = Message(
        message="If the account exists and has an e-mail address, a reset link has been sent. "
        "Learners without e-mail should ask their teacher or administrator to reset their password."
    )
    user = _find_user(db, payload.identifier)
    if user is None or not user.is_active:
        return generic
    token = new_token()
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=settings.password_reset_ttl_minutes),
        )
    )
    link = f"{settings.frontend_base_url}/reset-password?token={token}"
    sent = _send_reset_email(user, link)
    if not sent and not settings.is_production:
        # Development convenience only: the link is written to the server log, never to the response.
        logger.warning("password reset link (development, SMTP not configured)", extra={"user_id": user.id, "link": link})
    audit(db, user, "auth.password_reset_requested", "user", user.id, {"emailed": sent}, request)
    db.commit()
    return generic


@router.post("/reset-password", response_model=Message)
def reset_password(payload: ResetPasswordRequest, request: Request, db: DB) -> Message:
    enforce(request, "reset", 10)
    row = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(payload.token)))
    now = datetime.now(timezone.utc)
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This reset link is invalid or has expired.")
    problems = password_problems(payload.new_password)
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(problems))
    user = db.get(User, row.user_id)
    if user is None:
        raise not_found("User")
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    user.failed_login_count = 0
    user.locked_until = None
    row.used_at = now
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))):
        s.revoked_at = now
    audit(db, user, "auth.password_reset", "user", user.id, None, request)
    db.commit()
    return Message(message="Password has been reset. You can now sign in.")


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(db: DB, user: CurrentUser, session: UserSession = Depends(get_current_session)) -> list[SessionOut]:
    now = datetime.now(timezone.utc)
    rows = db.scalars(
        select(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None), UserSession.expires_at > now)
        .order_by(UserSession.last_seen_at.desc())
    )
    out = []
    for r in rows:
        item = SessionOut.model_validate(r)
        item.current = r.id == session.id
        out.append(item)
    return out


@router.delete("/sessions/{session_id}", response_model=Message)
def revoke_session(session_id: int, request: Request, db: DB, user: CurrentUser) -> Message:
    row = db.get(UserSession, session_id)
    if row is None or row.user_id != user.id:
        raise not_found("Session")
    row.revoked_at = datetime.now(timezone.utc)
    audit(db, user, "auth.session_revoked", "session", session_id, None, request)
    db.commit()
    return Message(message="Session revoked.")
