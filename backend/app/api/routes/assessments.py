from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator
from sqlalchemy import func, select

from app.api.deps import DB, ActiveUser, not_found, require_permission
from app.models import (
    Assessment,
    AssessmentQuestion,
    Enrollment,
    ExaminationAssignment,
    ExaminationAttempt,
    GradeLevel,
    Student,
    Subject,
    User,
)
from app.schemas.common import ORM, Message
from app.services.access import assessments_query, get_assessment, get_blueprint, get_class, get_question, get_student
from app.services.audit import audit, notify
from app.services.exams import question_payload
from app.services.questions import validate_question

router = APIRouter(prefix="/assessments", tags=["Assessment management"])
Manage = Annotated[User, Depends(require_permission("assessments.manage"))]
ASSESSMENT_TYPES = ("quiz", "long_test", "periodical_exam", "summative", "formative", "diagnostic", "performance_task")


class AssessmentIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    description: str = Field(default="", max_length=4000)
    instructions: str = Field(default="", max_length=5000)
    assessment_type: str = "quiz"
    subject_id: int | None = None
    grade_level_id: int | None = None
    quarter: int | None = Field(default=None, ge=1, le=4)
    language: str = Field(default="English", max_length=30)
    duration_minutes: int | None = Field(default=None, ge=1, le=600)
    passing_percentage: float = Field(default=75, ge=0, le=100)
    randomize_questions: bool = False
    randomize_options: bool = False
    max_attempts: int = Field(default=1, ge=1, le=10)
    results_release: str = Field(default="manual", pattern="^(immediate|manual)$")
    blueprint_id: int | None = None

    @field_validator("assessment_type")
    @classmethod
    def _type(cls, v: str) -> str:
        if v not in ASSESSMENT_TYPES:
            raise ValueError(f"must be one of {', '.join(ASSESSMENT_TYPES)}")
        return v


class AssessmentOut(ORM):
    id: int
    title: str
    description: str
    instructions: str
    assessment_type: str
    subject_id: int | None
    subject: str | None
    grade_level_id: int | None
    grade_level: str | None
    quarter: int | None
    language: str
    duration_minutes: int | None
    passing_percentage: float
    randomize_questions: bool
    randomize_options: bool
    max_attempts: int
    results_release: str
    results_released_at: datetime | None
    blueprint_id: int | None
    status: str
    published_at: datetime | None
    owner_id: int
    owner_name: str
    item_count: int
    total_points: float
    assignment_count: int
    attempt_count: int
    pending_review: int
    created_at: datetime
    updated_at: datetime


def assessment_out(db, a: Assessment) -> AssessmentOut:
    attempts = db.scalar(select(func.count(ExaminationAttempt.id)).where(
        ExaminationAttempt.assessment_id == a.id, ExaminationAttempt.status != "in_progress")) or 0
    pending = db.scalar(select(func.count(ExaminationAttempt.id)).where(
        ExaminationAttempt.assessment_id == a.id, ExaminationAttempt.status == "needs_review")) or 0
    return AssessmentOut(
        id=a.id, title=a.title, description=a.description, instructions=a.instructions,
        assessment_type=a.assessment_type, subject_id=a.subject_id, subject=a.subject.name if a.subject else None,
        grade_level_id=a.grade_level_id, grade_level=a.grade_level.name if a.grade_level else None, quarter=a.quarter,
        language=a.language, duration_minutes=a.duration_minutes, passing_percentage=a.passing_percentage,
        randomize_questions=a.randomize_questions, randomize_options=a.randomize_options, max_attempts=a.max_attempts,
        results_release=a.results_release, results_released_at=a.results_released_at, blueprint_id=a.blueprint_id,
        status=a.status, published_at=a.published_at, owner_id=a.owner_id, owner_name=a.owner.full_name,
        item_count=len(a.items), total_points=a.total_points, assignment_count=len(a.assignments),
        attempt_count=attempts, pending_review=pending, created_at=a.created_at, updated_at=a.updated_at,
    )


def _has_attempts(db, a: Assessment) -> bool:
    return (db.scalar(select(func.count(ExaminationAttempt.id)).where(ExaminationAttempt.assessment_id == a.id)) or 0) > 0


def _check_refs(db, user: User, payload: AssessmentIn) -> None:
    if payload.subject_id and db.get(Subject, payload.subject_id) is None:
        raise not_found("Subject")
    if payload.grade_level_id and db.get(GradeLevel, payload.grade_level_id) is None:
        raise not_found("Grade level")
    if payload.blueprint_id:
        get_blueprint(db, user, payload.blueprint_id)


@router.get("", response_model=list[AssessmentOut])
def list_assessments(db: DB, user: ActiveUser, status_filter: str | None = Query(None, alias="status"),
                     subject_id: int | None = None, q: str | None = None):
    if not (user.has_permission("assessments.manage") or user.has_permission("analytics.school")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to view assessments.")
    query = assessments_query(user)
    if status_filter:
        query = query.where(Assessment.status == status_filter)
    else:
        query = query.where(Assessment.status != "archived")
    if subject_id:
        query = query.where(Assessment.subject_id == subject_id)
    if q:
        query = query.where(func.lower(Assessment.title).like(f"%{q.lower()}%"))
    return [assessment_out(db, a) for a in db.scalars(query.order_by(Assessment.updated_at.desc()))]


@router.post("", response_model=AssessmentOut, status_code=201)
def create_assessment(payload: AssessmentIn, request: Request, db: DB, user: Manage):
    _check_refs(db, user, payload)
    a = Assessment(owner_id=user.id, school_id=user.school_id, **payload.model_dump())
    db.add(a)
    db.flush()
    audit(db, user, "assessment.created", "assessment", a.id, {"title": a.title}, request)
    db.commit()
    return assessment_out(db, a)


@router.get("/{assessment_id}")
def get_detail(assessment_id: int, db: DB, user: ActiveUser) -> dict[str, Any]:
    a = get_assessment(db, user, assessment_id)
    return {
        **assessment_out(db, a).model_dump(mode="json"),
        "items": [{
            "question_id": i.question_id, "sort_order": i.sort_order, "points": i.effective_points,
            "points_override": i.points, "question_type": i.question.question_type, "stem": i.question.stem,
            "difficulty": i.question.difficulty, "cognitive_level": i.question.cognitive_level,
            "competency": i.question.competency.description if i.question.competency else None,
            "competency_id": i.question.competency_id,
            "needs_completion": i.question.needs_completion, "review_status": i.question.review_status,
        } for i in a.items],
        "assignments": [assignment_out(x) for x in a.assignments],
        "locked": _has_attempts(db, a),
    }


@router.put("/{assessment_id}", response_model=AssessmentOut)
def update_assessment(assessment_id: int, payload: AssessmentIn, request: Request, db: DB, user: Manage):
    a = get_assessment(db, user, assessment_id, write=True)
    _check_refs(db, user, payload)
    if _has_attempts(db, a):
        # Once learners have started, settings that would make attempts inconsistent are frozen.
        if (payload.randomize_questions != a.randomize_questions or payload.randomize_options != a.randomize_options
                or payload.max_attempts < a.max_attempts):
            raise HTTPException(status.HTTP_409_CONFLICT, "Learners have started this assessment; randomization "
                                "cannot change and the attempt limit can only increase.")
    passing_changed = a.passing_percentage != payload.passing_percentage
    for k, v in payload.model_dump().items():
        setattr(a, k, v)
    if passing_changed:
        for att in db.scalars(select(ExaminationAttempt).where(ExaminationAttempt.assessment_id == a.id)):
            if att.result:
                att.result.passed = att.result.percentage >= a.passing_percentage
    audit(db, user, "assessment.updated", "assessment", a.id, None, request)
    db.commit()
    db.refresh(a)
    return assessment_out(db, a)


class AddItemsIn(BaseModel):
    question_ids: list[int] = Field(min_length=1, max_length=200)


class ItemSpecIn(BaseModel):
    question_id: int
    points: float | None = Field(default=None, gt=0, le=100)


class ReplaceItemsIn(BaseModel):
    items: list[ItemSpecIn] = Field(max_length=300)


def _ensure_editable(db, a: Assessment) -> None:
    if a.status == "archived":
        raise HTTPException(status.HTTP_409_CONFLICT, "Archived assessments cannot be changed.")
    if _has_attempts(db, a):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Learners have already taken this assessment, so its questions cannot change. "
                            "Duplicate it to make a new version.")


@router.post("/{assessment_id}/items", response_model=Message)
def add_items(assessment_id: int, payload: AddItemsIn, request: Request, db: DB, user: Manage):
    a = get_assessment(db, user, assessment_id, write=True)
    _ensure_editable(db, a)
    existing = {i.question_id for i in a.items}
    order = max((i.sort_order for i in a.items), default=-1)
    added = 0
    for qid in payload.question_ids:
        q = get_question(db, user, qid)
        if q.is_archived:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Question {qid} is archived.")
        if qid in existing:
            continue
        order += 1
        a.items.append(AssessmentQuestion(question_id=qid, sort_order=order))
        existing.add(qid)
        added += 1
    audit(db, user, "assessment.items_added", "assessment", a.id, {"question_ids": payload.question_ids}, request)
    db.commit()
    return Message(message=f"{added} question(s) added.")


@router.put("/{assessment_id}/items", response_model=Message)
def replace_items(assessment_id: int, payload: ReplaceItemsIn, request: Request, db: DB, user: Manage):
    a = get_assessment(db, user, assessment_id, write=True)
    _ensure_editable(db, a)
    ids = [i.question_id for i in payload.items]
    if len(set(ids)) != len(ids):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A question can appear only once.")
    for qid in ids:
        get_question(db, user, qid)
    a.items.clear()
    db.flush()
    for n, spec in enumerate(payload.items):
        a.items.append(AssessmentQuestion(question_id=spec.question_id, sort_order=n, points=spec.points))
    audit(db, user, "assessment.items_updated", "assessment", a.id, {"count": len(ids)}, request)
    db.commit()
    return Message(message="Assessment items updated.")


@router.delete("/{assessment_id}/items/{question_id}", response_model=Message)
def remove_item(assessment_id: int, question_id: int, request: Request, db: DB, user: Manage):
    a = get_assessment(db, user, assessment_id, write=True)
    _ensure_editable(db, a)
    item = next((i for i in a.items if i.question_id == question_id), None)
    if item is None:
        raise not_found("Item")
    a.items.remove(item)
    audit(db, user, "assessment.item_removed", "assessment", a.id, {"question_id": question_id}, request)
    db.commit()
    return Message(message="Question removed from the assessment.")


def publish_problems(a: Assessment) -> list[str]:
    problems = []
    if not a.items:
        problems.append("Add at least one question.")
    for n, item in enumerate(a.items, 1):
        q = item.question
        if q.is_archived:
            problems.append(f"Item {n} is archived.")
        if q.needs_completion or q.review_status != "approved":
            problems.append(f"Item {n} still needs teacher review or completion.")
        data = {"question_type": q.question_type, "stem": q.stem, "points": q.points, "difficulty": q.difficulty,
                "cognitive_level": q.cognitive_level, "answer_key": q.answer_key,
                "options": [{"text": o.text, "is_correct": o.is_correct} for o in q.options]}
        errs = validate_question(data)
        if errs:
            problems.append(f"Item {n}: {' '.join(errs)}")
    return problems


@router.post("/{assessment_id}/publish", response_model=AssessmentOut)
def publish(assessment_id: int, request: Request, db: DB, user: Manage):
    a = get_assessment(db, user, assessment_id, write=True)
    if a.status == "archived":
        raise HTTPException(status.HTTP_409_CONFLICT, "Restore the assessment before publishing.")
    problems = publish_problems(a)
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(problems[:10]))
    a.status = "published"
    a.published_at = a.published_at or datetime.now(timezone.utc)
    for asg in a.assignments:
        _notify_assignment(db, a, asg)
    audit(db, user, "assessment.published", "assessment", a.id, None, request)
    db.commit()
    return assessment_out(db, a)


@router.post("/{assessment_id}/unpublish", response_model=AssessmentOut)
def unpublish(assessment_id: int, request: Request, db: DB, user: Manage):
    a = get_assessment(db, user, assessment_id, write=True)
    if db.scalar(select(func.count(ExaminationAttempt.id)).where(ExaminationAttempt.assessment_id == a.id,
                                                                ExaminationAttempt.status == "in_progress")):
        raise HTTPException(status.HTTP_409_CONFLICT, "Learners are taking this assessment right now.")
    a.status = "draft"
    audit(db, user, "assessment.unpublished", "assessment", a.id, None, request)
    db.commit()
    return assessment_out(db, a)


@router.post("/{assessment_id}/archive", response_model=AssessmentOut)
def archive(assessment_id: int, request: Request, db: DB, user: Manage, archived: bool = True):
    a = get_assessment(db, user, assessment_id, write=True)
    a.status = "archived" if archived else "draft"
    audit(db, user, "assessment.archived" if archived else "assessment.restored", "assessment", a.id, None, request)
    db.commit()
    return assessment_out(db, a)


@router.post("/{assessment_id}/duplicate", response_model=AssessmentOut, status_code=201)
def duplicate(assessment_id: int, request: Request, db: DB, user: Manage):
    src = get_assessment(db, user, assessment_id)
    fields = AssessmentIn.model_fields.keys()
    copy = Assessment(owner_id=user.id, school_id=user.school_id,
                      **{f: getattr(src, f) for f in fields}, status="draft")
    copy.title = f"{src.title} (copy)"[:200]
    copy.items = [AssessmentQuestion(question_id=i.question_id, sort_order=i.sort_order, points=i.points)
                  for i in src.items]
    db.add(copy)
    db.flush()
    audit(db, user, "assessment.duplicated", "assessment", copy.id, {"source_id": src.id}, request)
    db.commit()
    return assessment_out(db, copy)


@router.get("/{assessment_id}/preview")
def preview(assessment_id: int, db: DB, user: ActiveUser) -> dict[str, Any]:
    """Teacher preview: the learner view plus answer keys and explanations."""
    a = get_assessment(db, user, assessment_id)

    class _Fake:
        option_orders: dict[str, list[int]] = {}

    questions = []
    for n, item in enumerate(a.items, 1):
        q = item.question
        data = question_payload(q, _Fake(), item.effective_points)  # type: ignore[arg-type]
        data.update({"number": n, "answer_key": q.answer_key, "explanation": q.explanation,
                     "correct_option_ids": [o.id for o in q.options if o.is_correct],
                     "competency": q.competency.description if q.competency else None,
                     "difficulty": q.difficulty, "cognitive_level": q.cognitive_level})
        questions.append(data)
    return {"assessment": assessment_out(db, a).model_dump(mode="json"), "questions": questions,
            "publish_problems": publish_problems(a)}


# ---------------------------------------------------------------- assignments
class AssignmentIn(BaseModel):
    class_id: int | None = None
    student_ids: list[int] = Field(default_factory=list, max_length=500)
    available_from: datetime | None = None
    available_until: datetime | None = None

    @model_validator(mode="after")
    def _check(self) -> AssignmentIn:
        if not self.class_id and not self.student_ids:
            raise ValueError("Choose a class or at least one learner.")
        if self.available_from and self.available_until and self.available_until <= self.available_from:
            raise ValueError("The closing time must be after the opening time.")
        return self


def assignment_out(x: ExaminationAssignment) -> dict[str, Any]:
    return {"id": x.id, "class_id": x.class_id, "class_name": x.school_class.name if x.school_class else None,
            "student_id": x.student_id, "student_name": x.student.full_name if x.student else None,
            "available_from": x.available_from.isoformat() if x.available_from else None,
            "available_until": x.available_until.isoformat() if x.available_until else None}


def _notify_assignment(db, a: Assessment, asg: ExaminationAssignment) -> None:
    if a.status != "published":
        return
    if asg.class_id:
        students = [e.student for e in db.scalars(select(Enrollment).where(Enrollment.class_id == asg.class_id,
                                                                           Enrollment.status == "active"))]
    else:
        students = [asg.student] if asg.student else []
    for s in students:
        notify(db, s.user_id, "New examination assigned", f"'{a.title}' has been assigned to you.", "/student")


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


@router.post("/{assessment_id}/assignments", status_code=201)
def create_assignment(assessment_id: int, payload: AssignmentIn, request: Request, db: DB, user: Manage) -> list[dict]:
    a = get_assessment(db, user, assessment_id, write=True)
    if a.status == "archived":
        raise HTTPException(status.HTTP_409_CONFLICT, "Archived assessments cannot be assigned.")
    created: list[ExaminationAssignment] = []
    common = {"available_from": _aware(payload.available_from), "available_until": _aware(payload.available_until),
              "created_by_id": user.id}
    if payload.class_id:
        cls = get_class(db, user, payload.class_id, write=True)
        created.append(ExaminationAssignment(assessment_id=a.id, class_id=cls.id, **common))
    for sid in set(payload.student_ids):
        student = get_student(db, user, sid)
        if student.school_id != a.school_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Learners must belong to your school.")
        created.append(ExaminationAssignment(assessment_id=a.id, student_id=sid, **common))
    for x in created:
        db.add(x)
        a.assignments.append(x)
    db.flush()
    for x in created:
        _notify_assignment(db, a, x)
    audit(db, user, "assessment.assigned", "assessment", a.id,
          {"class_id": payload.class_id, "students": payload.student_ids}, request)
    db.commit()
    return [assignment_out(x) for x in created]


@router.put("/assignments/{assignment_id}")
def update_assignment(assignment_id: int, payload: AssignmentIn, request: Request, db: DB, user: Manage) -> dict:
    x = db.get(ExaminationAssignment, assignment_id)
    if x is None:
        raise not_found("Assignment")
    get_assessment(db, user, x.assessment_id, write=True)
    x.available_from, x.available_until = _aware(payload.available_from), _aware(payload.available_until)
    audit(db, user, "assessment.assignment_updated", "assignment", x.id, None, request)
    db.commit()
    return assignment_out(x)


@router.delete("/assignments/{assignment_id}", response_model=Message)
def delete_assignment(assignment_id: int, request: Request, db: DB, user: Manage):
    x = db.get(ExaminationAssignment, assignment_id)
    if x is None:
        raise not_found("Assignment")
    get_assessment(db, user, x.assessment_id, write=True)
    used = db.scalar(select(func.count(ExaminationAttempt.id)).where(ExaminationAttempt.assignment_id == x.id)) or 0
    if used:
        raise HTTPException(status.HTTP_409_CONFLICT, "Learners already started this assignment. Change its closing time instead.")
    db.delete(x)
    audit(db, user, "assessment.assignment_deleted", "assignment", assignment_id, None, request)
    db.commit()
    return Message(message="Assignment removed.")


# ---------------------------------------------------------------- results
@router.post("/{assessment_id}/release-results", response_model=AssessmentOut)
def release_results(assessment_id: int, request: Request, db: DB, user: Manage, release: bool = True):
    a = get_assessment(db, user, assessment_id, write=True)
    a.results_released_at = datetime.now(timezone.utc) if release else None
    if release:
        for att in db.scalars(select(ExaminationAttempt).where(ExaminationAttempt.assessment_id == a.id,
                                                               ExaminationAttempt.status == "graded")):
            notify(db, att.student.user_id, "Results released", f"Your results for '{a.title}' are available.",
                   f"/student/results/{att.id}")
    audit(db, user, "assessment.results_released" if release else "assessment.results_withdrawn", "assessment",
          a.id, None, request)
    db.commit()
    return assessment_out(db, a)


@router.get("/{assessment_id}/results")
def results(assessment_id: int, db: DB, user: ActiveUser) -> dict[str, Any]:
    a = get_assessment(db, user, assessment_id)
    student_ids: set[int] = set()
    for x in a.assignments:
        if x.class_id:
            student_ids |= set(db.scalars(select(Enrollment.student_id).where(Enrollment.class_id == x.class_id,
                                                                            Enrollment.status == "active")))
        if x.student_id:
            student_ids.add(x.student_id)
    attempts = list(db.scalars(select(ExaminationAttempt).where(ExaminationAttempt.assessment_id == a.id)
                               .order_by(ExaminationAttempt.attempt_number)))
    student_ids |= {att.student_id for att in attempts}
    students = list(db.scalars(select(Student).where(Student.id.in_(student_ids)).order_by(Student.last_name,
                                                                                         Student.first_name)))
    rows = []
    for s in students:
        mine = [att for att in attempts if att.student_id == s.id]
        latest = mine[-1] if mine else None
        r = latest.result if latest else None
        rows.append({
            "student_id": s.id, "name": s.full_name, "lrn": s.lrn, "attempts": len(mine),
            "attempt_id": latest.id if latest else None, "status": latest.status if latest else "not_started",
            "submitted_at": latest.submitted_at.isoformat() if latest and latest.submitted_at else None,
            "auto_submitted": latest.auto_submitted if latest else False,
            "score": r.total_score if r else None, "max_score": r.max_score if r else a.total_points,
            "percentage": r.percentage if r else None, "passed": r.passed if r else None,
            "pending_items": r.pending_items if r else 0,
        })
    graded = [x for x in rows if x["percentage"] is not None and x["status"] == "graded"]
    return {"assessment": assessment_out(db, a).model_dump(mode="json"), "rows": rows,
            "summary": {"assigned": len(rows), "submitted": sum(1 for x in rows if x["status"] not in ("not_started", "in_progress")),
                        "in_progress": sum(1 for x in rows if x["status"] == "in_progress"),
                        "needs_review": sum(1 for x in rows if x["status"] == "needs_review"),
                        "graded": len(graded),
                        "mean_percentage": round(sum(x["percentage"] for x in graded) / len(graded), 2) if graded else None,
                        "passed": sum(1 for x in graded if x["passed"])}}
