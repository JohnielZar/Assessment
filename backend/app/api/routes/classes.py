from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select

from app.api.deps import (
    DB,
    ActiveUser,
    forbidden,
    is_school_admin,
    is_sysadmin,
    is_teacher,
    not_found,
    require_permission,
)
from app.core.permissions import TEACHER
from app.models import Enrollment, GradeLevel, SchoolClass, Section, Student, Subject, User
from app.schemas.common import ORM, Message
from app.services.access import classes_query, get_class, get_student
from app.services.audit import audit
from app.services.settings_service import get_setting

router = APIRouter(tags=["Classes and sections"])

SchoolYear = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{4}$")]


# ---------------------------------------------------------------- sections
class SectionIn(BaseModel):
    grade_level_id: int
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    school_year: SchoolYear
    adviser_id: int | None = None
    school_id: int | None = None


class SectionOut(ORM):
    id: int
    school_id: int
    grade_level_id: int
    grade_level: str
    name: str
    school_year: str
    adviser_id: int | None
    adviser_name: str | None
    is_archived: bool
    class_count: int = 0


def _section_out(db, s: Section) -> SectionOut:
    return SectionOut(
        id=s.id, school_id=s.school_id, grade_level_id=s.grade_level_id, grade_level=s.grade_level.name, name=s.name,
        school_year=s.school_year, adviser_id=s.adviser_id, adviser_name=s.adviser.full_name if s.adviser else None,
        is_archived=s.is_archived,
        class_count=db.scalar(select(func.count(SchoolClass.id)).where(SchoolClass.section_id == s.id)) or 0,
    )


def _school_scope(user: User, requested: int | None) -> int:
    if is_sysadmin(user):
        if not requested and not user.school_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Select a school.")
        return requested or user.school_id  # type: ignore[return-value]
    if not user.school_id:
        raise forbidden("Your account is not linked to a school.")
    return user.school_id


@router.get("/sections", response_model=list[SectionOut])
def list_sections(db: DB, user: ActiveUser, school_year: str | None = None, grade_level_id: int | None = None,
                  include_archived: bool = False):
    q = select(Section)
    if not is_sysadmin(user):
        q = q.where(Section.school_id == user.school_id)
    if school_year:
        q = q.where(Section.school_year == school_year)
    if grade_level_id:
        q = q.where(Section.grade_level_id == grade_level_id)
    if not include_archived:
        q = q.where(Section.is_archived.is_(False))
    return [_section_out(db, s) for s in db.scalars(q.order_by(Section.grade_level_id, Section.name))]


def _validate_adviser(db, adviser_id: int | None, school_id: int) -> None:
    if adviser_id is None:
        return
    adviser = db.get(User, adviser_id)
    if adviser is None or adviser.school_id != school_id or adviser.role_code != TEACHER:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Adviser must be a teacher of this school.")


@router.post("/sections", response_model=SectionOut, status_code=201)
def create_section(payload: SectionIn, request: Request, db: DB,
                   user: User = Depends(require_permission("sections.manage", "classes.manage", any_of=True))):
    school_id = _school_scope(user, payload.school_id)
    if db.get(GradeLevel, payload.grade_level_id) is None:
        raise not_found("Grade level")
    _validate_adviser(db, payload.adviser_id, school_id)
    if db.scalar(select(Section).where(Section.school_id == school_id, Section.grade_level_id == payload.grade_level_id,
                                       Section.name == payload.name, Section.school_year == payload.school_year)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This section already exists for the school year.")
    s = Section(school_id=school_id, **payload.model_dump(exclude={"school_id"}))
    db.add(s)
    db.flush()
    audit(db, user, "section.created", "section", s.id, {"name": s.name}, request)
    db.commit()
    return _section_out(db, s)


@router.put("/sections/{section_id}", response_model=SectionOut)
def update_section(section_id: int, payload: SectionIn, request: Request, db: DB,
                   user: User = Depends(require_permission("sections.manage", "classes.manage", any_of=True))):
    s = db.get(Section, section_id)
    if s is None:
        raise not_found("Section")
    if not is_sysadmin(user) and s.school_id != user.school_id:
        raise forbidden()
    _validate_adviser(db, payload.adviser_id, s.school_id)
    for k, v in payload.model_dump(exclude={"school_id"}).items():
        setattr(s, k, v)
    audit(db, user, "section.updated", "section", s.id, None, request)
    db.commit()
    return _section_out(db, s)


@router.post("/sections/{section_id}/archive", response_model=SectionOut)
def archive_section(section_id: int, request: Request, db: DB, archived: bool = True,
                    user: User = Depends(require_permission("sections.manage", "classes.manage", any_of=True))):
    s = db.get(Section, section_id)
    if s is None:
        raise not_found("Section")
    if not is_sysadmin(user) and s.school_id != user.school_id:
        raise forbidden()
    s.is_archived = archived
    audit(db, user, "section.archived" if archived else "section.restored", "section", s.id, None, request)
    db.commit()
    return _section_out(db, s)


# ---------------------------------------------------------------- classes
class ClassIn(BaseModel):
    section_id: int
    subject_id: int
    teacher_id: int | None = None
    school_year: SchoolYear | None = None
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    description: str = Field(default="", max_length=2000)


class ClassOut(ORM):
    id: int
    school_id: int
    name: str
    description: str
    school_year: str
    section_id: int
    section: str
    grade_level_id: int
    grade_level: str
    subject_id: int
    subject: str
    teacher_id: int
    teacher_name: str
    is_archived: bool
    learner_count: int = 0
    created_at: datetime


def class_out(db, c: SchoolClass) -> ClassOut:
    return ClassOut(
        id=c.id, school_id=c.school_id, name=c.name, description=c.description, school_year=c.school_year,
        section_id=c.section_id, section=c.section.name, grade_level_id=c.section.grade_level_id,
        grade_level=c.section.grade_level.name, subject_id=c.subject_id, subject=c.subject.name,
        teacher_id=c.teacher_id, teacher_name=c.teacher.full_name, is_archived=c.is_archived,
        learner_count=db.scalar(select(func.count(Enrollment.id)).where(Enrollment.class_id == c.id,
                                                                       Enrollment.status == "active")) or 0,
        created_at=c.created_at,
    )


@router.get("/classes", response_model=list[ClassOut])
def list_classes(db: DB, user: ActiveUser, include_archived: bool = False, school_year: str | None = None,
                 subject_id: int | None = None):
    q = classes_query(user)
    if not include_archived:
        q = q.where(SchoolClass.is_archived.is_(False))
    if school_year:
        q = q.where(SchoolClass.school_year == school_year)
    if subject_id:
        q = q.where(SchoolClass.subject_id == subject_id)
    return [class_out(db, c) for c in db.scalars(q.order_by(SchoolClass.name))]


@router.post("/classes", response_model=ClassOut, status_code=201)
def create_class(payload: ClassIn, request: Request, db: DB, user: User = Depends(require_permission("classes.manage"))):
    section = db.get(Section, payload.section_id)
    if section is None:
        raise not_found("Section")
    if not is_sysadmin(user) and section.school_id != user.school_id:
        raise forbidden()
    subject = db.get(Subject, payload.subject_id)
    if subject is None:
        raise not_found("Subject")
    teacher_id = payload.teacher_id if (payload.teacher_id and not is_teacher(user)) else user.id
    teacher = db.get(User, teacher_id)
    if teacher is None or teacher.role_code != TEACHER or teacher.school_id != section.school_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Assign a teacher from the same school.")
    school_year = payload.school_year or section.school_year or get_setting(db, "general")["current_school_year"]
    if db.scalar(select(SchoolClass).where(SchoolClass.section_id == section.id, SchoolClass.subject_id == subject.id,
                                           SchoolClass.school_year == school_year)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This section already has a class for this subject and school year.")
    c = SchoolClass(
        school_id=section.school_id, section_id=section.id, subject_id=subject.id, teacher_id=teacher.id,
        school_year=school_year, description=payload.description,
        name=payload.name or f"{section.grade_level.name} - {section.name} · {subject.name}",
    )
    db.add(c)
    db.flush()
    audit(db, user, "class.created", "class", c.id, {"name": c.name}, request)
    db.commit()
    return class_out(db, c)


@router.get("/classes/{class_id}", response_model=ClassOut)
def get_class_detail(class_id: int, db: DB, user: ActiveUser):
    return class_out(db, get_class(db, user, class_id))


@router.put("/classes/{class_id}", response_model=ClassOut)
def update_class(class_id: int, payload: ClassIn, request: Request, db: DB,
                 user: User = Depends(require_permission("classes.manage"))):
    c = get_class(db, user, class_id, write=True)
    if payload.name:
        c.name = payload.name
    c.description = payload.description
    if payload.teacher_id and payload.teacher_id != c.teacher_id and (is_sysadmin(user) or is_school_admin(user)):
        teacher = db.get(User, payload.teacher_id)
        if teacher is None or teacher.role_code != TEACHER or teacher.school_id != c.school_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Assign a teacher from the same school.")
        c.teacher_id = teacher.id
    audit(db, user, "class.updated", "class", c.id, None, request)
    db.commit()
    db.refresh(c)
    return class_out(db, c)


@router.post("/classes/{class_id}/archive", response_model=ClassOut)
def archive_class(class_id: int, request: Request, db: DB, archived: bool = True,
                  user: User = Depends(require_permission("classes.manage"))):
    c = get_class(db, user, class_id, write=True)
    c.is_archived = archived
    audit(db, user, "class.archived" if archived else "class.restored", "class", c.id, None, request)
    db.commit()
    return class_out(db, c)


# ---------------------------------------------------------------- enrollment
class RosterEntry(ORM):
    enrollment_id: int
    student_id: int
    lrn: str
    name: str
    sex: str | None
    status: str
    has_account: bool
    enrolled_at: datetime


class EnrollIn(BaseModel):
    student_ids: list[int] = Field(min_length=1, max_length=500)


@router.get("/classes/{class_id}/students", response_model=list[RosterEntry])
def class_roster(class_id: int, db: DB, user: ActiveUser):
    c = get_class(db, user, class_id)
    rows = db.scalars(select(Enrollment).where(Enrollment.class_id == c.id).join(Student)
                      .order_by(Student.last_name, Student.first_name))
    return [RosterEntry(enrollment_id=e.id, student_id=e.student_id, lrn=e.student.lrn, name=e.student.full_name,
                        sex=e.student.sex, status=e.status, has_account=e.student.user_id is not None,
                        enrolled_at=e.enrolled_at) for e in rows]


@router.post("/classes/{class_id}/students", response_model=Message)
def enroll_students(class_id: int, payload: EnrollIn, request: Request, db: DB,
                    user: User = Depends(require_permission("classes.manage"))):
    c = get_class(db, user, class_id, write=True)
    added = 0
    for sid in set(payload.student_ids):
        student = get_student(db, user, sid)
        if student.school_id != c.school_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{student.full_name} belongs to another school.")
        existing = db.scalar(select(Enrollment).where(Enrollment.class_id == c.id, Enrollment.student_id == sid))
        if existing:
            if existing.status != "active":
                existing.status = "active"
                added += 1
            continue
        db.add(Enrollment(class_id=c.id, student_id=sid))
        added += 1
    audit(db, user, "class.enrolled", "class", c.id, {"student_ids": sorted(set(payload.student_ids))}, request)
    db.commit()
    return Message(message=f"{added} learner(s) enrolled.")


@router.delete("/classes/{class_id}/students/{student_id}", response_model=Message)
def unenroll_student(class_id: int, student_id: int, request: Request, db: DB, status_value: str = "dropped",
                     user: User = Depends(require_permission("classes.manage"))):
    c = get_class(db, user, class_id, write=True)
    e = db.scalar(select(Enrollment).where(Enrollment.class_id == c.id, Enrollment.student_id == student_id))
    if e is None:
        raise not_found("Enrollment")
    if status_value not in ("dropped", "transferred"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Status must be 'dropped' or 'transferred'.")
    e.status = status_value
    audit(db, user, "class.unenrolled", "class", c.id, {"student_id": student_id, "status": status_value}, request)
    db.commit()
    return Message(message="Learner removed from the class roster. Their records are kept.")


@router.get("/teachers", response_model=list[dict])
def list_teachers(db: DB, user: ActiveUser, school_id: int | None = None):
    from app.models import Role

    q = select(User).join(Role).where(Role.code == TEACHER, User.is_active.is_(True))
    if is_sysadmin(user):
        if school_id:
            q = q.where(User.school_id == school_id)
    else:
        q = q.where(User.school_id == user.school_id)
    return [{"id": t.id, "full_name": t.full_name, "school_id": t.school_id} for t in db.scalars(q.order_by(User.full_name))]
