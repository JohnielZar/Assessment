"""Psychometric item analysis.

Method (documented in USER_GUIDE.md and shown in the UI)
--------------------------------------------------------
* Examinees: each learner's most recent submitted attempt for the assessment.
* Ranking: by total score (descending); ties are broken by attempt id so results are reproducible.
* Upper and lower groups: the top and bottom `group_fraction` of examinees (Kelley's 27% by
  default, configurable). Group size n = round(fraction x N), at least 1 and at most N // 2.
* Difficulty index p = number of correct responses / number of valid responses. A response is
  "correct" when it earns full credit. Omitted items count as incorrect by default (configurable),
  and omissions are reported separately.
* Discrimination index D = (correct in upper group / upper group size)
                          - (correct in lower group / lower group size).
* Open-ended (rubric-scored) items use the mean proportion of points earned instead of the
  correct/incorrect split and are labelled "score-based".
* Distractor analysis for option-based items counts selections overall and per group.
  A distractor chosen by fewer than `nonfunctional_distractor_pct` percent of examinees is
  "non-functioning"; one chosen more often by the upper than the lower group is flagged.
* Reliability: KR-20 when every item is dichotomously scored.
Statistics from fewer than `min_examinees_any` examinees are withheld; fewer than
`min_examinees_reliable` produce a caution.
"""
from __future__ import annotations

import math
import statistics
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Assessment, ExaminationAttempt, ItemAnalysisResult, Question
from app.services.grading import PENDING_STATUSES, _empty
from app.services.questions import is_option_based
from app.services.settings_service import get_setting

SUBMITTED = ("submitted", "needs_review", "graded")


def latest_attempts(db: Session, assessment_id: int) -> list[ExaminationAttempt]:
    rows = db.scalars(
        select(ExaminationAttempt)
        .where(ExaminationAttempt.assessment_id == assessment_id, ExaminationAttempt.status.in_(SUBMITTED))
        .order_by(ExaminationAttempt.student_id, ExaminationAttempt.attempt_number.desc())
    )
    latest: dict[int, ExaminationAttempt] = {}
    for r in rows:
        latest.setdefault(r.student_id, r)
    return list(latest.values())


def difficulty_label(p: float | None, cfg: dict[str, Any]) -> str | None:
    if p is None:
        return None
    if p >= cfg["difficulty_easy_min"]:
        return "Easy"
    if p <= cfg["difficulty_difficult_max"]:
        return "Difficult"
    return "Moderate"


def discrimination_label(d: float | None, cfg: dict[str, Any]) -> str | None:
    if d is None:
        return None
    if d < 0:
        return "Negative"
    if d >= cfg["discrimination_very_good_min"]:
        return "Very good"
    if d >= cfg["discrimination_good_min"]:
        return "Good"
    if d >= cfg["discrimination_fair_min"]:
        return "Fair"
    return "Poor"


def recommend(p: float | None, d: float | None, cfg: dict[str, Any]) -> str:
    if p is None or d is None:
        return "insufficient_data"
    if d < 0:
        return "reject"
    if d >= cfg["discrimination_very_good_min"]:
        return "retain"
    if d >= cfg["discrimination_good_min"]:
        return "retain" if difficulty_label(p, cfg) == "Moderate" else "revise"
    if d >= cfg["discrimination_fair_min"]:
        return "revise"
    return "reject"


def _group_size(n: int, fraction: float) -> int:
    if n < 2:
        return 0
    return max(1, min(n // 2, round(fraction * n)))


def _describe(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"mean": None, "median": None, "max": None, "min": None, "sd": None}
    return {
        "mean": round(statistics.fmean(values), 2),
        "median": round(statistics.median(values), 2),
        "max": round(max(values), 2),
        "min": round(min(values), 2),
        "sd": round(statistics.stdev(values), 2) if len(values) > 1 else 0.0,
    }


def analyze(db: Session, assessment: Assessment, persist: bool = True) -> dict[str, Any]:
    cfg = get_setting(db, "item_analysis")
    attempts = latest_attempts(db, assessment.id)
    n = len(attempts)
    warnings: list[str] = []
    min_any, min_reliable = int(cfg["min_examinees_any"]), int(cfg["min_examinees_reliable"])
    reliable_enough = n >= min_any
    if n == 0:
        warnings.append("No submitted attempts yet. Item analysis will be available after learners take the assessment.")
    elif n < min_any:
        warnings.append(f"Only {n} examinee(s). At least {min_any} are needed before difficulty and discrimination "
                        "indices are shown; the values would not be meaningful.")
    elif n < min_reliable:
        warnings.append(f"Small sample ({n} examinees, fewer than {min_reliable}). Interpret indices with caution; "
                        "they can change substantially with more examinees.")
    pending_attempts = sum(1 for a in attempts if a.result and a.result.pending_items > 0)
    if pending_attempts:
        warnings.append(f"{pending_attempts} attempt(s) still have items awaiting teacher grading. Rankings and "
                        "open-ended item statistics may change after grading is completed.")

    totals = {a.id: float(a.result.total_score if a.result else 0) for a in attempts}
    ranked = sorted(attempts, key=lambda a: (-totals[a.id], a.id))
    g = _group_size(n, float(cfg["group_fraction"]))
    upper_ids = {a.id for a in ranked[:g]}
    lower_ids = {a.id for a in ranked[n - g:]} if g else set()

    answer_map = {(a.id, ans.question_id): ans for a in attempts for ans in a.answers}
    items_out: list[dict[str, Any]] = []
    dichotomous_matrix: list[list[int]] = []
    all_dichotomous = True
    total_distractors = functioning_distractors = 0

    for order, aq in enumerate(assessment.items, 1):
        q = aq.question
        presented = [a for a in attempts if q.id in (a.question_order or [])]
        answers = [answer_map.get((a.id, q.id)) for a in presented]
        omitted = sum(1 for ans in answers if ans is None or _empty(ans.response))
        pending = sum(1 for ans in answers if ans is not None and ans.grading_status in PENDING_STATUSES)
        option_based = is_option_based(q.question_type, q.options)
        subjective = q.question_type in ("essay", "short_answer", "problem_solving") or (
            q.question_type in ("situational", "hots") and not option_based)
        flags: list[str] = []

        def credit(att: ExaminationAttempt, q: Question = q) -> float | None:
            ans = answer_map.get((att.id, q.id))
            if ans is None:
                return 0.0
            if ans.grading_status in PENDING_STATUSES:
                return None
            return float(ans.final_score or 0) / float(ans.max_points or 1)

        p = d = None
        n_correct = upper_correct = lower_correct = 0
        if subjective:
            all_dichotomous = False
            credits = [c for c in (credit(a) for a in presented) if c is not None]
            if pending:
                flags.append("pending_grading")
            if credits and reliable_enough:
                p = round(statistics.fmean(credits), 3)
                up = [c for c in (credit(a) for a in presented if a.id in upper_ids) if c is not None]
                lo = [c for c in (credit(a) for a in presented if a.id in lower_ids) if c is not None]
                if up and lo:
                    d = round(statistics.fmean(up) - statistics.fmean(lo), 3)
            n_correct = sum(1 for c in credits if c >= 0.999)
            flags.append("score_based")
        else:
            correct_flags = {}
            for a in presented:
                c = credit(a)
                correct_flags[a.id] = 1 if (c is not None and c >= 0.999) else 0
            n_correct = sum(correct_flags.values())
            valid = len(presented) if cfg["count_omitted_as_incorrect"] else len(presented) - omitted
            if valid and reliable_enough:
                p = round(n_correct / valid, 3)
            up_presented = [a for a in presented if a.id in upper_ids]
            lo_presented = [a for a in presented if a.id in lower_ids]
            upper_correct = sum(correct_flags[a.id] for a in up_presented)
            lower_correct = sum(correct_flags[a.id] for a in lo_presented)
            if up_presented and lo_presented and reliable_enough:
                d = round(upper_correct / len(up_presented) - lower_correct / len(lo_presented), 3)
            dichotomous_matrix.append([correct_flags.get(a.id, 0) for a in ranked])
            if pending:
                flags.append("pending_grading")

        distractors: list[dict[str, Any]] | None = None
        if option_based and presented:
            distractors = []
            counts = {o.id: [0, 0, 0] for o in q.options}  # total, upper, lower
            for a in presented:
                ans = answer_map.get((a.id, q.id))
                resp = ans.response if ans else None
                sel = resp.get("option_id") if isinstance(resp, dict) else resp
                try:
                    sel = int(sel) if sel is not None else None
                except (TypeError, ValueError):
                    sel = None
                if sel in counts:
                    counts[sel][0] += 1
                    counts[sel][1] += a.id in upper_ids
                    counts[sel][2] += a.id in lower_ids
            wrong_counts = [counts[o.id][0] for o in q.options if not o.is_correct]
            top_wrong = max(wrong_counts) if wrong_counts else 0
            for idx, o in enumerate(q.options):
                total, up, lo = counts[o.id]
                pct = round(total / len(presented) * 100, 1)
                entry = {"option_id": o.id, "label": chr(65 + idx), "text": o.text, "is_correct": o.is_correct,
                         "count": total, "percent": pct, "upper": up, "lower": lo, "flags": []}
                if not o.is_correct and reliable_enough:  # counts are always shown; judgments need enough examinees
                    total_distractors += 1
                    if pct < float(cfg["nonfunctional_distractor_pct"]):
                        entry["flags"].append("non_functioning")
                    else:
                        functioning_distractors += 1
                    if up > lo:
                        entry["flags"].append("attracts_upper_group")
                    if total and total == top_wrong:
                        entry["flags"].append("most_common_incorrect")
                    if total and total >= n_correct:
                        entry["flags"].append("chosen_as_often_as_key")
                distractors.append(entry)

        dl, disc_l = difficulty_label(p, cfg), discrimination_label(d, cfg)
        if d is not None and d < 0:
            flags.append("negative_discrimination")
        if p is not None and p >= 0.95:
            flags.append("very_easy")
        if p is not None and p <= 0.10:
            flags.append("very_difficult")
        if not presented:
            flags.append("no_responses")
        items_out.append({
            "order": order, "question_id": q.id, "question_type": q.question_type, "stem": q.stem,
            "competency": q.competency.description if q.competency else None,
            "cognitive_level": q.cognitive_level, "intended_difficulty": q.difficulty,
            "n_examinees": len(presented), "n_correct": n_correct, "n_omitted": omitted, "n_pending": pending,
            "difficulty_index": p, "difficulty_label": dl, "discrimination_index": d, "discrimination_label": disc_l,
            "upper_group_size": len([a for a in presented if a.id in upper_ids]),
            "lower_group_size": len([a for a in presented if a.id in lower_ids]),
            "upper_correct": upper_correct, "lower_correct": lower_correct,
            "distractors": distractors, "flags": flags, "recommendation": recommend(p, d, cfg),
        })

    percents = [float(a.result.percentage) for a in attempts if a.result]
    raw_scores = [totals[a.id] for a in attempts]
    passed = sum(1 for a in attempts if a.result and a.result.passed)
    bins = [0] * 10
    for pct in percents:
        bins[min(int(pct // 10), 9)] += 1
    kr20 = None
    if all_dichotomous and len(dichotomous_matrix) >= 2 and n >= 2:
        k = len(dichotomous_matrix)
        person_totals = [sum(row[i] for row in dichotomous_matrix) for i in range(n)]
        var = statistics.pvariance(person_totals)
        if var > 0:
            pq = sum((sum(row) / n) * (1 - sum(row) / n) for row in dichotomous_matrix)
            kr20 = round((k / (k - 1)) * (1 - pq / var), 3)

    diff_dist = {"Easy": 0, "Moderate": 0, "Difficult": 0, "Not computed": 0}
    disc_dist = {"Very good": 0, "Good": 0, "Fair": 0, "Poor": 0, "Negative": 0, "Not computed": 0}
    for it in items_out:
        diff_dist[it["difficulty_label"] or "Not computed"] += 1
        disc_dist[it["discrimination_label"] or "Not computed"] += 1

    summary = {
        "n_examinees": n,
        "group_size": g,
        "group_fraction": float(cfg["group_fraction"]),
        "max_score": float(assessment.total_points),
        "raw_scores": _describe(raw_scores),
        "percent_scores": _describe(percents),
        "mps": round(statistics.fmean(percents), 2) if percents else None,
        "passing_percentage": float(assessment.passing_percentage),
        "passed": passed,
        "pass_rate": round(passed / n * 100, 1) if n else None,
        "score_distribution": [{"range": f"{i * 10}-{i * 10 + 9 if i < 9 else 100}%", "count": c} for i, c in enumerate(bins)],
        "difficulty_distribution": diff_dist,
        "discrimination_distribution": disc_dist,
        "distractor_effectiveness": round(functioning_distractors / total_distractors * 100, 1) if total_distractors else None,
        "kr20": kr20 if reliable_enough else None,
        "kr20_note": ("KR-20 is computed only when every item is scored right/wrong." if not all_dichotomous else None),
        "reliable": n >= min_reliable,
    }
    computed_at = datetime.now(timezone.utc)
    if persist and n:
        db.execute(delete(ItemAnalysisResult).where(ItemAnalysisResult.assessment_id == assessment.id))
        for it in items_out:
            db.add(ItemAnalysisResult(
                assessment_id=assessment.id, question_id=it["question_id"], computed_at=computed_at,
                n_examinees=it["n_examinees"], n_correct=it["n_correct"], n_omitted=it["n_omitted"],
                difficulty_index=it["difficulty_index"], difficulty_label=it["difficulty_label"],
                discrimination_index=it["discrimination_index"], discrimination_label=it["discrimination_label"],
                upper_group_size=it["upper_group_size"], lower_group_size=it["lower_group_size"],
                upper_correct=it["upper_correct"], lower_correct=it["lower_correct"],
                distractors=it["distractors"], flags=it["flags"], recommendation=it["recommendation"],
            ))
        db.flush()
    return {
        "assessment_id": assessment.id,
        "title": assessment.title,
        "computed_at": computed_at.isoformat(),
        "summary": summary,
        "items": items_out,
        "warnings": warnings,
        "thresholds": cfg,
        "method": (
            f"Upper/lower groups: top and bottom {round(float(cfg['group_fraction']) * 100)}% of examinees ranked by "
            "total score (ties broken by attempt order). Difficulty index p = correct / valid responses "
            f"(omissions {'counted as incorrect' if cfg['count_omitted_as_incorrect'] else 'excluded'}). "
            "Discrimination index D = p(upper) - p(lower). Rubric-scored items use mean proportion of points."
        ),
    }


def safe_float(x: Any) -> float | None:
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None
