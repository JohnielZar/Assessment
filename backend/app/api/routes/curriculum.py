from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, or_, select

from app.api.deps import DB, ActiveUser, forbidden, is_sysadmin, not_found, require_permission
from app.models import CurriculumVersion, GradeLevel, LearningCompetency, Question, Subject, User
from app.schemas.common import ORM, Message
from app.services.audit import audit

router = APIRouter(tags=["Curriculum"])

Text200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


# ---------------------------------------------------------------- grade levels
class GradeLevelIn(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=50)]
    key_stage: str = Field(default="", max_length=50)
    sort_order: int = 0
    is_active: bool = True


class GradeLevelOut(ORM):
    id: int
    code: str
    name: str
    key_stage: str
    sort_order: int
    is_active: bool


@router.get("/grade-levels", response_model=list[GradeLevelOut])
def list_grade_levels(db: DB, user: ActiveUser, include_inactive: bool = False):
    q = select(GradeLevel).order_by(GradeLevel.sort_order)
    if not include_inactive:
        q = q.where(GradeLevel.is_active.is_(True))
    return list(db.scalars(q))


@router.post("/grade-levels", response_model=GradeLevelOut, status_code=201)
def create_grade_level(payload: GradeLevelIn, request: Request, db: DB,
                       user: User = Depends(require_permission("curriculum.manage"))):
    if db.scalar(select(GradeLevel).where(GradeLevel.code == payload.code)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Grade level code already exists.")
    gl = GradeLevel(**payload.model_dump())
    db.add(gl)
    db.flush()
    audit(db, user, "curriculum.grade_level_created", "grade_level", gl.id, payload.model_dump(), request)
    db.commit()
    return gl


@router.put("/grade-levels/{gl_id}", response_model=GradeLevelOut)
def update_grade_level(gl_id: int, payload: GradeLevelIn, request: Request, db: DB,
                       user: User = Depends(require_permission("curriculum.manage"))):
    gl = db.get(GradeLevel, gl_id)
    if gl is None:
        raise not_found("Grade level")
    if db.scalar(select(GradeLevel).where(GradeLevel.code == payload.code, GradeLevel.id != gl_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Grade level code already exists.")
    for k, v in payload.model_dump().items():
        setattr(gl, k, v)
    audit(db, user, "curriculum.grade_level_updated", "grade_level", gl.id, payload.model_dump(), request)
    db.commit()
    return gl


# ---------------------------------------------------------------- subjects
class SubjectIn(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    description: str = Field(default="", max_length=2000)
    is_active: bool = True


class SubjectOut(ORM):
    id: int
    code: str
    name: str
    description: str
    is_active: bool


@router.get("/subjects", response_model=list[SubjectOut])
def list_subjects(db: DB, user: ActiveUser, include_inactive: bool = False):
    q = select(Subject).order_by(Subject.name)
    if not include_inactive:
        q = q.where(Subject.is_active.is_(True))
    return list(db.scalars(q))


@router.post("/subjects", response_model=SubjectOut, status_code=201)
def create_subject(payload: SubjectIn, request: Request, db: DB,
                   user: User = Depends(require_permission("curriculum.manage"))):
    if db.scalar(select(Subject).where(func.lower(Subject.code) == payload.code.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Subject code already exists.")
    s = Subject(**payload.model_dump())
    db.add(s)
    db.flush()
    audit(db, user, "curriculum.subject_created", "subject", s.id, payload.model_dump(), request)
    db.commit()
    return s


@router.put("/subjects/{subject_id}", response_model=SubjectOut)
def update_subject(subject_id: int, payload: SubjectIn, request: Request, db: DB,
                   user: User = Depends(require_permission("curriculum.manage"))):
    s = db.get(Subject, subject_id)
    if s is None:
        raise not_found("Subject")
    if db.scalar(select(Subject).where(func.lower(Subject.code) == payload.code.lower(), Subject.id != subject_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Subject code already exists.")
    for k, v in payload.model_dump().items():
        setattr(s, k, v)
    audit(db, user, "curriculum.subject_updated", "subject", s.id, payload.model_dump(), request)
    db.commit()
    return s


# ---------------------------------------------------------------- curriculum versions
class CurriculumVersionIn(BaseModel):
    name: Text200
    description: str = Field(default="", max_length=4000)
    effective_school_year: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{4}$")] | None = None
    is_active: bool = True


class CurriculumVersionOut(ORM):
    id: int
    name: str
    description: str
    effective_school_year: str | None
    is_active: bool


@router.get("/curriculum-versions", response_model=list[CurriculumVersionOut])
def list_versions(db: DB, user: ActiveUser):
    return list(db.scalars(select(CurriculumVersion).order_by(CurriculumVersion.name)))


@router.post("/curriculum-versions", response_model=CurriculumVersionOut, status_code=201)
def create_version(payload: CurriculumVersionIn, request: Request, db: DB,
                   user: User = Depends(require_permission("curriculum.manage"))):
    if db.scalar(select(CurriculumVersion).where(CurriculumVersion.name == payload.name)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A curriculum version with this name exists.")
    v = CurriculumVersion(**payload.model_dump())
    db.add(v)
    db.flush()
    audit(db, user, "curriculum.version_created", "curriculum_version", v.id, payload.model_dump(), request)
    db.commit()
    return v


@router.put("/curriculum-versions/{version_id}", response_model=CurriculumVersionOut)
def update_version(version_id: int, payload: CurriculumVersionIn, request: Request, db: DB,
                   user: User = Depends(require_permission("curriculum.manage"))):
    v = db.get(CurriculumVersion, version_id)
    if v is None:
        raise not_found("Curriculum version")
    for k, val in payload.model_dump().items():
        setattr(v, k, val)
    audit(db, user, "curriculum.version_updated", "curriculum_version", v.id, payload.model_dump(), request)
    db.commit()
    return v


# ---------------------------------------------------------------- competencies
class CompetencyIn(BaseModel):
    curriculum_version_id: int
    subject_id: int
    grade_level_id: int
    quarter: int = Field(ge=1, le=4)
    code: str | None = Field(default=None, max_length=60)
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=2000)]
    source_reference: str | None = Field(default=None, max_length=2000)
    is_illustrative: bool = False
    school_wide: bool = True


class CompetencyOut(ORM):
    id: int
    curriculum_version_id: int
    curriculum_version: str
    subject_id: int
    subject: str
    grade_level_id: int
    grade_level: str
    quarter: int
    code: str | None
    description: str
    source_reference: str | None
    is_illustrative: bool
    is_verified: bool
    verified_at: datetime | None
    school_id: int | None
    is_active: bool
    question_count: int = 0


def _comp_out(db, c: LearningCompetency) -> CompetencyOut:
    return CompetencyOut(
        id=c.id, curriculum_version_id=c.curriculum_version_id, curriculum_version=c.curriculum_version.name,
        subject_id=c.subject_id, subject=c.subject.name, grade_level_id=c.grade_level_id, grade_level=c.grade_level.name,
        quarter=c.quarter, code=c.code, description=c.description, source_reference=c.source_reference,
        is_illustrative=c.is_illustrative, is_verified=c.is_verified, verified_at=c.verified_at, school_id=c.school_id,
        is_active=c.is_active,
        question_count=db.scalar(select(func.count(Question.id)).where(Question.competency_id == c.id,
                                                                     Question.is_archived.is_(False))) or 0,
    )


def _comp_visible(user: User):
    if is_sysadmin(user):
        return True
    return or_(LearningCompetency.school_id.is_(None), LearningCompetency.school_id == user.school_id)


@router.get("/competencies", response_model=list[CompetencyOut])
def list_competencies(
    db: DB, user: ActiveUser,
    subject_id: int | None = None, grade_level_id: int | None = None, quarter: int | None = Query(None, ge=1, le=4),
    curriculum_version_id: int | None = None, q: str | None = None, include_inactive: bool = False,
):
    query = select(LearningCompetency).where(_comp_visible(user))
    if subject_id:
        query = query.where(LearningCompetency.subject_id == subject_id)
    if grade_level_id:
        query = query.where(LearningCompetency.grade_level_id == grade_level_id)
    if quarter:
        query = query.where(LearningCompetency.quarter == quarter)
    if curriculum_version_id:
        query = query.where(LearningCompetency.curriculum_version_id == curriculum_version_id)
    if not include_inactive:
        query = query.where(LearningCompetency.is_active.is_(True))
    if q:
        like = f"%{q.lower()}%"
        query = query.where(or_(func.lower(LearningCompetency.description).like(like),
                                func.lower(LearningCompetency.code).like(like)))
    rows = db.scalars(query.order_by(LearningCompetency.grade_level_id, LearningCompetency.quarter,
                                     LearningCompetency.code).limit(500))
    return [_comp_out(db, c) for c in rows]


def _check_refs(db, payload: CompetencyIn) -> None:
    if db.get(CurriculumVersion, payload.curriculum_version_id) is None:
        raise not_found("Curriculum version")
    if db.get(Subject, payload.subject_id) is None:
        raise not_found("Subject")
    if db.get(GradeLevel, payload.grade_level_id) is None:
        raise not_found("Grade level")


@router.post("/competencies", response_model=CompetencyOut, status_code=201)
def create_competency(payload: CompetencyIn, request: Request, db: DB,
                      user: User = Depends(require_permission("competencies.manage"))):
    _check_refs(db, payload)
    data = payload.model_dump(exclude={"school_wide"})
    c = LearningCompetency(**data, created_by_id=user.id,
                           school_id=None if (is_sysadmin(user) and payload.school_wide) else user.school_id)
    db.add(c)
    db.flush()
    audit(db, user, "competency.created", "competency", c.id, {"description": c.description[:120]}, request)
    db.commit()
    return _comp_out(db, c)


def _editable(user: User, c: LearningCompetency) -> None:
    if is_sysadmin(user):
        return
    if c.school_id is None or c.school_id != user.school_id:
        raise forbidden("Only a system administrator can edit platform-wide competencies.")


@router.put("/competencies/{cid}", response_model=CompetencyOut)
def update_competency(cid: int, payload: CompetencyIn, request: Request, db: DB,
                      user: User = Depends(require_permission("competencies.manage"))):
    c = db.get(LearningCompetency, cid)
    if c is None:
        raise not_found("Competency")
    _editable(user, c)
    _check_refs(db, payload)
    changed_text = c.description != payload.description
    for k, v in payload.model_dump(exclude={"school_wide"}).items():
        setattr(c, k, v)
    if changed_text:
        c.is_verified, c.verified_by_id, c.verified_at = False, None, None
    audit(db, user, "competency.updated", "competency", c.id, None, request)
    db.commit()
    return _comp_out(db, c)


class VerifyIn(BaseModel):
    source_reference: str = Field(min_length=3, max_length=2000,
                                  description="Citation of the official curriculum guide used to verify the competency")


@router.post("/competencies/{cid}/verify", response_model=CompetencyOut)
def verify_competency(cid: int, payload: VerifyIn, request: Request, db: DB,
                      user: User = Depends(require_permission("competencies.manage"))):
    c = db.get(LearningCompetency, cid)
    if c is None:
        raise not_found("Competency")
    if not is_sysadmin(user) and c.school_id not in (None, user.school_id):
        raise forbidden()
    c.is_verified = True
    c.is_illustrative = False
    c.source_reference = payload.source_reference
    c.verified_by_id = user.id
    c.verified_at = datetime.now(timezone.utc)
    audit(db, user, "competency.verified", "competency", c.id, {"source": payload.source_reference[:200]}, request)
    db.commit()
    return _comp_out(db, c)


@router.post("/competencies/{cid}/archive", response_model=Message)
def archive_competency(cid: int, request: Request, db: DB,
                       user: User = Depends(require_permission("competencies.manage"))):
    c = db.get(LearningCompetency, cid)
    if c is None:
        raise not_found("Competency")
    _editable(user, c)
    c.is_active = False
    audit(db, user, "competency.archived", "competency", c.id, None, request)
    db.commit()
    return Message(message="Competency archived.")


class ImportResult(BaseModel):
    created: int
    errors: list[str]


@router.post("/competencies/import", response_model=ImportResult)
async def import_competencies(
    request: Request, db: DB,
    file: UploadFile = File(...),
    curriculum_version_id: int = Form(...),
    is_illustrative: bool = Form(False),
    user: User = Depends(require_permission("competencies.manage")),
):
    """CSV columns: subject_code, grade_code, quarter, code, description, source_reference"""
    if db.get(CurriculumVersion, curriculum_version_id) is None:
        raise not_found("Curriculum version")
    raw = await file.read(2_000_000)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The file must be UTF-8 encoded CSV.") from exc
    reader = csv.DictReader(io.StringIO(text))
    required = {"subject_code", "grade_code", "quarter", "description"}
    if not reader.fieldnames or not required.issubset({f.strip() for f in reader.fieldnames}):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "CSV must have columns: subject_code, grade_code, quarter, code, description, source_reference")
    subjects = {s.code.lower(): s for s in db.scalars(select(Subject))}
    grades = {g.code.lower(): g for g in db.scalars(select(GradeLevel))}
    created, errors = 0, []
    for n, row in enumerate(reader, start=2):
        row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
        subj, grade = subjects.get(row["subject_code"].lower()), grades.get(row["grade_code"].lower())
        try:
            quarter = int(row["quarter"])
        except ValueError:
            quarter = 0
        if not subj or not grade or quarter not in (1, 2, 3, 4) or len(row["description"]) < 5:
            errors.append(f"Row {n}: invalid subject, grade, quarter or description.")
            continue
        db.add(LearningCompetency(
            curriculum_version_id=curriculum_version_id, subject_id=subj.id, grade_level_id=grade.id, quarter=quarter,
            code=row.get("code") or None, description=row["description"][:2000],
            source_reference=row.get("source_reference") or None, is_illustrative=is_illustrative,
            school_id=None if is_sysadmin(user) else user.school_id, created_by_id=user.id))
        created += 1
    audit(db, user, "competency.imported", "curriculum_version", curriculum_version_id,
          {"created": created, "errors": len(errors)}, request)
    db.commit()
    return ImportResult(created=created, errors=errors[:100])
