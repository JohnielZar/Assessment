"""Automated and teacher-assisted grading.

Rules
-----
* Objective formats are scored automatically and deterministically.
* Near-miss text answers (likely misspellings) are never auto-accepted: they are routed to the
  teacher with a note.
* Short answers without a matching acceptable answer, essays and open situational/HOTS/problem-
  solving responses require teacher review. AI or heuristic suggestions are stored separately
  and never become final until the teacher confirms them.
* Every teacher change is recorded (graded_by, graded_at, override_reason, audit log).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from fractions import Fraction
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    AssessmentQuestion,
    CompetencyResult,
    ExaminationAttempt,
    GradingResult,
    Question,
    StudentAnswer,
)
from app.services.questions import is_option_based

PENDING_STATUSES = {"pending", "needs_review", "ai_suggested"}
NEAR_MATCH_RATIO = 0.85


@dataclass
class Outcome:
    score: float | None
    is_correct: bool | None
    status: str
    note: str | None = None


def normalize(text: Any, case_sensitive: bool = False) -> str:
    s = unicodedata.normalize("NFKC", str(text if text is not None else ""))
    s = re.sub(r"\s+", " ", s).strip().strip(".!?;:,'\"")
    s = s.replace("−", "-").replace("–", "-")
    return s if case_sensitive else s.lower()


_NUM_RE = re.compile(r"-?\d+(?:,\d{3})*(?:\.\d+)?(?:\s*/\s*\d+)?")


def parse_number(text: Any) -> Fraction | None:
    s = normalize(text).replace("₱", "").replace("php", "").strip()
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
    try:
        return Fraction(s.replace(" ", ""))
    except (ValueError, ZeroDivisionError):
        return None


def last_number(text: Any) -> Fraction | None:
    found = _NUM_RE.findall(str(text or ""))
    if not found:
        return None
    try:
        return Fraction(found[-1].replace(",", "").replace(" ", ""))
    except (ValueError, ZeroDivisionError):
        return None


def text_match(response: Any, acceptable: list[Any], case_sensitive: bool = False) -> tuple[bool, str | None]:
    """Return (exact_match, near_match_candidate)."""
    resp = normalize(response, case_sensitive)
    if not resp:
        return False, None
    resp_num = parse_number(resp)
    best: tuple[float, str] | None = None
    for raw in acceptable:
        for alt in str(raw).split("|"):
            target = normalize(alt, case_sensitive)
            if not target:
                continue
            if resp == target:
                return True, None
            t_num = parse_number(target)
            if resp_num is not None and t_num is not None and resp_num == t_num:
                return True, None
            stripped = re.sub(r"^(the|a|an) ", "", resp)
            if stripped == re.sub(r"^(the|a|an) ", "", target):
                return True, None
            ratio = SequenceMatcher(None, resp, target).ratio()
            if t_num is None and ratio >= NEAR_MATCH_RATIO and (best is None or ratio > best[0]):
                best = (ratio, alt.strip())
    return False, best[1] if best else None


def _empty(response: Any) -> bool:
    if response is None:
        return True
    if isinstance(response, str):
        return not response.strip()
    if isinstance(response, (list, tuple)):
        return all(_empty(r) for r in response)
    if isinstance(response, dict):
        return all(_empty(v) for v in response.values())
    return False


def grade_response(question: Question, response: Any, max_points: float) -> Outcome:
    qtype = question.question_type
    key = question.answer_key or {}
    case = bool(key.get("case_sensitive", False))

    if is_option_based(qtype, question.options):
        if _empty(response):
            return Outcome(0.0, False, "auto", "No answer.")
        selected = response.get("option_id") if isinstance(response, dict) else response
        correct = next((o.id for o in question.options if o.is_correct), None)
        try:
            ok = int(selected) == correct
        except (TypeError, ValueError):
            ok = False
        return Outcome(max_points if ok else 0.0, ok, "auto")

    if qtype == "true_false":
        value = response.get("value") if isinstance(response, dict) else response
        if value is None or value == "":
            return Outcome(0.0, False, "auto", "No answer.")
        if isinstance(value, str):
            value = value.strip().lower() in ("true", "t", "tama", "1", "yes")
        ok = bool(value) == bool(key.get("value"))
        return Outcome(max_points if ok else 0.0, ok, "auto")

    if qtype == "identification":
        if _empty(response):
            return Outcome(0.0, False, "auto", "No answer.")
        ok, near = text_match(response, key.get("acceptable", []), case)
        if ok:
            return Outcome(max_points, True, "auto")
        if near:
            return Outcome(0.0, False, "needs_review", f"Possible misspelling of '{near}'. Please review.")
        return Outcome(0.0, False, "auto")

    if qtype == "fill_blank":
        blanks = key.get("blanks") or []
        answers = response if isinstance(response, list) else [response]
        if _empty(answers):
            return Outcome(0.0, False, "auto", "No answer.")
        correct, notes = 0, []
        for i, accepted in enumerate(blanks):
            given = answers[i] if i < len(answers) else ""
            ok, near = text_match(given, accepted, case)
            if ok:
                correct += 1
            elif near:
                notes.append(f"Blank {i + 1}: possible misspelling of '{near}'.")
        score = round(max_points * correct / max(len(blanks), 1), 2)
        status = "needs_review" if notes else "auto"
        return Outcome(score, correct == len(blanks), status, " ".join(notes) or None)

    if qtype == "matching":
        pairs = key.get("pairs") or []
        answers = response if isinstance(response, dict) else {}
        if _empty(answers):
            return Outcome(0.0, False, "auto", "No answer.")
        correct = sum(
            1 for i, p in enumerate(pairs)
            if normalize(answers.get(str(i)), case) == normalize(p.get("right"), case)
        )
        return Outcome(round(max_points * correct / max(len(pairs), 1), 2), correct == len(pairs), "auto")

    if qtype == "enumeration":
        expected = [str(i) for i in key.get("items", []) if str(i).strip()]
        given = [g for g in (response if isinstance(response, list) else [response]) if not _empty(g)]
        if not given:
            return Outcome(0.0, False, "auto", "No answer.")
        matched, used, notes = 0, set(), []
        if key.get("ordered"):
            for i, exp in enumerate(expected):
                if i < len(given):
                    ok, near = text_match(given[i], [exp], case)
                    matched += ok
                    if near and not ok:
                        notes.append(f"Item {i + 1}: possible misspelling of '{near}'.")
        else:
            for g in given:
                hit = False
                for j, exp in enumerate(expected):
                    if j in used:
                        continue
                    ok, near = text_match(g, [exp], case)
                    if ok:
                        used.add(j)
                        matched += 1
                        hit = True
                        break
                if not hit:
                    for j, exp in enumerate(expected):
                        if j not in used:
                            _, near = text_match(g, [exp], case)
                            if near:
                                notes.append(f"'{g}' may be a misspelling of '{near}'.")
                                break
        score = round(max_points * min(matched, len(expected)) / max(len(expected), 1), 2)
        return Outcome(score, matched >= len(expected), "needs_review" if notes else "auto", " ".join(notes) or None)

    # ---- open formats
    if _empty(response):
        return Outcome(0.0, False, "auto", "No answer submitted.")
    text = response.get("text") if isinstance(response, dict) else response
    acceptable = key.get("acceptable") or []
    if qtype == "short_answer" and acceptable:
        ok, near = text_match(text, acceptable, case)
        if ok:
            return Outcome(max_points, True, "auto")
        note = f"Possible misspelling of '{near}'." if near else "Response does not match the acceptable answers; review for a correct paraphrase."
        return Outcome(None, None, "needs_review", note)
    if qtype == "problem_solving" and acceptable:
        tol = float(key.get("numeric_tolerance") or 0)
        final = last_number(text)
        targets = [parse_number(a) for a in acceptable]
        if final is not None and any(t is not None and abs(float(final - t)) <= tol + 1e-9 for t in targets):
            return Outcome(max_points, True, "auto", "Final answer matches the key; review the solution for completeness.")
        return Outcome(None, None, "needs_review", "Final answer does not match the key; review the solution for partial credit.")
    return Outcome(None, None, "needs_review", "Requires teacher grading.")


def effective_points(db: Session, assessment_id: int) -> dict[int, float]:
    rows = db.scalars(select(AssessmentQuestion).where(AssessmentQuestion.assessment_id == assessment_id))
    return {r.question_id: r.effective_points for r in rows}


def grade_attempt(db: Session, attempt: ExaminationAttempt) -> GradingResult:
    points = effective_points(db, attempt.assessment_id)
    by_q = {a.question_id: a for a in attempt.answers}
    now = datetime.now(timezone.utc)
    for qid in attempt.question_order:
        answer = by_q.get(qid)
        if answer is None:
            answer = StudentAnswer(attempt_id=attempt.id, question_id=qid, response=None)
            db.add(answer)
            attempt.answers.append(answer)
            by_q[qid] = answer
        if answer.grading_status == "teacher_graded":
            continue
        question = db.get(Question, qid)
        max_pts = points.get(qid, question.points if question else 1.0)
        outcome = grade_response(question, answer.response, max_pts)
        answer.max_points = max_pts
        answer.auto_score = outcome.score
        answer.is_correct = outcome.is_correct
        answer.grading_note = outcome.note
        answer.grading_status = outcome.status
        answer.final_score = outcome.score if outcome.status == "auto" else None
        answer.graded_at = now if outcome.status == "auto" else None
    db.flush()
    return recompute_result(db, attempt)


def recompute_result(db: Session, attempt: ExaminationAttempt, finalized_by: int | None = None) -> GradingResult:
    answers = [a for a in attempt.answers if a.question_id in set(attempt.question_order)]
    total = sum(float(a.final_score or 0) for a in answers)
    max_score = sum(float(a.max_points or 0) for a in answers)
    pending = sum(1 for a in answers if a.grading_status in PENDING_STATUSES)
    pct = round(total / max_score * 100, 2) if max_score else 0.0
    result = attempt.result
    if result is None:
        result = GradingResult(attempt_id=attempt.id)
        db.add(result)
        attempt.result = result
    result.total_score = round(total, 2)
    result.max_score = round(max_score, 2)
    result.percentage = pct
    result.passed = pct >= float(attempt.assessment.passing_percentage)
    result.pending_items = pending
    was_final = result.is_final
    result.is_final = pending == 0
    if result.is_final and not was_final:
        result.finalized_at = datetime.now(timezone.utc)
        result.finalized_by_id = finalized_by
    if attempt.status != "in_progress":
        attempt.status = "graded" if pending == 0 else "needs_review"
    _competency_results(db, attempt, answers)
    db.flush()
    return result


def _competency_results(db: Session, attempt: ExaminationAttempt, answers: list[StudentAnswer]) -> None:
    db.execute(delete(CompetencyResult).where(CompetencyResult.attempt_id == attempt.id))
    agg: dict[int, list[float]] = {}
    for a in answers:
        q = a.question or db.get(Question, a.question_id)
        if q is None or q.competency_id is None or a.grading_status in PENDING_STATUSES:
            continue
        bucket = agg.setdefault(q.competency_id, [0.0, 0.0, 0])
        bucket[0] += float(a.final_score or 0)
        bucket[1] += float(a.max_points or 0)
        bucket[2] += 1
    for cid, (score, max_score, count) in agg.items():
        db.add(CompetencyResult(attempt_id=attempt.id, competency_id=cid, score=round(score, 2),
                                max_score=round(max_score, 2),
                                percentage=round(score / max_score * 100, 2) if max_score else 0.0,
                                item_count=int(count)))


def keyword_suggestion(question: Question, response_text: str, max_points: float) -> tuple[float, str]:
    """Transparent heuristic used when AI assistance is unavailable: overlap with the model answer."""
    model = (question.answer_key or {}).get("model_answer") or question.explanation or ""
    stop = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "it", "that", "this", "for", "on", "with",
            "as", "by", "be", "can", "from", "at", "its", "their", "they", "was", "were", "which"}
    key_terms = {w for w in re.findall(r"[a-z]{4,}", model.lower()) if w not in stop}
    words = set(re.findall(r"[a-z]{4,}", (response_text or "").lower()))
    if not key_terms:
        return 0.0, "No model answer is available, so no suggestion could be computed. Grade using the rubric."
    coverage = len(key_terms & words) / len(key_terms)
    score = round(min(1.0, coverage / 0.6) * max_points * 2) / 2
    return score, (f"Heuristic suggestion (not AI): the response uses {coverage:.0%} of the key terms in the model answer. "
                   "Confirm or adjust using the rubric.")
