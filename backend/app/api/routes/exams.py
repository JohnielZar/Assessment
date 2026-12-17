"""Learner portal: examinations, results and learning recommendations."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DB, current_student, forbidden, not_found, require_permission
from app.core.rate_limit import client_ip
from app.models import ExaminationAttempt, InterventionRecommendation, User
from app.services.analytics import learner_analytics, learner_recommendation_out
from app.services.audit import audit
from app.services.exams import (
    attempt_payload,
    attempt_review,
    expire_overdue,
    list_student_exams,
    results_visible,
    save_answers,
    start_attempt,
    submit_attempt,
)

router = APIRouter(prefix="/student", tags=["Learner portal"])
Learner = Annotated[User, Depends(require_permission("exams.take"))]


def _own_attempt(db, user: User, attempt_id: int) -> ExaminationAttempt:
    student = current_student(db, user)
    attempt = db.get(ExaminationAttempt, attempt_id)
    if attempt is None:
        raise not_found("Attempt")
    if attempt.student_id != student.id:
        raise forbidden("This is not your attempt.")
    return attempt


@router.get("/dashboard")
def dashboard(db: DB, user: Learner) -> dict[str, Any]:
    student = current_student(db, user)
    cards = list_student_exams(db, student)
    released = [c for c in cards if c["result"]]
    recs = list(db.scalars(select(InterventionRecommendation).where(
        InterventionRecommendation.student_id == student.id, InterventionRecommendation.status == "approved")))
    return {
        "student": {"name": student.full_name, "lrn": student.lrn,
                    "grade_level": student.grade_level.name if student.grade_level else None,
                    "school": student.school.name},
        "counts": {"upcoming": sum(c["state"] == "upcoming" for c in cards),
                   "available": sum(c["state"] in ("available", "in_progress") for c in cards),
                   "completed": sum(c["state"] == "completed" for c in cards),
                   "results_released": len(released)},
        "average": round(sum(c["result"]["percentage"] for c in released) / len(released), 2) if released else None,
        "exams": cards,
        "recommendations": [learner_recommendation_out(r) for r in recs],
    }


@router.get("/exams")
def my_exams(db: DB, user: Learner) -> list[dict[str, Any]]:
    return list_student_exams(db, current_student(db, user))


@router.post("/exams/{assessment_id}/start")
def start(assessment_id: int, request: Request, db: DB, user: Learner) -> dict[str, Any]:
    student = current_student(db, user)
    attempt = start_attempt(db, student, assessment_id, client_ip(request))
    is_new = attempt.last_saved_at is None and not attempt.answers
    if is_new:
        audit(db, user, "exam.started", "attempt", attempt.id, {"assessment_id": assessment_id}, request)
    db.commit()
    db.refresh(attempt)
    return attempt_payload(db, attempt)


@router.get("/attempts/{attempt_id}")
def resume(attempt_id: int, db: DB, user: Learner) -> dict[str, Any]:
    attempt = _own_attempt(db, user, attempt_id)
    if attempt.status == "in_progress":
        expire_overdue(db, student_id=attempt.student_id)
        db.refresh(attempt)
    if attempt.status != "in_progress":
        return {"attempt_id": attempt.id, "status": attempt.status, "assessment_id": attempt.assessment_id,
                "title": attempt.assessment.title, "auto_submitted": attempt.auto_submitted}
    return attempt_payload(db, attempt)


class AnswerItem(BaseModel):
    question_id: int
    response: Any = None
    flagged: bool | None = None


class SaveIn(BaseModel):
    answers: list[AnswerItem] = Field(min_length=1, max_length=300)


@router.put("/attempts/{attempt_id}/answers")
def autosave(attempt_id: int, payload: SaveIn, db: DB, user: Learner) -> dict[str, Any]:
    attempt = _own_attempt(db, user, attempt_id)
    items = [a.model_dump(exclude_unset=True) for a in payload.answers]
    result = save_answers(db, attempt, items)
    db.commit()
    return result


class SubmitIn(BaseModel):
    answers: list[AnswerItem] = Field(default_factory=list, max_length=300)


@router.post("/attempts/{attempt_id}/submit")
def submit(attempt_id: int, payload: SubmitIn, request: Request, db: DB, user: Learner) -> dict[str, Any]:
    attempt = _own_attempt(db, user, attempt_id)
    if attempt.status == "in_progress" and payload.answers:
        try:
            save_answers(db, attempt, [a.model_dump(exclude_unset=True) for a in payload.answers])
        except HTTPException as exc:
            if exc.status_code != status.HTTP_409_CONFLICT:
                raise
            db.refresh(attempt)
    already = attempt.status != "in_progress"
    attempt = submit_attempt(db, attempt, auto=False)
    if not already:
        audit(db, user, "exam.submitted", "attempt", attempt.id, {"assessment_id": attempt.assessment_id}, request)
    db.commit()
    db.refresh(attempt)
    visible = results_visible(attempt)
    return {"attempt_id": attempt.id, "status": attempt.status, "already_submitted": already,
            "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
            "result_visible": visible,
            "result": {"score": attempt.result.total_score, "max_score": attempt.result.max_score,
                       "percentage": attempt.result.percentage, "passed": attempt.result.passed}
            if visible and attempt.result else None,
            "message": "Your examination was submitted." + ("" if visible else
                                                            " Your teacher will release the results.")}


@router.get("/results")
def my_results(db: DB, user: Learner) -> list[dict[str, Any]]:
    student = current_student(db, user)
    rows = db.scalars(select(ExaminationAttempt).where(ExaminationAttempt.student_id == student.id,
                                                       ExaminationAttempt.status != "in_progress")
                      .order_by(ExaminationAttempt.submitted_at.desc()))
    out = []
    for a in rows:
        visible = results_visible(a)
        out.append({"attempt_id": a.id, "assessment_id": a.assessment_id, "title": a.assessment.title,
                    "subject": a.assessment.subject.name if a.assessment.subject else None,
                    "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None,
                    "attempt_number": a.attempt_number, "visible": visible,
                    "score": a.result.total_score if visible and a.result else None,
                    "max_score": a.result.max_score if visible and a.result else None,
                    "percentage": a.result.percentage if visible and a.result else None,
                    "passed": a.result.passed if visible and a.result else None})
    return out


@router.get("/results/{attempt_id}")
def result_detail(attempt_id: int, db: DB, user: Learner) -> dict[str, Any]:
    attempt = _own_attempt(db, user, attempt_id)
    if attempt.status == "in_progress":
        raise HTTPException(status.HTTP_409_CONFLICT, "This attempt has not been submitted yet.")
    visible = results_visible(attempt)
    review = attempt_review(db, attempt, include_keys=visible)
    if not visible:
        review["result"] = None
        review["competencies"] = []
        for q in review["questions"]:
            q["score"] = None
            q["feedback"] = None
    review["visible"] = visible
    return review


@router.get("/performance")
def my_performance(db: DB, user: Learner) -> dict[str, Any]:
    student = current_student(db, user)
    data = learner_analytics(db, student, only_released=True)
    recs = db.scalars(select(InterventionRecommendation).where(
        InterventionRecommendation.student_id == student.id,
        InterventionRecommendation.status.in_(("approved", "completed"))).order_by(InterventionRecommendation.created_at.desc()))
    data["recommendations"] = [learner_recommendation_out(r) for r in recs]
    return data
