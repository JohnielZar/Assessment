from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, or_, select

from app.api.deps import DB, ActiveUser, forbidden, is_sysadmin, not_found, require_permission
from app.core.permissions import STUDENT
from app.core.security import generate_password, hash_password
from app.models import Enrollment, ExaminationAttempt, GradeLevel, Role, Student, User
from app.schemas.common import ORM, Page
from app.services.access import can_view_learner_results, get_class, get_student, students_query
from app.services.analytics import learner_analytics
from app.services.audit import audit
from app.services.pagination import paginate

router = APIRouter(prefix="/learners", tags=["Learner management"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
LRN = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{12}$")]


class LearnerIn(BaseModel):
    lrn: LRN
    first_name: Name
    middle_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    last_name: Name
    sex: Annotated[str, StringConstraints(pattern=r"^[MF]$")] | None = None
    grade_level_id: int | None = None
    school_id: int | None = None
    create_account: bool = False
    class_id: int | None = None


class LearnerOut(ORM):
    id: int
    school_id: int
    lrn: str
    first_name: str
    middle_name: str | None
    last_name: str
    full_name: str
    sex: str | None
    grade_level_id: int | None
    grade_level: str | None
    is_archived: bool
    has_account: bool
    user_id: int | None = None
    username: str | None
    account_active: bool | None
    created_at: datetime
    classes: list[dict[str, Any]] = []


class LearnerCreated(BaseModel):
    learner: LearnerOut
    username: str | None = None
    temporary_password: str | None = None


def learner_out(db, s: Student, with_classes: bool = False) -> LearnerOut:
    out = LearnerOut(
        id=s.id, school_id=s.school_id, lrn=s.lrn, first_name=s.first_name, middle_name=s.middle_name,
        last_name=s.last_name, full_name=s.full_name, sex=s.sex, grade_level_id=s.grade_level_id,
        grade_level=s.grade_level.name if s.grade_level else None, is_archived=s.is_archived,
        has_account=s.user_id is not None, user_id=s.user_id, username=s.user.username if s.user else None,
        account_active=s.user.is_active if s.user else None, created_at=s.created_at,
    )
    if with_classes:
        out.classes = [
            {"class_id": e.class_id, "name": e.school_class.name, "status": e.status}
            for e in db.scalars(select(Enrollment).where(Enrollment.student_id == s.id))
        ]
    return out


def _create_account(db, student: Student) -> tuple[str, str]:
    role = db.scalar(select(Role).where(Role.code == STUDENT))
    username = student.lrn
    if db.scalar(select(User).where(User.username == username)):
        username = f"{student.lrn}-{student.school_id}"
    password = generate_password()
    user = User(username=username, full_name=f"{student.first_name} {student.last_name}",
                password_hash=hash_password(password), role_id=role.id, school_id=student.school_id,
                must_change_password=True)
    db.add(user)
    db.flush()
    student.user_id = user.id
    return username, password


def _school_for(user: User, requested: int | None) -> int:
    if is_sysadmin(user):
        if not (requested or user.school_id):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Select a school for the learner.")
        return requested or user.school_id  # type: ignore[return-value]
    if not user.school_id:
        raise forbidden("Your account is not linked to a school.")
    return user.school_id


@router.get("", response_model=Page[LearnerOut])
def list_learners(
    db: DB, user: ActiveUser, q: str | None = None, grade_level_id: int | None = None, class_id: int | None = None,
    sex: str | None = None, include_archived: bool = False,
    page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
):
    if not user.has_permission("students.manage") and not user.has_permission("analytics.view"):
        raise forbidden()
    query = students_query(user)
    if not include_archived:
        query = query.where(Student.is_archived.is_(False))
    if grade_level_id:
        query = query.where(Student.grade_level_id == grade_level_id)
    if sex in ("M", "F"):
        query = query.where(Student.sex == sex)
    if class_id:
        get_class(db, user, class_id)
        query = query.where(Student.id.in_(select(Enrollment.student_id).where(Enrollment.class_id == class_id)))
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.where(or_(func.lower(Student.first_name).like(like), func.lower(Student.last_name).like(like),
                                Student.lrn.like(like)))
    items, total = paginate(db, query.order_by(Student.last_name, Student.first_name), page, page_size)
    return Page(items=[learner_out(db, s) for s in items], total=total, page=page, page_size=page_size)


@router.post("", response_model=LearnerCreated, status_code=201)
def create_learner(payload: LearnerIn, request: Request, db: DB,
                   user: User = Depends(require_permission("students.manage"))):
    school_id = _school_for(user, payload.school_id)
    if db.scalar(select(Student).where(Student.school_id == school_id, Student.lrn == payload.lrn)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A learner with this LRN is already registered in the school.")
    if payload.grade_level_id and db.get(GradeLevel, payload.grade_level_id) is None:
        raise not_found("Grade level")
    s = Student(school_id=school_id, created_by_id=user.id,
                **payload.model_dump(exclude={"school_id", "create_account", "class_id"}))
    db.add(s)
    db.flush()
    username = password = None
    if payload.create_account:
        username, password = _create_account(db, s)
    if payload.class_id:
        cls = get_class(db, user, payload.class_id, write=True)
        if cls.school_id != school_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The class belongs to another school.")
        db.add(Enrollment(class_id=cls.id, student_id=s.id))
    audit(db, user, "learner.created", "student", s.id, {"lrn": s.lrn}, request)
    db.commit()
    db.refresh(s)
    return LearnerCreated(learner=learner_out(db, s, True), username=username, temporary_password=password)


@router.get("/{student_id}", response_model=LearnerOut)
def get_learner(student_id: int, db: DB, user: ActiveUser):
    return learner_out(db, get_student(db, user, student_id), with_classes=True)


@router.put("/{student_id}", response_model=LearnerOut)
def update_learner(student_id: int, payload: LearnerIn, request: Request, db: DB,
                   user: User = Depends(require_permission("students.manage"))):
    s = get_student(db, user, student_id)
    if payload.lrn != s.lrn and db.scalar(select(Student).where(Student.school_id == s.school_id,
                                                                Student.lrn == payload.lrn)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Another learner already uses this LRN.")
    for k, v in payload.model_dump(exclude={"school_id", "create_account", "class_id"}).items():
        setattr(s, k, v)
    if s.user:
        s.user.full_name = f"{s.first_name} {s.last_name}"
    audit(db, user, "learner.updated", "student", s.id, None, request)
    db.commit()
    return learner_out(db, s, True)


@router.post("/{student_id}/archive", response_model=LearnerOut)
def archive_learner(student_id: int, request: Request, db: DB, archived: bool = True,
                    user: User = Depends(require_permission("students.manage"))):
    s = get_student(db, user, student_id)
    s.is_archived = archived
    if s.user:
        s.user.is_active = not archived
    audit(db, user, "learner.archived" if archived else "learner.restored", "student", s.id, None, request)
    db.commit()
    return learner_out(db, s, True)


@router.post("/{student_id}/account", response_model=LearnerCreated)
def create_learner_account(student_id: int, request: Request, db: DB,
                           user: User = Depends(require_permission("students.manage"))):
    s = get_student(db, user, student_id)
    if s.user_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "This learner already has a portal account.")
    username, password = _create_account(db, s)
    audit(db, user, "learner.account_created", "student", s.id, None, request)
    db.commit()
    db.refresh(s)
    return LearnerCreated(learner=learner_out(db, s, True), username=username, temporary_password=password)


@router.get("/{student_id}/performance")
def learner_performance(student_id: int, db: DB, user: ActiveUser):
    s = get_student(db, user, student_id)
    if not can_view_learner_results(db, user, s):
        raise forbidden("You can view performance only for learners enrolled in your classes.")
    from app.api.deps import is_teacher

    return learner_analytics(db, s, teacher=user if is_teacher(user) else None)


@router.get("/{student_id}/attempts")
def learner_attempts(student_id: int, db: DB, user: ActiveUser):
    s = get_student(db, user, student_id)
    if not can_view_learner_results(db, user, s):
        raise forbidden()
    rows = db.scalars(select(ExaminationAttempt).where(ExaminationAttempt.student_id == s.id)
                      .order_by(ExaminationAttempt.started_at.desc()))
    out = []
    for a in rows:
        if user.role_code == "teacher" and a.assessment.owner_id != user.id:
            continue
        out.append({"attempt_id": a.id, "assessment_id": a.assessment_id, "title": a.assessment.title,
                    "status": a.status, "attempt_number": a.attempt_number,
                    "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None,
                    "percentage": a.result.percentage if a.result else None,
                    "score": a.result.total_score if a.result else None,
                    "max_score": a.result.max_score if a.result else None})
    return out


# ---------------------------------------------------------------- bulk import
IMPORT_COLUMNS = ["lrn", "last_name", "first_name", "middle_name", "sex", "grade_code"]


def _read_rows(filename: str, raw: bytes) -> list[dict[str, str]]:
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        try:
            wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        except Exception as exc:  # openpyxl raises many types for corrupt files
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Could not read the Excel file.") from exc
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        header = [str(h or "").strip().lower() for h in rows[0]]
        return [{header[i]: ("" if v is None else str(v).strip()) for i, v in enumerate(r) if i < len(header)}
                for r in rows[1:] if any(v not in (None, "") for v in r)]
    if name.endswith(".csv") or not name:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "CSV files must be UTF-8 encoded.") from exc
        reader = csv.DictReader(io.StringIO(text))
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items()} for row in reader]
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Upload a .csv or .xlsx file.")


@router.post("/import")
async def import_learners(
    request: Request, db: DB,
    file: UploadFile = File(...),
    class_id: int | None = Form(None),
    create_accounts: bool = Form(False),
    dry_run: bool = Form(True),
    school_id: int | None = Form(None),
    user: User = Depends(require_permission("students.manage")),
):
    """Columns: lrn, last_name, first_name, middle_name, sex (M/F), grade_code (K, G1 ... G12).
    With dry_run=true the file is validated and a preview is returned without saving anything."""
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File is larger than 5 MB.")
    rows = _read_rows(file.filename or "", raw)
    if not rows:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The file has no data rows.")
    if len(rows) > 2000:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Import at most 2,000 learners at a time.")
    missing = {"lrn", "last_name", "first_name"} - set(rows[0].keys())
    if missing:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Missing columns: {', '.join(sorted(missing))}")
    target_school = _school_for(user, school_id)
    cls = get_class(db, user, class_id, write=True) if class_id else None
    if cls and cls.school_id != target_school:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The class belongs to another school.")
    grades = {g.code.lower(): g.id for g in db.scalars(select(GradeLevel))}
    existing = {s.lrn: s for s in db.scalars(select(Student).where(Student.school_id == target_school))}
    seen: set[str] = set()
    preview, errors = [], []
    for n, row in enumerate(rows, start=2):
        lrn = re_digits(row.get("lrn", ""))
        problems = []
        if len(lrn) != 12:
            problems.append("LRN must have 12 digits")
        if lrn in seen:
            problems.append("duplicate LRN in file")
        if not row.get("last_name") or not row.get("first_name"):
            problems.append("first and last name are required")
        sex = (row.get("sex") or "").strip().upper()[:1] or None
        if sex not in (None, "M", "F"):
            problems.append("sex must be M or F")
        grade_code = (row.get("grade_code") or "").strip().lower()
        if grade_code and grade_code not in grades:
            problems.append(f"unknown grade code '{grade_code}'")
        seen.add(lrn)
        action = "update" if lrn in existing else "create"
        if problems:
            errors.append({"row": n, "lrn": lrn, "errors": problems})
            continue
        preview.append({"row": n, "lrn": lrn, "name": f"{row['last_name']}, {row['first_name']}", "action": action,
                        "data": {"first_name": row["first_name"][:100], "last_name": row["last_name"][:100],
                                 "middle_name": (row.get("middle_name") or None), "sex": sex,
                                 "grade_level_id": grades.get(grade_code) if grade_code else None}})
    if dry_run or errors:
        return {"dry_run": True, "valid": len(preview), "errors": errors, "preview": preview[:200],
                "saved": False, "message": "Fix the errors and upload again." if errors else "Validation passed."}
    accounts = []
    created = updated = 0
    for p in preview:
        s = existing.get(p["lrn"])
        if s is None:
            s = Student(school_id=target_school, lrn=p["lrn"], created_by_id=user.id, **p["data"])
            db.add(s)
            db.flush()
            created += 1
        else:
            for k, v in p["data"].items():
                if v is not None:
                    setattr(s, k, v)
            updated += 1
        if create_accounts and s.user_id is None:
            uname, pwd = _create_account(db, s)
            accounts.append({"lrn": s.lrn, "name": f"{s.last_name}, {s.first_name}", "username": uname,
                             "temporary_password": pwd})
        if cls and not db.scalar(select(Enrollment).where(Enrollment.class_id == cls.id, Enrollment.student_id == s.id)):
            db.add(Enrollment(class_id=cls.id, student_id=s.id))
    audit(db, user, "learner.imported", "school", target_school,
          {"created": created, "updated": updated, "accounts": len(accounts), "class_id": class_id}, request)
    db.commit()
    return {"dry_run": False, "saved": True, "created": created, "updated": updated, "errors": [],
            "accounts": accounts,
            "message": f"Imported {created} new and updated {updated} existing learner(s)."}


def re_digits(value: str) -> str:
    v = str(value or "").strip()
    if v.endswith(".0"):
        v = v[:-2]
    return "".join(ch for ch in v if ch.isdigit())


@router.get("/import/template")
def import_template(user: User = Depends(require_permission("students.manage"))):
    from fastapi.responses import Response

    sample = "lrn,last_name,first_name,middle_name,sex,grade_code\n100000000001,Dela Cruz,Juan,Santos,M,G7\n"
    return Response(sample, media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="learner_import_template.csv"'})
