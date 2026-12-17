"""Examination administration for learners.

Server-side guarantees
----------------------
* Availability windows, attempt limits and deadlines are enforced on the server.
* The deadline is fixed when the attempt starts: min(start + time limit, window end).
* Autosaves after the deadline (plus a short grace period for network latency) are rejected and
  the attempt is submitted automatically.
* Submission is idempotent and protected by a row lock, so double clicks, retries after a
  dropped connection, or concurrent tabs cannot create duplicate submissions.
* Answer keys are never included in learner-facing payloads.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.logging import logger
from app.models import (
    Assessment,
    Enrollment,
    ExaminationAssignment,
    ExaminationAttempt,
    Question,
    Student,
    StudentAnswer,
)
from app.services.audit import notify
from app.services.grading import grade_attempt
from app.services.questions import blank_count, is_option_based

GRACE_SECONDS = 30


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def student_assignments(db: Session, student: Student) -> list[ExaminationAssignment]:
    class_ids = select(Enrollment.class_id).where(Enrollment.student_id == student.id, Enrollment.status == "active")
    return list(db.scalars(
        select(ExaminationAssignment)
        .join(Assessment, Assessment.id == ExaminationAssignment.assessment_id)
        .where(Assessment.status == "published",
               or_(ExaminationAssignment.class_id.in_(class_ids), ExaminationAssignment.student_id == student.id))
    ))


def best_assignment(assignments: list[ExaminationAssignment], now: datetime) -> ExaminationAssignment | None:
    """Prefer an open window, then the next upcoming one, then the most recent closed one."""
    if not assignments:
        return None

    def window_state(a: ExaminationAssignment) -> int:
        start, end = _aware(a.available_from), _aware(a.available_until)
        if (start is None or start <= now) and (end is None or end > now):
            return 0
        if start is not None and start > now:
            return 1
        return 2

    return sorted(assignments, key=lambda a: (window_state(a), _aware(a.available_from) or now))[0]


def results_visible(attempt: ExaminationAttempt) -> bool:
    if attempt.result is None or not attempt.result.is_final:
        return False
    a = attempt.assessment
    return a.results_release == "immediate" or a.results_released_at is not None


def exam_card(db: Session, student: Student, assessment: Assessment, assignment: ExaminationAssignment,
              now: datetime) -> dict[str, Any]:
    attempts = list(db.scalars(select(ExaminationAttempt).where(
        ExaminationAttempt.assessment_id == assessment.id, ExaminationAttempt.student_id == student.id
    ).order_by(ExaminationAttempt.attempt_number)))
    in_progress = next((a for a in attempts if a.status == "in_progress"), None)
    submitted = [a for a in attempts if a.status != "in_progress"]
    start, end = _aware(assignment.available_from), _aware(assignment.available_until)
    if in_progress:
        state = "in_progress"
    elif start and start > now:
        state = "upcoming"
    elif end and end <= now:
        state = "completed" if submitted else "missed"
    elif len(submitted) >= assessment.max_attempts:
        state = "completed"
    else:
        state = "available"
    latest = submitted[-1] if submitted else None
    result = None
    if latest is not None and results_visible(latest):
        result = {"attempt_id": latest.id, "score": latest.result.total_score, "max_score": latest.result.max_score,
                  "percentage": latest.result.percentage, "passed": latest.result.passed}
    return {
        "assessment_id": assessment.id, "title": assessment.title, "assessment_type": assessment.assessment_type,
        "subject": assessment.subject.name if assessment.subject else None,
        "teacher": assessment.owner.full_name, "duration_minutes": assessment.duration_minutes,
        "item_count": len(assessment.items), "total_points": assessment.total_points,
        "available_from": start.isoformat() if start else None, "available_until": end.isoformat() if end else None,
        "max_attempts": assessment.max_attempts, "attempts_used": len(submitted), "state": state,
        "in_progress_attempt_id": in_progress.id if in_progress else None,
        "latest_attempt_id": latest.id if latest else None,
        "latest_status": latest.status if latest else None,
        "result": result,
        "results_pending": latest is not None and result is None,
    }


def list_student_exams(db: Session, student: Student) -> list[dict[str, Any]]:
    now = now_utc()
    expire_overdue(db, student_id=student.id)
    by_assessment: dict[int, list[ExaminationAssignment]] = {}
    for a in student_assignments(db, student):
        by_assessment.setdefault(a.assessment_id, []).append(a)
    cards = []
    for aid, assignments in by_assessment.items():
        assessment = db.get(Assessment, aid)
        chosen = best_assignment(assignments, now)
        if assessment and chosen:
            cards.append(exam_card(db, student, assessment, chosen, now))
    return sorted(cards, key=lambda c: (c["available_from"] or "", c["title"]))


def start_attempt(db: Session, student: Student, assessment_id: int, ip: str | None) -> ExaminationAttempt:
    now = now_utc()
    assessment = db.get(Assessment, assessment_id)
    if assessment is None or assessment.status != "published":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Examination not found.")
    assignments = [a for a in student_assignments(db, student) if a.assessment_id == assessment_id]
    if not assignments:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This examination is not assigned to you.")
    # Lock the learner's attempts for this assessment to serialise concurrent starts.
    existing = list(db.scalars(select(ExaminationAttempt).where(
        ExaminationAttempt.assessment_id == assessment_id, ExaminationAttempt.student_id == student.id
    ).with_for_update(of=ExaminationAttempt)))
    current = next((a for a in existing if a.status == "in_progress"), None)
    if current is not None:
        if _deadline_passed(current, now):
            submit_attempt(db, current, auto=True)
            db.commit()
            raise HTTPException(status.HTTP_409_CONFLICT, "Time is up. Your answers were submitted automatically.")
        return current
    assignment = best_assignment(assignments, now)
    start, end = _aware(assignment.available_from), _aware(assignment.available_until)
    if start and start > now:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This examination is not open yet.")
    if end and end <= now:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This examination is already closed.")
    used = len(existing)
    if used >= assessment.max_attempts:
        raise HTTPException(status.HTTP_409_CONFLICT, "You have used all allowed attempts for this examination.")
    if not assessment.items:
        raise HTTPException(status.HTTP_409_CONFLICT, "This examination has no questions yet.")

    rng = random.Random()
    order = [i.question_id for i in assessment.items]
    if assessment.randomize_questions:
        rng.shuffle(order)
    option_orders: dict[str, list[int]] = {}
    for item in assessment.items:
        q = item.question
        if q.options:
            ids = [o.id for o in q.options]
            if assessment.randomize_options:
                rng.shuffle(ids)
            option_orders[str(q.id)] = ids
        if q.question_type == "matching":
            n = len((q.answer_key or {}).get("pairs", [])) + len((q.answer_key or {}).get("extra_choices", []))
            idx = list(range(n))
            rng.shuffle(idx)
            option_orders[f"m{q.id}"] = idx
    deadline = None
    if assessment.duration_minutes:
        deadline = now + timedelta(minutes=assessment.duration_minutes)
    if end and (deadline is None or end < deadline):
        deadline = end
    attempt = ExaminationAttempt(
        assessment_id=assessment.id, assignment_id=assignment.id, student_id=student.id, attempt_number=used + 1,
        status="in_progress", started_at=now, deadline_at=deadline, question_order=order,
        option_orders=option_orders, ip_address=ip,
    )
    db.add(attempt)
    db.flush()
    return attempt


def _deadline_passed(attempt: ExaminationAttempt, now: datetime, grace: int = GRACE_SECONDS) -> bool:
    deadline = _aware(attempt.deadline_at)
    return deadline is not None and now > deadline + timedelta(seconds=grace)


def remaining_seconds(attempt: ExaminationAttempt, now: datetime | None = None) -> int | None:
    deadline = _aware(attempt.deadline_at)
    if deadline is None:
        return None
    return max(0, int((deadline - (now or now_utc())).total_seconds()))


def question_payload(q: Question, attempt: ExaminationAttempt, points: float) -> dict[str, Any]:
    key = q.answer_key or {}
    data: dict[str, Any] = {
        "id": q.id, "question_type": q.question_type, "stem": q.stem, "points": points,
        "image_url": f"/api/files/{q.image_attachment_id}" if q.image_attachment_id else None,
    }
    if is_option_based(q.question_type, q.options):
        by_id = {o.id: o for o in q.options}
        order = attempt.option_orders.get(str(q.id)) or [o.id for o in q.options]
        data["options"] = [{"id": oid, "text": by_id[oid].text} for oid in order if oid in by_id]
        data["response_kind"] = "option"
    elif q.question_type == "true_false":
        data["response_kind"] = "true_false"
    elif q.question_type == "fill_blank":
        data["response_kind"] = "blanks"
        data["blank_count"] = blank_count(q.stem)
    elif q.question_type == "matching":
        pairs = key.get("pairs", [])
        rights = [p["right"] for p in pairs] + list(key.get("extra_choices", []))
        order = attempt.option_orders.get(f"m{q.id}") or list(range(len(rights)))
        data["response_kind"] = "matching"
        data["left_items"] = [p["left"] for p in pairs]
        data["right_choices"] = [rights[i] for i in order if i < len(rights)]
    elif q.question_type == "enumeration":
        data["response_kind"] = "list"
        data["expected_count"] = len(key.get("items", []))
    elif q.question_type == "identification":
        data["response_kind"] = "short_text"
    else:
        data["response_kind"] = "long_text"
    return data


def attempt_payload(db: Session, attempt: ExaminationAttempt) -> dict[str, Any]:
    a = attempt.assessment
    points = {i.question_id: i.effective_points for i in a.items}
    questions = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(attempt.question_order)))}
    answers = {ans.question_id: ans for ans in attempt.answers}
    return {
        "attempt_id": attempt.id, "assessment_id": a.id, "title": a.title, "instructions": a.instructions,
        "status": attempt.status, "attempt_number": attempt.attempt_number, "max_attempts": a.max_attempts,
        "started_at": attempt.started_at.isoformat(),
        "deadline_at": _aware(attempt.deadline_at).isoformat() if attempt.deadline_at else None,
        "remaining_seconds": remaining_seconds(attempt), "server_time": now_utc().isoformat(),
        "total_points": a.total_points,
        "questions": [question_payload(questions[qid], attempt, points.get(qid, 1.0))
                      for qid in attempt.question_order if qid in questions],
        "answers": {str(qid): {"response": ans.response, "flagged": ans.is_flagged,
                               "saved_at": ans.saved_at.isoformat() if ans.saved_at else None}
                    for qid, ans in answers.items()},
    }


def save_answers(db: Session, attempt: ExaminationAttempt, items: list[dict[str, Any]]) -> dict[str, Any]:
    now = now_utc()
    if attempt.status != "in_progress":
        raise HTTPException(status.HTTP_409_CONFLICT, "This attempt has already been submitted.")
    if _deadline_passed(attempt, now):
        submit_attempt(db, attempt, auto=True)
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, "Time is up. Your answers were submitted automatically.")
    valid_ids = set(attempt.question_order)
    existing = {a.question_id: a for a in attempt.answers}
    saved = 0
    for item in items:
        qid = int(item.get("question_id", 0))
        if qid not in valid_ids:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Question {qid} is not part of this examination.")
        response = item.get("response")
        if isinstance(response, str) and len(response) > 20000:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Answer is too long.")
        ans = existing.get(qid)
        if ans is None:
            ans = StudentAnswer(attempt_id=attempt.id, question_id=qid)
            db.add(ans)
            attempt.answers.append(ans)
            existing[qid] = ans
        if "response" in item:
            ans.response = response
        if "flagged" in item:
            ans.is_flagged = bool(item["flagged"])
        ans.saved_at = now
        saved += 1
    attempt.last_saved_at = now
    db.flush()
    return {"saved": saved, "saved_at": now.isoformat(), "remaining_seconds": remaining_seconds(attempt, now)}


def submit_attempt(db: Session, attempt: ExaminationAttempt, auto: bool = False) -> ExaminationAttempt:
    locked = db.scalar(select(ExaminationAttempt).where(ExaminationAttempt.id == attempt.id).with_for_update(of=ExaminationAttempt))
    if locked is None or locked.status != "in_progress":
        return locked or attempt  # idempotent: already submitted
    now = now_utc()
    deadline = _aware(locked.deadline_at)
    locked.submitted_at = min(now, deadline) if (auto and deadline) else now
    locked.auto_submitted = auto
    locked.status = "submitted"
    db.flush()
    result = grade_attempt(db, locked)
    if result.pending_items:
        notify(db, locked.assessment.owner_id, "Answers need grading",
               f"{locked.student.full_name} submitted '{locked.assessment.title}' with {result.pending_items} item(s) "
               "awaiting your review.", f"/grading/{locked.id}")
    logger.info("attempt submitted", extra={"attempt_id": locked.id, "auto": auto})
    return locked


def expire_overdue(db: Session, student_id: int | None = None) -> int:
    """Auto-submit in-progress attempts whose deadline (plus grace) has passed."""
    cutoff = now_utc() - timedelta(seconds=GRACE_SECONDS)
    q = select(ExaminationAttempt).where(ExaminationAttempt.status == "in_progress",
                                         ExaminationAttempt.deadline_at.is_not(None),
                                         ExaminationAttempt.deadline_at < cutoff)
    if student_id is not None:
        q = q.where(ExaminationAttempt.student_id == student_id)
    count = 0
    for attempt in db.scalars(q).all():
        submit_attempt(db, attempt, auto=True)
        count += 1
    if count:
        db.commit()
    return count


def attempt_review(db: Session, attempt: ExaminationAttempt, include_keys: bool) -> dict[str, Any]:
    """Per-question review. Keys and correctness are included only when results are visible (or for staff)."""
    a = attempt.assessment
    questions = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(attempt.question_order)))}
    answers = {ans.question_id: ans for ans in attempt.answers}
    rows = []
    for n, qid in enumerate(attempt.question_order, 1):
        q = questions.get(qid)
        if q is None:
            continue
        ans = answers.get(qid)
        row: dict[str, Any] = {
            "number": n, "question_id": qid, "question_type": q.question_type, "stem": q.stem,
            "response": ans.response if ans else None, "max_points": ans.max_points if ans else None,
            "score": ans.final_score if ans else None, "feedback": ans.feedback if ans else None,
            "grading_status": ans.grading_status if ans else "pending",
            "competency": q.competency.description if q.competency else None,
        }
        if q.options:
            row["options"] = [{"id": o.id, "text": o.text, **({"is_correct": o.is_correct} if include_keys else {})}
                              for o in q.options]
        if q.question_type == "matching":
            row["left_items"] = [p["left"] for p in (q.answer_key or {}).get("pairs", [])]
        if include_keys:
            row.update({"is_correct": ans.is_correct if ans else False, "answer_key": q.answer_key,
                        "explanation": q.explanation})
        rows.append(row)
    result = attempt.result
    return {
        "attempt_id": attempt.id, "assessment_id": a.id, "title": a.title, "status": attempt.status,
        "student": {"id": attempt.student.id, "name": attempt.student.full_name, "lrn": attempt.student.lrn},
        "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        "started_at": attempt.started_at.isoformat(), "auto_submitted": attempt.auto_submitted,
        "result": None if result is None else {
            "total_score": result.total_score, "max_score": result.max_score, "percentage": result.percentage,
            "passed": result.passed, "pending_items": result.pending_items, "is_final": result.is_final,
            "teacher_feedback": result.teacher_feedback},
        "competencies": [
            {"competency_id": cr.competency_id, "description": cr.competency.description, "score": cr.score,
             "max_score": cr.max_score, "percentage": cr.percentage, "items": cr.item_count}
            for cr in _competency_rows(db, attempt.id)
        ],
        "questions": rows,
    }


def _competency_rows(db: Session, attempt_id: int):
    from app.models import CompetencyResult

    return list(db.scalars(select(CompetencyResult).where(CompetencyResult.attempt_id == attempt_id)))


def count_active_exams(db: Session, assessment_ids: list[int]) -> int:
    if not assessment_ids:
        return 0
    return db.scalar(select(func.count(ExaminationAttempt.id)).where(
        ExaminationAttempt.assessment_id.in_(assessment_ids), ExaminationAttempt.status == "in_progress")) or 0
