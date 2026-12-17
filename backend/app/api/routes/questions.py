from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import func, or_, select

from app.api.deps import DB, not_found, require_permission
from app.models import (
    Assessment,
    AssessmentQuestion,
    Attachment,
    ExaminationAttempt,
    GradeLevel,
    GradingRubric,
    ItemAnalysisResult,
    LearningCompetency,
    Question,
    QuestionOption,
    QuestionTag,
    StudentAnswer,
    Subject,
    User,
)
from app.models.assessment import COGNITIVE_LEVELS, DIFFICULTIES, QUESTION_TYPES
from app.schemas.common import ORM, Message, Page
from app.services.access import get_question, get_rubric, questions_query
from app.services.audit import audit
from app.services.grading import grade_attempt
from app.services.pagination import paginate
from app.services.questions import OPTION_TYPES, validate_question, validate_rubric
from app.services.reports import safe_cell, unescape_row

router = APIRouter(tags=["Question bank"])

Manage = Annotated[User, Depends(require_permission("questions.manage"))]


class OptionIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    is_correct: bool = False


class QuestionIn(BaseModel):
    question_type: str
    stem: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=10000)]
    options: list[OptionIn] = Field(default_factory=list, max_length=10)
    answer_key: dict[str, Any] = Field(default_factory=dict)
    explanation: str = Field(default="", max_length=10000)
    learning_objective: str = Field(default="", max_length=2000)
    difficulty: str = "moderate"
    cognitive_level: str = "remember"
    points: float = Field(default=1, gt=0, le=100)
    language: str = Field(default="English", max_length=30)
    subject_id: int | None = None
    grade_level_id: int | None = None
    quarter: int | None = Field(default=None, ge=1, le=4)
    competency_id: int | None = None
    image_attachment_id: int | None = None
    rubric_id: int | None = None
    tags: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]] = Field(
        default_factory=list, max_length=20)
    visibility: str = "private"
    source: str = "manual"
    ai_provider: str | None = None

    @field_validator("question_type")
    @classmethod
    def _qt(cls, v: str) -> str:
        if v not in QUESTION_TYPES:
            raise ValueError(f"must be one of {', '.join(QUESTION_TYPES)}")
        return v

    @field_validator("difficulty")
    @classmethod
    def _d(cls, v: str) -> str:
        if v not in DIFFICULTIES:
            raise ValueError("must be easy, moderate or difficult")
        return v

    @field_validator("cognitive_level")
    @classmethod
    def _c(cls, v: str) -> str:
        if v not in COGNITIVE_LEVELS:
            raise ValueError(f"must be one of {', '.join(COGNITIVE_LEVELS)}")
        return v

    @field_validator("visibility")
    @classmethod
    def _v(cls, v: str) -> str:
        if v not in ("private", "school"):
            raise ValueError("must be private or school")
        return v

    @field_validator("source")
    @classmethod
    def _s(cls, v: str) -> str:
        return v if v in ("manual", "ai", "template", "import") else "manual"


class OptionOut(ORM):
    id: int
    label: str
    text: str
    is_correct: bool


class QuestionOut(ORM):
    id: int
    question_type: str
    stem: str
    options: list[OptionOut]
    answer_key: dict[str, Any]
    explanation: str
    learning_objective: str
    difficulty: str
    cognitive_level: str
    points: float
    language: str
    subject_id: int | None
    subject: str | None
    grade_level_id: int | None
    grade_level: str | None
    quarter: int | None
    competency_id: int | None
    competency: str | None
    competency_verified: bool | None
    image_attachment_id: int | None
    image_url: str | None
    rubric_id: int | None
    rubric: list[dict[str, Any]] | None
    tags: list[str]
    visibility: str
    source: str
    ai_provider: str | None
    review_status: str
    is_archived: bool
    owner_id: int
    owner_name: str
    usage_count: int = 0
    can_edit: bool = False
    created_at: datetime
    updated_at: datetime


def question_out(db, q: Question, user: User | None = None) -> QuestionOut:
    usage = db.scalar(select(func.count(AssessmentQuestion.id)).where(AssessmentQuestion.question_id == q.id)) or 0
    return QuestionOut(
        id=q.id, question_type=q.question_type, stem=q.stem,
        options=[OptionOut(id=o.id, label=o.label, text=o.text, is_correct=o.is_correct) for o in q.options],
        answer_key=q.answer_key or {}, explanation=q.explanation, learning_objective=q.learning_objective,
        difficulty=q.difficulty, cognitive_level=q.cognitive_level, points=q.points, language=q.language,
        subject_id=q.subject_id, subject=q.subject.name if q.subject else None, grade_level_id=q.grade_level_id,
        grade_level=q.grade_level.name if q.grade_level else None, quarter=q.quarter, competency_id=q.competency_id,
        competency=q.competency.description if q.competency else None,
        competency_verified=q.competency.is_verified if q.competency else None,
        image_attachment_id=q.image_attachment_id,
        image_url=f"/api/files/{q.image_attachment_id}" if q.image_attachment_id else None,
        rubric_id=q.rubric_id, rubric=q.rubric.criteria if q.rubric else None,
        tags=sorted(t.tag for t in q.tags), visibility=q.visibility, source=q.source, ai_provider=q.ai_provider,
        review_status=q.review_status, is_archived=q.is_archived, owner_id=q.owner_id, owner_name=q.owner.full_name,
        usage_count=usage, can_edit=bool(user and (user.id == q.owner_id or user.role_code == "system_admin")),
        created_at=q.created_at, updated_at=q.updated_at,
    )


def _check_refs(db, user: User, payload: QuestionIn) -> None:
    if payload.subject_id and db.get(Subject, payload.subject_id) is None:
        raise not_found("Subject")
    if payload.grade_level_id and db.get(GradeLevel, payload.grade_level_id) is None:
        raise not_found("Grade level")
    if payload.competency_id:
        comp = db.get(LearningCompetency, payload.competency_id)
        if comp is None or (comp.school_id not in (None, user.school_id) and user.role_code != "system_admin"):
            raise not_found("Competency")
    if payload.image_attachment_id and db.get(Attachment, payload.image_attachment_id) is None:
        raise not_found("Image")
    if payload.rubric_id:
        get_rubric(db, user, payload.rubric_id)


def _payload_dict(payload: QuestionIn) -> dict[str, Any]:
    data = payload.model_dump()
    data["options"] = [o.model_dump() for o in payload.options]
    return data


def _normalize_key(payload: QuestionIn) -> dict[str, Any]:
    key = dict(payload.answer_key or {})
    if payload.question_type in OPTION_TYPES and payload.options:
        key.pop("value", None)
    return key


def create_question(db, user: User, payload: QuestionIn, review_status: str = "approved") -> Question:
    _check_refs(db, user, payload)
    errors = validate_question(_payload_dict(payload))
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(errors))
    q = Question(
        owner_id=user.id, school_id=user.school_id,
        **payload.model_dump(exclude={"options", "tags", "answer_key"}),
        answer_key=_normalize_key(payload), review_status=review_status,
    )
    q.options = [QuestionOption(label=chr(65 + i), text=o.text, is_correct=o.is_correct, sort_order=i)
                 for i, o in enumerate(payload.options)] if payload.question_type in OPTION_TYPES else []
    q.tags = [QuestionTag(tag=t.lower()) for t in dict.fromkeys(t.lower() for t in payload.tags)]
    db.add(q)
    db.flush()
    return q


@router.get("/questions", response_model=Page[QuestionOut])
def list_questions(
    db: DB, user: Manage,
    q: str | None = None, subject_id: int | None = None, grade_level_id: int | None = None,
    quarter: int | None = Query(None, ge=1, le=4), competency_id: int | None = None,
    question_type: str | None = None, difficulty: str | None = None, cognitive_level: str | None = None,
    tag: str | None = None, source: str | None = None, include_archived: bool = False, mine_only: bool = False,
    exclude_assessment_id: int | None = None,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
):
    query = questions_query(user)
    if not include_archived:
        query = query.where(Question.is_archived.is_(False))
    if mine_only:
        query = query.where(Question.owner_id == user.id)
    for col, val in ((Question.subject_id, subject_id), (Question.grade_level_id, grade_level_id),
                     (Question.quarter, quarter), (Question.competency_id, competency_id),
                     (Question.question_type, question_type), (Question.difficulty, difficulty),
                     (Question.cognitive_level, cognitive_level), (Question.source, source)):
        if val:
            query = query.where(col == val)
    if tag:
        query = query.where(Question.id.in_(select(QuestionTag.question_id).where(QuestionTag.tag == tag.lower())))
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.where(or_(func.lower(Question.stem).like(like), func.lower(Question.explanation).like(like)))
    if exclude_assessment_id:
        query = query.where(Question.id.not_in(
            select(AssessmentQuestion.question_id).where(AssessmentQuestion.assessment_id == exclude_assessment_id)))
    items, total = paginate(db, query.order_by(Question.updated_at.desc()), page, page_size)
    return Page(items=[question_out(db, x, user) for x in items], total=total, page=page, page_size=page_size)


@router.post("/questions", response_model=QuestionOut, status_code=201)
def create(payload: QuestionIn, request: Request, db: DB, user: Manage):
    q = create_question(db, user, payload)
    audit(db, user, "question.created", "question", q.id, {"type": q.question_type}, request)
    db.commit()
    return question_out(db, q, user)


@router.get("/questions/tags", response_model=list[str])
def list_tags(db: DB, user: Manage):
    sub = questions_query(user).with_only_columns(Question.id)
    return list(db.scalars(select(QuestionTag.tag).where(QuestionTag.question_id.in_(sub)).distinct().order_by(QuestionTag.tag)))


@router.get("/questions/export")
def export_questions(db: DB, user: Manage, fmt: str = Query("json", alias="format", pattern="^(json|csv)$"),
                     subject_id: int | None = None, ids: str | None = None):
    query = questions_query(user).where(Question.is_archived.is_(False))
    if subject_id:
        query = query.where(Question.subject_id == subject_id)
    if ids:
        id_list = [int(i) for i in ids.split(",") if i.strip().isdigit()]
        query = query.where(Question.id.in_(id_list))
    rows = list(db.scalars(query.order_by(Question.id).limit(5000)))
    if fmt == "json":
        data = [{
            "question_type": q.question_type, "stem": q.stem,
            "options": [{"text": o.text, "is_correct": o.is_correct} for o in q.options],
            "answer_key": q.answer_key, "explanation": q.explanation, "learning_objective": q.learning_objective,
            "difficulty": q.difficulty, "cognitive_level": q.cognitive_level, "points": q.points,
            "language": q.language, "quarter": q.quarter,
            "subject_code": q.subject.code if q.subject else None,
            "grade_code": q.grade_level.code if q.grade_level else None,
            "competency_code": q.competency.code if q.competency else None,
            "tags": [t.tag for t in q.tags],
        } for q in rows]
        body = json.dumps({"format": "assessify-questions", "version": 1, "questions": data}, ensure_ascii=False, indent=2)
        return Response(body, media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="question_bank.json"'})
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["question_type", "stem", "option_a", "option_b", "option_c", "option_d", "option_e", "correct",
                "acceptable_answers", "explanation", "difficulty", "cognitive_level", "points", "subject_code",
                "grade_code", "quarter", "competency_code", "tags"])
    for q in rows:
        opts = [o.text for o in q.options] + [""] * (5 - len(q.options))
        if q.options:
            correct = next((o.label for o in q.options if o.is_correct), "")
        elif q.question_type == "true_false":
            correct = "TRUE" if (q.answer_key or {}).get("value") else "FALSE"
        else:
            correct = ""
        acceptable = "|".join((q.answer_key or {}).get("acceptable", []))
        w.writerow([safe_cell(v) for v in (
            q.question_type, q.stem, *opts[:5], correct, acceptable, q.explanation, q.difficulty,
            q.cognitive_level, q.points, q.subject.code if q.subject else "",
            q.grade_level.code if q.grade_level else "", q.quarter or "",
            q.competency.code if q.competency else "", ";".join(t.tag for t in q.tags))])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="question_bank.csv"'})


def _row_to_payload(row: dict[str, Any], lookups: dict[str, dict[str, int]]) -> QuestionIn:
    qtype = (row.get("question_type") or "").strip()
    options: list[dict[str, Any]] = []
    key: dict[str, Any] = {}
    if "options" in row or "answer_key" in row:  # JSON format
        options = row.get("options") or []
        key = row.get("answer_key") or {}
    else:  # CSV format
        correct = (row.get("correct") or "").strip()
        letters = ["a", "b", "c", "d", "e"]
        texts = [(row.get(f"option_{letter}") or "").strip() for letter in letters]
        if qtype in OPTION_TYPES and any(texts):
            options = [{"text": t, "is_correct": correct.upper() == letter.upper()} for letter, t in zip(letters, texts) if t]
        if qtype == "true_false":
            key = {"value": correct.lower() in ("true", "t", "tama", "1", "yes")}
        acceptable = [a for a in (row.get("acceptable_answers") or "").split("|") if a.strip()]
        if acceptable:
            key["acceptable"] = acceptable
    tags = row.get("tags") or []
    if isinstance(tags, str):
        tags = [t for t in tags.split(";") if t.strip()]
    quarter = row.get("quarter")
    return QuestionIn(
        question_type=qtype, stem=row.get("stem") or "", options=[OptionIn(**o) for o in options], answer_key=key,
        explanation=row.get("explanation") or "", learning_objective=row.get("learning_objective") or "",
        difficulty=row.get("difficulty") or "moderate", cognitive_level=row.get("cognitive_level") or "remember",
        points=float(row.get("points") or 1), language=row.get("language") or "English",
        quarter=int(quarter) if str(quarter or "").isdigit() else None,
        subject_id=lookups["subject"].get(str(row.get("subject_code") or "").lower()),
        grade_level_id=lookups["grade"].get(str(row.get("grade_code") or "").lower()),
        competency_id=lookups["competency"].get(str(row.get("competency_code") or "").lower()),
        tags=tags, source="import",
    )


@router.post("/questions/import")
async def import_questions(request: Request, db: DB, user: Manage, file: UploadFile = File(...),
                           dry_run: bool = Form(True)):
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File is larger than 5 MB.")
    name = (file.filename or "").lower()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "File must be UTF-8 encoded.") from exc
    if name.endswith(".json"):
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid JSON file.") from exc
        rows = data.get("questions", []) if isinstance(data, dict) else data
    elif name.endswith(".csv"):
        rows = [unescape_row(r) for r in csv.DictReader(io.StringIO(text))]
    else:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Upload a .json or .csv file.")
    if not isinstance(rows, list) or not rows:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "No questions found in the file.")
    if len(rows) > 1000:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Import at most 1,000 questions at a time.")
    lookups = {
        "subject": {s.code.lower(): s.id for s in db.scalars(select(Subject))},
        "grade": {g.code.lower(): g.id for g in db.scalars(select(GradeLevel))},
        "competency": {(c.code or "").lower(): c.id for c in db.scalars(select(LearningCompetency).where(
            LearningCompetency.code.is_not(None), or_(LearningCompetency.school_id.is_(None),
                                                      LearningCompetency.school_id == user.school_id)))},
    }
    valid, errors = [], []
    for n, row in enumerate(rows, start=1):
        try:
            payload = _row_to_payload(row, lookups)
            problems = validate_question(_payload_dict(payload))
        except (ValueError, TypeError) as exc:
            problems, payload = [str(exc)[:200]], None
        if problems:
            errors.append({"row": n, "errors": problems})
        else:
            valid.append(payload)
    if dry_run or errors:
        return {"dry_run": True, "valid": len(valid), "errors": errors[:200], "saved": False}
    for payload in valid:
        create_question(db, user, payload)
    audit(db, user, "question.imported", "question", None, {"count": len(valid)}, request)
    db.commit()
    return {"dry_run": False, "valid": len(valid), "errors": [], "saved": True, "created": len(valid)}


@router.get("/questions/{question_id}", response_model=QuestionOut)
def get_one(question_id: int, db: DB, user: Manage):
    return question_out(db, get_question(db, user, question_id), user)


@router.put("/questions/{question_id}", response_model=QuestionOut)
def update(question_id: int, payload: QuestionIn, request: Request, db: DB, user: Manage):
    q = get_question(db, user, question_id, write=True)
    _check_refs(db, user, payload)
    errors = validate_question(_payload_dict(payload))
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(errors))
    answered = db.scalar(select(func.count(StudentAnswer.id)).where(StudentAnswer.question_id == q.id)) or 0
    new_options = payload.options if payload.question_type in OPTION_TYPES else []
    if answered:
        if payload.question_type != q.question_type or len(new_options) != len(q.options):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "Learners have already answered this question, so its format and number of options "
                                "cannot change. Duplicate the question to create a new version.")
        for opt, new in zip(q.options, new_options):
            opt.text, opt.is_correct = new.text, new.is_correct
    else:
        q.options = [QuestionOption(label=chr(65 + i), text=o.text, is_correct=o.is_correct, sort_order=i)
                     for i, o in enumerate(new_options)]
    key_changed = (q.answer_key or {}) != _normalize_key(payload)
    for k, v in payload.model_dump(exclude={"options", "tags", "answer_key", "source", "ai_provider"}).items():
        setattr(q, k, v)
    q.answer_key = _normalize_key(payload)
    q.tags = [QuestionTag(tag=t.lower()) for t in dict.fromkeys(t.lower() for t in payload.tags)]
    db.flush()
    regraded = 0
    if answered:
        attempts = db.scalars(select(ExaminationAttempt).join(StudentAnswer).where(
            StudentAnswer.question_id == q.id, ExaminationAttempt.status != "in_progress").distinct())
        for attempt in attempts:
            db.refresh(attempt)
            grade_attempt(db, attempt)
            regraded += 1
    audit(db, user, "question.updated", "question", q.id,
          {"key_changed": key_changed, "regraded_attempts": regraded}, request)
    db.commit()
    db.refresh(q)
    return question_out(db, q, user)


@router.post("/questions/{question_id}/archive", response_model=QuestionOut)
def archive(question_id: int, request: Request, db: DB, user: Manage, archived: bool = True):
    q = get_question(db, user, question_id, write=True)
    q.is_archived = archived
    audit(db, user, "question.archived" if archived else "question.restored", "question", q.id, None, request)
    db.commit()
    return question_out(db, q, user)


@router.post("/questions/{question_id}/duplicate", response_model=QuestionOut, status_code=201)
def duplicate(question_id: int, request: Request, db: DB, user: Manage):
    src = get_question(db, user, question_id)
    payload = QuestionIn(
        question_type=src.question_type, stem=src.stem,
        options=[OptionIn(text=o.text, is_correct=o.is_correct) for o in src.options],
        answer_key=src.answer_key or {}, explanation=src.explanation, learning_objective=src.learning_objective,
        difficulty=src.difficulty, cognitive_level=src.cognitive_level, points=src.points, language=src.language,
        subject_id=src.subject_id, grade_level_id=src.grade_level_id, quarter=src.quarter,
        competency_id=src.competency_id, image_attachment_id=src.image_attachment_id,
        rubric_id=src.rubric_id if src.owner_id == user.id else None, tags=[t.tag for t in src.tags],
    )
    q = create_question(db, user, payload)
    audit(db, user, "question.duplicated", "question", q.id, {"source_id": src.id}, request)
    db.commit()
    return question_out(db, q, user)


@router.get("/questions/{question_id}/usage")
def usage(question_id: int, db: DB, user: Manage) -> dict[str, Any]:
    q = get_question(db, user, question_id)
    rows = db.execute(select(Assessment, AssessmentQuestion).join(
        AssessmentQuestion, AssessmentQuestion.assessment_id == Assessment.id
    ).where(AssessmentQuestion.question_id == q.id).order_by(Assessment.created_at.desc())).all()
    analyses = {r.assessment_id: r for r in db.scalars(select(ItemAnalysisResult).where(
        ItemAnalysisResult.question_id == q.id))}
    responses = db.scalar(select(func.count(StudentAnswer.id)).where(StudentAnswer.question_id == q.id)) or 0
    return {
        "question_id": q.id, "times_used": len(rows), "total_responses": responses,
        "assessments": [{
            "assessment_id": a.id, "title": a.title, "status": a.status, "owner": a.owner.full_name,
            "created_at": a.created_at.isoformat(),
            "difficulty_index": analyses[a.id].difficulty_index if a.id in analyses else None,
            "discrimination_index": analyses[a.id].discrimination_index if a.id in analyses else None,
            "recommendation": analyses[a.id].recommendation if a.id in analyses else None,
        } for a, _ in rows],
    }


# ---------------------------------------------------------------- rubrics
class RubricIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    description: str = Field(default="", max_length=4000)
    criteria: list[dict[str, Any]] = Field(min_length=1, max_length=12)


class RubricOut(ORM):
    id: int
    title: str
    description: str
    criteria: list[dict[str, Any]]
    total_points: float
    owner_id: int
    created_at: datetime


@router.get("/rubrics", response_model=list[RubricOut])
def list_rubrics(db: DB, user: Manage):
    rows = db.scalars(select(GradingRubric).where(
        or_(GradingRubric.owner_id == user.id, GradingRubric.school_id == user.school_id)).order_by(GradingRubric.title))
    return [RubricOut(id=r.id, title=r.title, description=r.description, criteria=r.criteria,
                      total_points=r.total_points, owner_id=r.owner_id, created_at=r.created_at) for r in rows]


@router.post("/rubrics", response_model=RubricOut, status_code=201)
def create_rubric(payload: RubricIn, request: Request, db: DB, user: Manage):
    errors = validate_rubric(payload.criteria)
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(errors))
    r = GradingRubric(owner_id=user.id, school_id=user.school_id, **payload.model_dump())
    db.add(r)
    db.flush()
    audit(db, user, "rubric.created", "rubric", r.id, None, request)
    db.commit()
    return RubricOut(id=r.id, title=r.title, description=r.description, criteria=r.criteria,
                     total_points=r.total_points, owner_id=r.owner_id, created_at=r.created_at)


@router.put("/rubrics/{rubric_id}", response_model=RubricOut)
def update_rubric(rubric_id: int, payload: RubricIn, request: Request, db: DB, user: Manage):
    r = get_rubric(db, user, rubric_id, write=True)
    errors = validate_rubric(payload.criteria)
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(errors))
    for k, v in payload.model_dump().items():
        setattr(r, k, v)
    audit(db, user, "rubric.updated", "rubric", r.id, None, request)
    db.commit()
    return RubricOut(id=r.id, title=r.title, description=r.description, criteria=r.criteria,
                     total_points=r.total_points, owner_id=r.owner_id, created_at=r.created_at)


@router.delete("/rubrics/{rubric_id}", response_model=Message)
def delete_rubric(rubric_id: int, request: Request, db: DB, user: Manage):
    r = get_rubric(db, user, rubric_id, write=True)
    in_use = db.scalar(select(func.count(Question.id)).where(Question.rubric_id == r.id)) or 0
    if in_use:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This rubric is used by {in_use} question(s).")
    db.delete(r)
    audit(db, user, "rubric.deleted", "rubric", rubric_id, None, request)
    db.commit()
    return Message(message="Rubric deleted.")
