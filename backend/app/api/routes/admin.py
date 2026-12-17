"""Schools, roles & permissions, audit logs and notifications."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr, Field, StringConstraints
from sqlalchemy import func, select, update

from app.api.deps import DB, ActiveUser, forbidden, is_sysadmin, not_found, require_permission
from app.core.permissions import PROTECTED_ADMIN_PERMISSIONS, SYSTEM_ADMIN
from app.models import AuditLog, Notification, Permission, Role, School, User
from app.schemas.common import ORM, Message, Page
from app.services.audit import audit
from app.services.pagination import paginate

router = APIRouter(tags=["Administration"])


# ---------------------------------------------------------------- schools
class SchoolIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    school_code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9A-Za-z-]{3,20}$")] | None = None
    region: str | None = Field(default=None, max_length=100)
    division: str | None = Field(default=None, max_length=150)
    district: str | None = Field(default=None, max_length=150)
    address: str | None = Field(default=None, max_length=300)
    contact_email: EmailStr | None = None
    head_name: str | None = Field(default=None, max_length=200)
    is_active: bool = True


class SchoolOut(ORM):
    id: int
    name: str
    school_code: str | None
    region: str | None
    division: str | None
    district: str | None
    address: str | None
    contact_email: str | None
    head_name: str | None
    is_active: bool
    created_at: datetime
    teacher_count: int = 0
    learner_count: int = 0


def _school_out(db, school: School) -> SchoolOut:
    from app.core.permissions import TEACHER
    from app.models import Student

    out = SchoolOut.model_validate(school)
    out.teacher_count = db.scalar(
        select(func.count(User.id)).join(Role).where(User.school_id == school.id, Role.code == TEACHER)
    ) or 0
    out.learner_count = db.scalar(
        select(func.count(Student.id)).where(Student.school_id == school.id, Student.is_archived.is_(False))
    ) or 0
    return out


@router.get("/schools", response_model=list[SchoolOut])
def list_schools(db: DB, user: ActiveUser) -> list[SchoolOut]:
    query = select(School).order_by(School.name)
    if not is_sysadmin(user):
        query = query.where(School.id == user.school_id)
    return [_school_out(db, s) for s in db.scalars(query)]


@router.post("/schools", response_model=SchoolOut, status_code=201)
def create_school(payload: SchoolIn, request: Request, db: DB,
                  user: User = Depends(require_permission("schools.manage"))) -> SchoolOut:
    if payload.school_code and db.scalar(select(School).where(School.school_code == payload.school_code)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A school with this School ID already exists.")
    school = School(**payload.model_dump())
    db.add(school)
    db.flush()
    audit(db, user, "school.created", "school", school.id, {"name": school.name}, request)
    db.commit()
    return _school_out(db, school)


@router.get("/schools/{school_id}", response_model=SchoolOut)
def get_school(school_id: int, db: DB, user: ActiveUser) -> SchoolOut:
    school = db.get(School, school_id)
    if school is None:
        raise not_found("School")
    if not is_sysadmin(user) and user.school_id != school_id:
        raise forbidden()
    return _school_out(db, school)


@router.put("/schools/{school_id}", response_model=SchoolOut)
def update_school(school_id: int, payload: SchoolIn, request: Request, db: DB,
                  user: User = Depends(require_permission("schools.manage"))) -> SchoolOut:
    school = db.get(School, school_id)
    if school is None:
        raise not_found("School")
    if payload.school_code and db.scalar(
        select(School).where(School.school_code == payload.school_code, School.id != school_id)
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "A school with this School ID already exists.")
    for k, v in payload.model_dump().items():
        setattr(school, k, v)
    audit(db, user, "school.updated", "school", school.id, None, request)
    db.commit()
    return _school_out(db, school)


# ---------------------------------------------------------------- roles & permissions
class PermissionOut(ORM):
    id: int
    code: str
    description: str


class RoleOut(ORM):
    id: int
    code: str
    name: str
    description: str
    permissions: list[str]


class RolePermissionsIn(BaseModel):
    permissions: list[str]


@router.get("/roles", response_model=list[RoleOut])
def list_roles(db: DB, user: User = Depends(require_permission("users.manage", "users.manage_school", any_of=True))):
    return [
        RoleOut(id=r.id, code=r.code, name=r.name, description=r.description, permissions=sorted(r.permission_codes))
        for r in db.scalars(select(Role).order_by(Role.id))
    ]


@router.get("/permissions", response_model=list[PermissionOut])
def list_permissions(db: DB, user: User = Depends(require_permission("roles.manage"))):
    return list(db.scalars(select(Permission).order_by(Permission.code)))


@router.put("/roles/{role_id}/permissions", response_model=RoleOut)
def set_role_permissions(role_id: int, payload: RolePermissionsIn, request: Request, db: DB,
                         user: User = Depends(require_permission("roles.manage"))) -> RoleOut:
    role = db.get(Role, role_id)
    if role is None:
        raise not_found("Role")
    wanted = set(payload.permissions)
    if role.code == SYSTEM_ADMIN and not PROTECTED_ADMIN_PERMISSIONS.issubset(wanted):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "The System Administrator role must keep: " + ", ".join(sorted(PROTECTED_ADMIN_PERMISSIONS)),
        )
    perms = list(db.scalars(select(Permission).where(Permission.code.in_(wanted))))
    unknown = wanted - {p.code for p in perms}
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown permissions: {', '.join(sorted(unknown))}")
    before = sorted(role.permission_codes)
    role.permissions = perms
    audit(db, user, "role.permissions_updated", "role", role.id,
          {"role": role.code, "before": before, "after": sorted(wanted)}, request)
    db.commit()
    db.refresh(role)
    return RoleOut(id=role.id, code=role.code, name=role.name, description=role.description,
                   permissions=sorted(role.permission_codes))


# ---------------------------------------------------------------- audit logs
class AuditOut(ORM):
    id: int
    action: str
    entity_type: str | None
    entity_id: str | None
    details: dict[str, Any] | None
    ip_address: str | None
    created_at: datetime
    user_name: str | None = None


@router.get("/audit-logs", response_model=Page[AuditOut])
def list_audit_logs(
    db: DB,
    user: User = Depends(require_permission("audit.view")),
    action: str | None = None,
    user_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> Page[AuditOut]:
    query = select(AuditLog).order_by(AuditLog.created_at.desc())
    if not is_sysadmin(user):
        query = query.where(AuditLog.school_id == user.school_id)
    if action:
        query = query.where(AuditLog.action.like(f"{action}%"))
    if user_id:
        query = query.where(AuditLog.user_id == user_id)
    if date_from:
        query = query.where(AuditLog.created_at >= date_from)
    if date_to:
        query = query.where(AuditLog.created_at <= date_to)
    items, total = paginate(db, query, page, page_size)
    out = []
    for row in items:
        item = AuditOut.model_validate(row)
        item.user_name = row.user.full_name if row.user else None
        out.append(item)
    return Page(items=out, total=total, page=page, page_size=page_size)


# ---------------------------------------------------------------- notifications
class NotificationOut(ORM):
    id: int
    title: str
    message: str
    link: str | None
    is_read: bool
    created_at: datetime


class NotificationList(BaseModel):
    items: list[NotificationOut]
    unread: int


@router.get("/notifications", response_model=NotificationList)
def list_notifications(db: DB, user: ActiveUser, limit: int = Query(30, ge=1, le=100)) -> NotificationList:
    rows = db.scalars(
        select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(limit)
    )
    unread = db.scalar(
        select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.is_read.is_(False))
    ) or 0
    return NotificationList(items=[NotificationOut.model_validate(r) for r in rows], unread=unread)


@router.post("/notifications/{notification_id}/read", response_model=Message)
def mark_read(notification_id: int, db: DB, user: ActiveUser) -> Message:
    row = db.get(Notification, notification_id)
    if row is None or row.user_id != user.id:
        raise not_found("Notification")
    row.is_read = True
    db.commit()
    return Message(message="Marked as read.")


@router.post("/notifications/read-all", response_model=Message)
def mark_all_read(db: DB, user: ActiveUser) -> Message:
    db.execute(update(Notification).where(Notification.user_id == user.id).values(is_read=True))
    db.commit()
    return Message(message="All notifications marked as read.")
