from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr, Field, StringConstraints
from sqlalchemy import func, or_, select

from app.api.deps import DB, ActiveUser, forbidden, is_sysadmin, not_found, require_permission
from app.core.permissions import SCHOOL_ADMIN, STUDENT, SYSTEM_ADMIN, TEACHER
from app.core.security import generate_password, hash_password, password_problems
from app.models import Role, School, TeacherProfile, User, UserSession
from app.schemas.common import Page, UserOut
from app.services.audit import audit
from app.services.pagination import paginate

router = APIRouter(prefix="/users", tags=["User management"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=80, pattern=r"^[A-Za-z0-9._@-]+$")]


class TeacherProfileIn(BaseModel):
    employee_number: str | None = Field(default=None, max_length=40)
    position: str | None = Field(default=None, max_length=100)
    department: str | None = Field(default=None, max_length=100)


class UserCreate(BaseModel):
    username: Username
    email: EmailStr | None = None
    full_name: Name
    role: str
    school_id: int | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)
    teacher_profile: TeacherProfileIn | None = None


class UserUpdate(BaseModel):
    email: EmailStr | None = None
    full_name: Name
    role: str | None = None
    school_id: int | None = None
    teacher_profile: TeacherProfileIn | None = None


class UserDetail(UserOut):
    teacher_profile: TeacherProfileIn | None = None


class CreatedUser(BaseModel):
    user: UserDetail
    temporary_password: str | None = None


class PasswordResetOut(BaseModel):
    temporary_password: str


Manager = Annotated[User, Depends(require_permission("users.manage", "users.manage_school", any_of=True))]


def _detail(user: User) -> UserDetail:
    base = UserOut.from_user(user).model_dump()
    tp = user.teacher_profile
    base["teacher_profile"] = (
        TeacherProfileIn(employee_number=tp.employee_number, position=tp.position, department=tp.department)
        if tp
        else None
    )
    return UserDetail(**base)


def _manageable(actor: User, target: User) -> bool:
    if is_sysadmin(actor):
        return True
    # school administrators manage teachers (and view learners) of their own school only
    return (
        actor.has_permission("users.manage_school")
        and target.school_id == actor.school_id
        and target.role_code in (TEACHER, STUDENT)
    )


def _allowed_roles(actor: User) -> set[str]:
    if is_sysadmin(actor):
        return {SYSTEM_ADMIN, SCHOOL_ADMIN, TEACHER, STUDENT}
    return {TEACHER}


@router.get("", response_model=Page[UserDetail])
def list_users(
    db: DB,
    actor: Manager,
    q: str | None = None,
    role: str | None = None,
    school_id: int | None = None,
    active: bool | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
) -> Page[UserDetail]:
    query = select(User).join(Role, Role.id == User.role_id)
    if not is_sysadmin(actor):
        query = query.where(User.school_id == actor.school_id, Role.code.in_([TEACHER, STUDENT, SCHOOL_ADMIN]))
    elif school_id:
        query = query.where(User.school_id == school_id)
    if role:
        query = query.where(Role.code == role)
    if active is not None:
        query = query.where(User.is_active.is_(active))
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.where(or_(func.lower(User.full_name).like(like), func.lower(User.username).like(like),
                                func.lower(User.email).like(like)))
    items, total = paginate(db, query.order_by(User.full_name), page, page_size)
    return Page(items=[_detail(u) for u in items], total=total, page=page, page_size=page_size)


@router.post("", response_model=CreatedUser, status_code=201)
def create_user(payload: UserCreate, request: Request, db: DB, actor: Manager) -> CreatedUser:
    if payload.role not in _allowed_roles(actor):
        raise forbidden("You cannot create accounts with this role.")
    if payload.role == STUDENT:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Create learner accounts from Learner Management.")
    school_id = payload.school_id if is_sysadmin(actor) else actor.school_id
    if payload.role in (SCHOOL_ADMIN, TEACHER) and not school_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A school is required for this role.")
    if school_id and db.get(School, school_id) is None:
        raise not_found("School")
    if db.scalar(select(User).where(func.lower(User.username) == payload.username.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Username is already taken.")
    if payload.email and db.scalar(select(User).where(func.lower(User.email) == payload.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail address is already in use.")
    temp = None
    if payload.password:
        problems = password_problems(payload.password)
        if problems:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(problems))
        password = payload.password
    else:
        password = temp = generate_password()
    role = db.scalar(select(Role).where(Role.code == payload.role))
    if role is None:
        raise not_found("Role")
    user = User(
        username=payload.username,
        email=payload.email.lower() if payload.email else None,
        full_name=payload.full_name,
        password_hash=hash_password(password),
        role_id=role.id,
        school_id=school_id,
        must_change_password=True,
    )
    db.add(user)
    db.flush()
    if payload.role == TEACHER:
        tp = payload.teacher_profile or TeacherProfileIn()
        db.add(TeacherProfile(user_id=user.id, school_id=school_id, **tp.model_dump()))
    audit(db, actor, "user.created", "user", user.id, {"role": payload.role, "username": user.username}, request)
    db.commit()
    db.refresh(user)
    return CreatedUser(user=_detail(user), temporary_password=temp)


@router.get("/{user_id}", response_model=UserDetail)
def get_user(user_id: int, db: DB, actor: Manager) -> UserDetail:
    user = db.get(User, user_id)
    if user is None:
        raise not_found("User")
    if not _manageable(actor, user):
        raise forbidden()
    return _detail(user)


@router.put("/{user_id}", response_model=UserDetail)
def update_user(user_id: int, payload: UserUpdate, request: Request, db: DB, actor: Manager) -> UserDetail:
    user = db.get(User, user_id)
    if user is None:
        raise not_found("User")
    if not _manageable(actor, user):
        raise forbidden()
    if payload.email and db.scalar(
        select(User).where(func.lower(User.email) == payload.email.lower(), User.id != user.id)
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail address is already in use.")
    user.full_name = payload.full_name
    user.email = payload.email.lower() if payload.email else None
    if is_sysadmin(actor):
        if payload.role and payload.role != user.role_code:
            if user.id == actor.id:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot change your own role.")
            role = db.scalar(select(Role).where(Role.code == payload.role))
            if role is None:
                raise not_found("Role")
            user.role_id = role.id
        if payload.school_id is not None:
            if db.get(School, payload.school_id) is None:
                raise not_found("School")
            user.school_id = payload.school_id
    if payload.teacher_profile is not None:
        tp = user.teacher_profile or TeacherProfile(user_id=user.id, school_id=user.school_id)
        for k, v in payload.teacher_profile.model_dump().items():
            setattr(tp, k, v)
        tp.school_id = user.school_id
        db.add(tp)
    audit(db, actor, "user.updated", "user", user.id, payload.model_dump(exclude={"teacher_profile"}, mode="json"), request)
    db.commit()
    db.refresh(user)
    return _detail(user)


def _set_active(user_id: int, active: bool, request: Request, db, actor: User) -> UserDetail:
    user = db.get(User, user_id)
    if user is None:
        raise not_found("User")
    if not _manageable(actor, user):
        raise forbidden()
    if user.id == actor.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot deactivate your own account.")
    user.is_active = active
    if not active:
        now = datetime.now(timezone.utc)
        for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))):
            s.revoked_at = now
    audit(db, actor, "user.activated" if active else "user.deactivated", "user", user.id, None, request)
    db.commit()
    db.refresh(user)
    return _detail(user)


@router.post("/{user_id}/deactivate", response_model=UserDetail)
def deactivate_user(user_id: int, request: Request, db: DB, actor: Manager) -> UserDetail:
    return _set_active(user_id, False, request, db, actor)


@router.post("/{user_id}/activate", response_model=UserDetail)
def activate_user(user_id: int, request: Request, db: DB, actor: Manager) -> UserDetail:
    return _set_active(user_id, True, request, db, actor)


@router.post("/{user_id}/reset-password", response_model=PasswordResetOut)
def admin_reset_password(user_id: int, request: Request, db: DB, actor: ActiveUser) -> PasswordResetOut:
    user = db.get(User, user_id)
    if user is None:
        raise not_found("User")
    allowed = _manageable(actor, user) if actor.has_permission("users.manage") or actor.has_permission(
        "users.manage_school") else False
    # teachers may reset passwords of learner accounts in their school
    if not allowed and actor.has_permission("students.manage") and user.role_code == STUDENT \
            and user.school_id == actor.school_id:
        allowed = True
    if not allowed:
        raise forbidden()
    temp = generate_password()
    user.password_hash = hash_password(temp)
    user.must_change_password = True
    user.locked_until = None
    user.failed_login_count = 0
    now = datetime.now(timezone.utc)
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))):
        s.revoked_at = now
    audit(db, actor, "user.password_reset_by_admin", "user", user.id, None, request)
    db.commit()
    return PasswordResetOut(temporary_password=temp)
