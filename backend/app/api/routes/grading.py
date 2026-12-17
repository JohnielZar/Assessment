"""Teacher grading: review queue, rubric scoring, AI/heuristic suggestions, overrides and finalization."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import DB, not_found, require_permission
from app.models import Assessment, ExaminationAttempt, Question, StudentAnswer, User
from app.services.access import assessments_query, get_assessment, get_attempt_for_staff
from app.services.ai.providers import AIProviderError, get_provider, log_request, parse_json
from app.services.audit import audit, notify
from app.services.exams import attempt_review
from app.services.grading import PENDING_STATUSES, grade_attempt, keyword_suggestion, recompute_result
from app.services.settings_service import get_setting

router = APIRouter(prefix="/grading", tags=["Grading"])
Grader = Annotated[User, Depends(require_permission("grading.manage"))]


@router.get("/queue")
def queue(db: DB, user: Grader, assessment_id: int | None = None, status_filter: str = "needs_review") -> dict[str, Any]:
    owned = assessments_query(user).with_only_columns(Assessment.id)
    q = select(ExaminationAttempt).where(ExaminationAttempt.assessment_id.in_(owned))
    if assessment_id:
        q = q.where(ExaminationAttempt.assessment_id == assessment_id)
    if status_filter != "all":
        q = q.where(ExaminationAttempt.status == status_filter)
    else:
        q = q.where(ExaminationAttempt.status != "in_progress")
    rows = list(db.scalars(q.order_by(ExaminationAttempt.submitted_at.desc()).limit(500)))
    counts = dict(db.execute(select(ExaminationAttempt.status, func.count(ExaminationAttempt.id))
                             .where(ExaminationAttempt.assessment_id.in_(owned))
                             .group_by(ExaminationAttempt.status)).all())
    return {
        "counts": {"needs_review": counts.get("needs_review", 0), "graded": counts.get("graded", 0),
                   "in_progress": counts.get("in_progress", 0), "submitted": counts.get("submitted", 0)},
        "items": [{
            "attempt_id": a.id, "assessment_id": a.assessment_id, "assessment": a.assessment.title,
            "student_id": a.student_id, "student": a.student.full_name, "lrn": a.student.lrn, "status": a.status,
            "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None, "auto_submitted": a.auto_submitted,
            "score": a.result.total_score if a.result else None, "max_score": a.result.max_score if a.result else None,
            "percentage": a.result.percentage if a.result else None,
            "pending_items": a.result.pending_items if a.result else 0,
        } for a in rows],
    }


@router.get("/attempts/{attempt_id}")
def attempt_detail(attempt_id: int, db: DB, user: Grader) -> dict[str, Any]:
    attempt = get_attempt_for_staff(db, user, attempt_id)
    review = attempt_review(db, attempt, include_keys=True)
    answers = {a.question_id: a for a in attempt.answers}
    for row in review["questions"]:
        ans = answers.get(row["question_id"])
        q = db.get(Question, row["question_id"])
        rubric = (q.rubric.criteria if q.rubric else None) or (q.answer_key or {}).get("rubric")
        row.update({
            "answer_id": ans.id if ans else None,
            "auto_score": ans.auto_score if ans else None,
            "ai_suggested_score": ans.ai_suggested_score if ans else None,
            "ai_feedback": ans.ai_feedback if ans else None,
            "manual_score": ans.manual_score if ans else None,
            "grading_note": ans.grading_note if ans else None,
            "rubric_scores": ans.rubric_scores if ans else None,
            "override_reason": ans.override_reason if ans else None,
            "graded_by": ans.graded_by_id if ans else None,
            "graded_at": ans.graded_at.isoformat() if ans and ans.graded_at else None,
            "rubric": rubric, "needs_review": bool(ans and ans.grading_status in PENDING_STATUSES),
        })
    review["ai_essay_assist_enabled"] = bool(get_setting(db, "ai").get("allow_ai_essay_assist"))
    return review


class GradeIn(BaseModel):
    score: float = Field(ge=0)
    rubric_scores: dict[str, float] | None = None
    feedback: str | None = Field(default=None, max_length=5000)
    override_reason: str | None = Field(default=None, max_length=1000)


def _answer_for_staff(db, user: User, answer_id: int, write: bool = True) -> StudentAnswer:
    ans = db.get(StudentAnswer, answer_id)
    if ans is None:
        raise not_found("Answer")
    get_attempt_for_staff(db, user, ans.attempt_id, write=write)
    return ans


@router.put("/answers/{answer_id}")
def grade_answer(answer_id: int, payload: GradeIn, request: Request, db: DB, user: Grader) -> dict[str, Any]:
    ans = _answer_for_staff(db, user, answer_id)
    attempt = ans.attempt
    if attempt.status == "in_progress":
        raise HTTPException(status.HTTP_409_CONFLICT, "The learner has not submitted this attempt yet.")
    if payload.score > ans.max_points + 1e-9:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Score cannot exceed {ans.max_points} points.")
    if payload.rubric_scores:
        total = sum(payload.rubric_scores.values())
        if abs(total - payload.score) > 0.01:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Rubric scores must add up to the item score.")
    overriding = ans.grading_status == "auto" and ans.auto_score is not None and abs(ans.auto_score - payload.score) > 1e-9
    if overriding and not (payload.override_reason or "").strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Give a reason when overriding an automatically computed score.")
    before = {"final_score": ans.final_score, "status": ans.grading_status}
    ans.manual_score = payload.score
    ans.final_score = payload.score
    ans.rubric_scores = payload.rubric_scores
    ans.feedback = payload.feedback
    ans.override_reason = payload.override_reason if overriding or payload.override_reason else None
    ans.is_correct = payload.score >= ans.max_points - 1e-9
    ans.grading_status = "teacher_graded"
    ans.graded_by_id = user.id
    ans.graded_at = datetime.now(timezone.utc)
    db.flush()
    result = recompute_result(db, attempt, finalized_by=user.id)
    audit(db, user, "grading.answer_graded", "answer", ans.id,
          {"attempt_id": attempt.id, "before": before, "after": payload.score, "override": overriding}, request)
    if result.is_final:
        notify(db, attempt.student.user_id, "Examination graded",
               f"Your answers for '{attempt.assessment.title}' have been graded.", f"/student/results/{attempt.id}")
    db.commit()
    return {"answer_id": ans.id, "final_score": ans.final_score, "attempt_status": attempt.status,
            "result": {"total_score": result.total_score, "max_score": result.max_score,
                       "percentage": result.percentage, "passed": result.passed, "pending_items": result.pending_items}}


@router.post("/answers/{answer_id}/suggest")
def suggest(answer_id: int, request: Request, db: DB, user: Grader) -> dict[str, Any]:
    """Store a scoring suggestion. It never becomes the final grade without the teacher's confirmation."""
    ans = _answer_for_staff(db, user, answer_id)
    q = ans.question
    text = ans.response.get("text") if isinstance(ans.response, dict) else ans.response
    text = str(text or "")
    rubric = (q.rubric.criteria if q.rubric else None) or (q.answer_key or {}).get("rubric") or []
    cfg = get_setting(db, "ai")
    provider = get_provider(db) if cfg.get("allow_ai_essay_assist") else None
    source = "heuristic"
    if provider is not None and text.strip():
        started = time.perf_counter()
        prompt = (
            "Score the learner response using the rubric. The response is anonymous. Return JSON "
            '{"criteria": [{"name": str, "points": number}], "total": number, "feedback": str}. '
            f"Maximum points: {ans.max_points}.\n\nQuestion: {q.stem}\n\nRubric: {json.dumps(rubric)}\n\n"
            f"Model answer (may be empty): {(q.answer_key or {}).get('model_answer', '')}\n\nResponse:\n{text[:6000]}"
        )
        try:
            data = parse_json(provider.complete("You are a fair, consistent grader assisting a teacher.", prompt,
                                                json_mode=True, max_tokens=800))
            score = max(0.0, min(float(data.get("total", 0)), ans.max_points))
            feedback = str(data.get("feedback", ""))[:2000]
            log_request(db, user.id, provider.name, "grading_suggestion", "success", started)
            source = provider.name
        except (AIProviderError, ValueError, TypeError, AttributeError) as exc:
            log_request(db, user.id, provider.name, "grading_suggestion", "error", started, str(exc))
            score, feedback = keyword_suggestion(q, text, ans.max_points)
    else:
        score, feedback = keyword_suggestion(q, text, ans.max_points)
    ans.ai_suggested_score = round(score, 2)
    ans.ai_feedback = feedback
    if ans.grading_status in ("pending", "needs_review"):
        ans.grading_status = "ai_suggested"
    audit(db, user, "grading.suggestion", "answer", ans.id, {"source": source, "score": ans.ai_suggested_score}, request)
    db.commit()
    return {"answer_id": ans.id, "suggested_score": ans.ai_suggested_score, "feedback": feedback, "source": source,
            "note": "Suggestion only. Confirm or adjust the score to finalize."}


class FinalizeIn(BaseModel):
    teacher_feedback: str | None = Field(default=None, max_length=5000)


@router.post("/attempts/{attempt_id}/finalize")
def finalize(attempt_id: int, payload: FinalizeIn, request: Request, db: DB, user: Grader) -> dict[str, Any]:
    attempt = get_attempt_for_staff(db, user, attempt_id, write=True)
    result = recompute_result(db, attempt, finalized_by=user.id)
    if result.pending_items:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{result.pending_items} item(s) still need grading.")
    result.teacher_feedback = payload.teacher_feedback
    result.finalized_by_id = user.id
    result.finalized_at = datetime.now(timezone.utc)
    audit(db, user, "grading.finalized", "attempt", attempt.id, None, request)
    db.commit()
    return {"attempt_id": attempt.id, "status": attempt.status, "percentage": result.percentage,
            "passed": result.passed}


@router.post("/assessments/{assessment_id}/regrade")
def regrade(assessment_id: int, request: Request, db: DB, user: Grader) -> dict[str, Any]:
    """Re-run automatic grading (e.g. after correcting an answer key). Teacher-graded answers are kept."""
    a = get_assessment(db, user, assessment_id, write=True)
    attempts = list(db.scalars(select(ExaminationAttempt).where(ExaminationAttempt.assessment_id == a.id,
                                                                ExaminationAttempt.status != "in_progress")))
    for att in attempts:
        grade_attempt(db, att)
    audit(db, user, "grading.regraded", "assessment", a.id, {"attempts": len(attempts)}, request)
    db.commit()
    return {"assessment_id": a.id, "regraded_attempts": len(attempts)}
