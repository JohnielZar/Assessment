"""Class and learner analytics, competency mastery and intervention recommendations.

Language guidelines: learners are never labelled negatively. Mastery levels are
"Mastered", "Developing" and "Needs additional support", and every recommendation carries the
evidence it was derived from and stays in "pending_review" until a teacher approves it.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import (
    Assessment,
    CompetencyResult,
    Enrollment,
    ExaminationAssignment,
    ExaminationAttempt,
    InterventionRecommendation,
    LearningCompetency,
    SchoolClass,
    Student,
    User,
)
from app.services.settings_service import get_setting

SUBMITTED = ("submitted", "needs_review", "graded")

ACTIVITY_LIBRARY: dict[str, dict[str, list[str]]] = {
    "remediation": {
        "default": [
            "Re-teach the competency in a small group using concrete examples and a worked model.",
            "Provide a guided practice sheet with 5-8 scaffolded items that progress from simple to complex.",
            "Use peer tutoring: pair the learner with a classmate who has mastered the competency.",
            "Give a short formative check (3-5 items) after re-teaching to confirm progress.",
        ],
        "math": [
            "Use manipulatives or number lines to model the operation before moving to symbols.",
            "Work through 3 worked examples, then 5 practice items with immediate feedback.",
            "Have the learner explain each solution step aloud to surface misconceptions.",
        ],
        "science": [
            "Revisit the concept through a simple hands-on activity or demonstration.",
            "Use a concept map to connect key terms with their meanings and examples.",
            "Provide a vocabulary card set (term, meaning, picture) for review.",
        ],
        "english": [
            "Use a graphic organizer to break down the text or skill into steps.",
            "Provide leveled reading passages with guided comprehension questions.",
        ],
        "filipino": [
            "Gumamit ng graphic organizer at maiikling babasahin na may gabay na tanong.",
            "Magbigay ng karagdagang pagsasanay na may halimbawa at agarang feedback.",
        ],
    },
    "reinforcement": {
        "default": [
            "Assign additional practice exercises focused on this competency (10-15 minutes daily).",
            "Use exit tickets for the next lessons to monitor understanding of this competency.",
            "Provide a self-check answer key so learners can review mistakes independently.",
        ],
        "math": ["Give spiral review items on this skill in the next three lessons.",
                 "Use error-analysis tasks where learners find and correct mistakes in sample solutions."],
        "science": ["Use quick concept-check questions and short think-pair-share discussions.",
                    "Assign a short reflection connecting the concept to daily life."],
    },
    "enrichment": {
        "default": [
            "Offer an extension task that applies the competency to a real-life problem.",
            "Invite the learner to create questions or a mini-lesson for peers on this topic.",
            "Provide a challenge activity that requires analysis or evaluation (HOTS).",
        ],
        "math": ["Provide non-routine problems or puzzles that use the same concept.",
                 "Have the learner design a word problem set with solutions for classmates."],
        "science": ["Assign a mini-investigation or research task related to the concept.",
                    "Have the learner design a simple experiment and present the results."],
    },
}


def subject_key(name: str | None) -> str:
    n = (name or "").lower()
    for key in ("math", "science", "english", "filipino"):
        if key in n:
            return key
    return "default"


def activities_for(rec_type: str, subject_name: str | None) -> list[str]:
    lib = ACTIVITY_LIBRARY[rec_type]
    specific = lib.get(subject_key(subject_name), [])
    return (specific + lib["default"])[:5]


def mastery_label(pct: float | None, cfg: dict[str, Any]) -> str | None:
    if pct is None:
        return None
    if pct >= float(cfg["mastery_threshold"]):
        return "Mastered"
    if pct >= float(cfg["developing_threshold"]):
        return "Developing"
    return "Needs additional support"


def class_assessments(db: Session, cls: SchoolClass) -> list[Assessment]:
    student_ids = select(Enrollment.student_id).where(Enrollment.class_id == cls.id)
    ids = db.scalars(
        select(ExaminationAssignment.assessment_id).where(
            or_(ExaminationAssignment.class_id == cls.id, ExaminationAssignment.student_id.in_(student_ids))
        ).distinct()
    ).all()
    if not ids:
        return []
    return list(db.scalars(select(Assessment).where(Assessment.id.in_(ids)).order_by(Assessment.created_at)))


def latest_attempt_map(db: Session, assessment_ids: list[int], student_ids: list[int]) -> dict[tuple[int, int], ExaminationAttempt]:
    if not assessment_ids or not student_ids:
        return {}
    rows = db.scalars(
        select(ExaminationAttempt)
        .where(ExaminationAttempt.assessment_id.in_(assessment_ids), ExaminationAttempt.student_id.in_(student_ids),
               ExaminationAttempt.status.in_(SUBMITTED))
        .order_by(ExaminationAttempt.attempt_number.desc())
    )
    out: dict[tuple[int, int], ExaminationAttempt] = {}
    for r in rows:
        out.setdefault((r.assessment_id, r.student_id), r)
    return out


def _competency_rollup(db: Session, attempt_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not attempt_ids:
        return {}
    roll: dict[int, dict[str, Any]] = {}
    for cr in db.scalars(select(CompetencyResult).where(CompetencyResult.attempt_id.in_(attempt_ids))):
        r = roll.setdefault(cr.competency_id, {"competency": cr.competency, "score": 0.0, "max": 0.0, "items": 0})
        r["score"] += cr.score
        r["max"] += cr.max_score
        r["items"] += cr.item_count
    return roll


def class_analytics(db: Session, cls: SchoolClass) -> dict[str, Any]:
    cfg = get_setting(db, "analytics")
    enrollments = list(db.scalars(select(Enrollment).where(Enrollment.class_id == cls.id, Enrollment.status == "active")))
    students = [e.student for e in enrollments if not e.student.is_archived]
    sids = [s.id for s in students]
    assessments = class_assessments(db, cls)
    attempts = latest_attempt_map(db, [a.id for a in assessments], sids)

    assessment_rows = []
    for a in assessments:
        rel = [att for (aid, _), att in attempts.items() if aid == a.id]
        pcts = [att.result.percentage for att in rel if att.result and att.result.is_final]
        assessment_rows.append({
            "assessment_id": a.id, "title": a.title, "type": a.assessment_type, "quarter": a.quarter,
            "date": (a.published_at or a.created_at).isoformat(),
            "submitted": len(rel), "enrolled": len(sids),
            "completion_rate": round(len(rel) / len(sids) * 100, 1) if sids else None,
            "mps": round(statistics.fmean(pcts), 2) if pcts else None,
            "pass_rate": round(sum(1 for att in rel if att.result and att.result.passed) / len(rel) * 100, 1) if rel else None,
            "pending_review": sum(1 for att in rel if att.status == "needs_review"),
        })

    # per learner
    learners = []
    per_student_comp: dict[int, dict[int, dict[str, Any]]] = {}
    for s in students:
        s_attempts = [att for (aid, sid), att in attempts.items() if sid == s.id]
        pcts = [att.result.percentage for att in s_attempts if att.result and att.result.is_final]
        comp = _competency_rollup(db, [att.id for att in s_attempts])
        per_student_comp[s.id] = comp
        gaps = [
            {"competency_id": cid, "description": r["competency"].description,
             "percentage": round(r["score"] / r["max"] * 100, 1)}
            for cid, r in comp.items()
            if r["max"] and r["items"] >= int(cfg["min_items_per_competency"])
            and r["score"] / r["max"] * 100 < float(cfg["mastery_threshold"])
        ]
        avg = round(statistics.fmean(pcts), 2) if pcts else None
        needs_support = (avg is not None and avg < float(cfg["developing_threshold"])) or any(
            g["percentage"] < float(cfg["developing_threshold"]) for g in gaps)
        learners.append({
            "student_id": s.id, "name": s.full_name, "lrn": s.lrn, "assessments_taken": len(s_attempts),
            "average": avg, "level": mastery_label(avg, cfg), "competency_gaps": gaps, "needs_support": needs_support,
        })
    learners.sort(key=lambda x: (x["average"] is None, x["average"] if x["average"] is not None else 0))

    # competency mastery across class
    comp_rows: dict[int, dict[str, Any]] = {}
    for comp in per_student_comp.values():
        for cid, r in comp.items():
            if not r["max"]:
                continue
            pct = r["score"] / r["max"] * 100
            row = comp_rows.setdefault(cid, {"competency_id": cid, "description": r["competency"].description,
                                             "code": r["competency"].code, "is_illustrative": r["competency"].is_illustrative,
                                             "values": [], "items": 0})
            row["values"].append(pct)
            row["items"] = max(row["items"], r["items"])
    competencies = []
    for row in comp_rows.values():
        vals = row.pop("values")
        mean = round(statistics.fmean(vals), 1)
        competencies.append({
            **row, "learners_assessed": len(vals), "mean_percentage": mean, "level": mastery_label(mean, cfg),
            "mastered": sum(1 for v in vals if v >= float(cfg["mastery_threshold"])),
            "developing": sum(1 for v in vals if float(cfg["developing_threshold"]) <= v < float(cfg["mastery_threshold"])),
            "needs_support": sum(1 for v in vals if v < float(cfg["developing_threshold"])),
        })
    competencies.sort(key=lambda c: c["mean_percentage"])

    all_pcts = [lr["average"] for lr in learners if lr["average"] is not None]
    return {
        "class": {"id": cls.id, "name": cls.name, "subject": cls.subject.name, "section": cls.section.name,
                  "grade_level": cls.section.grade_level.name, "school_year": cls.school_year},
        "summary": {
            "enrolled": len(students), "assessments": len(assessments),
            "class_average": round(statistics.fmean(all_pcts), 2) if all_pcts else None,
            "learners_needing_support": sum(1 for lr in learners if lr["needs_support"]),
            "competencies_tracked": len(competencies),
        },
        "assessments": assessment_rows,
        "learners": learners,
        "competencies": competencies,
        "criteria": cfg,
    }


def learner_analytics(db: Session, student: Student, teacher: User | None = None,
                      only_released: bool = False) -> dict[str, Any]:
    from app.services.exams import results_visible

    cfg = get_setting(db, "analytics")
    q = select(ExaminationAttempt).where(ExaminationAttempt.student_id == student.id,
                                         ExaminationAttempt.status.in_(SUBMITTED))
    attempts = list(db.scalars(q.order_by(ExaminationAttempt.submitted_at)))
    if teacher is not None:
        attempts = [a for a in attempts if a.assessment.owner_id == teacher.id]
    if only_released:
        attempts = [a for a in attempts if results_visible(a)]
    latest: dict[int, ExaminationAttempt] = {}
    for a in attempts:
        latest[a.assessment_id] = a
    final = [a for a in latest.values() if a.result and a.result.is_final]
    timeline = [
        {"attempt_id": a.id, "assessment_id": a.assessment_id, "title": a.assessment.title,
         "subject": a.assessment.subject.name if a.assessment.subject else None, "quarter": a.assessment.quarter,
         "date": (a.submitted_at or a.started_at).isoformat(), "percentage": a.result.percentage,
         "score": a.result.total_score, "max_score": a.result.max_score, "passed": a.result.passed}
        for a in sorted(final, key=lambda x: x.submitted_at or x.started_at)
    ]
    by_subject: dict[str, list[float]] = defaultdict(list)
    by_quarter: dict[str, list[float]] = defaultdict(list)
    for t in timeline:
        by_subject[t["subject"] or "Unspecified"].append(t["percentage"])
        by_quarter[f"Q{t['quarter']}" if t["quarter"] else "Unspecified"].append(t["percentage"])
    comp = _competency_rollup(db, [a.id for a in final])
    competencies = []
    for cid, r in comp.items():
        if not r["max"]:
            continue
        pct = round(r["score"] / r["max"] * 100, 1)
        competencies.append({"competency_id": cid, "description": r["competency"].description,
                             "subject": r["competency"].subject.name, "percentage": pct, "items": r["items"],
                             "level": mastery_label(pct, cfg),
                             "enough_evidence": r["items"] >= int(cfg["min_items_per_competency"])})
    competencies.sort(key=lambda c: c["percentage"])
    trend = None
    if len(timeline) >= 3:
        first = statistics.fmean(t["percentage"] for t in timeline[: len(timeline) // 2])
        last = statistics.fmean(t["percentage"] for t in timeline[len(timeline) // 2:])
        trend = "improving" if last - first > 5 else "declining" if first - last > 5 else "steady"
    recs = list(db.scalars(select(InterventionRecommendation).where(
        InterventionRecommendation.student_id == student.id,
        InterventionRecommendation.status.in_(("approved", "completed", "pending_review")))))
    avg = round(statistics.fmean(t["percentage"] for t in timeline), 2) if timeline else None
    return {
        "student": {"id": student.id, "name": student.full_name, "lrn": student.lrn,
                    "grade_level": student.grade_level.name if student.grade_level else None},
        "summary": {"assessments_completed": len(timeline), "average": avg, "level": mastery_label(avg, cfg),
                    "trend": trend},
        "timeline": timeline,
        "by_subject": [{"subject": k, "average": round(statistics.fmean(v), 2), "count": len(v)} for k, v in by_subject.items()],
        "by_quarter": [{"quarter": k, "average": round(statistics.fmean(v), 2), "count": len(v)} for k, v in sorted(by_quarter.items())],
        "competencies": competencies,
        "strengths": [c for c in competencies if c["level"] == "Mastered" and c["enough_evidence"]],
        "gaps": [c for c in competencies if c["level"] != "Mastered" and c["enough_evidence"]],
        "recommendations": [recommendation_out(r) for r in recs],
        "criteria": cfg,
    }


def recommendation_out(r: InterventionRecommendation) -> dict[str, Any]:
    return {
        "id": r.id, "rec_type": r.rec_type, "status": r.status, "evidence": r.evidence,
        "recommendation": r.recommendation, "activities": r.activities or [], "teacher_notes": r.teacher_notes,
        "generated_by": r.generated_by, "created_at": r.created_at.isoformat(),
        "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
        "student_id": r.student_id, "student_name": r.student.full_name if r.student else None,
        "class_id": r.class_id, "class_name": r.school_class.name if r.school_class else None,
        "competency_id": r.competency_id,
        "competency": r.competency.description if r.competency else None,
        "assessment_id": r.assessment_id,
    }


LEARNER_TEXT: dict[str, dict[str, Any]] = {
    "remediation": {
        "label": "Keep practising",
        "message": "Let's strengthen your understanding of this topic, one step at a time.",
        "activities": [
            "Review your notes and the worked examples for this topic.",
            "Practise a few items at a time and check each answer before moving on.",
            "Explain each step of your solution in your own words.",
            "Ask your teacher or a classmate about any step that is unclear.",
        ],
    },
    "reinforcement": {
        "label": "Build confidence",
        "message": "You are getting there. A little more practice will make this topic stick.",
        "activities": [
            "Do a short review of this topic each week to keep it fresh.",
            "Try mixed practice items that combine this topic with others you know.",
            "Check your work for small errors before you submit.",
        ],
    },
    "enrichment": {
        "label": "Go further",
        "message": "Great work on this topic! Here are ways to stretch your thinking.",
        "activities": [
            "Try challenge problems or real-life applications of this topic.",
            "Write your own question about this topic and solve it.",
            "Help a classmate by explaining how you solved a problem.",
        ],
    },
}


def learner_recommendation_out(r: InterventionRecommendation) -> dict[str, Any]:
    """What a learner sees: encouraging wording and self-study activities, never the teacher-facing evidence."""
    text = LEARNER_TEXT.get(r.rec_type, LEARNER_TEXT["reinforcement"])
    return {
        "id": r.id, "rec_type": r.rec_type, "label": text["label"], "status": r.status,
        "recommendation": text["message"], "activities": text["activities"], "evidence": "",
        "teacher_notes": r.teacher_notes, "generated_by": r.generated_by, "created_at": r.created_at.isoformat(),
        "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
        "student_id": r.student_id, "student_name": None,
        "class_id": r.class_id, "class_name": r.school_class.name if r.school_class else None,
        "competency_id": r.competency_id, "competency": r.competency.description if r.competency else None,
        "assessment_id": r.assessment_id,
    }


def generate_recommendations(db: Session, cls: SchoolClass, actor: User) -> list[InterventionRecommendation]:
    cfg = get_setting(db, "analytics")
    data = class_analytics(db, cls)
    subject = cls.subject.name
    existing = {
        (r.student_id, r.competency_id, r.rec_type)
        for r in db.scalars(select(InterventionRecommendation).where(
            InterventionRecommendation.class_id == cls.id,
            InterventionRecommendation.status.in_(("pending_review", "approved"))))
    }
    created: list[InterventionRecommendation] = []

    def add(student_id: int | None, competency_id: int | None, rec_type: str, evidence: str, text: str) -> None:
        if (student_id, competency_id, rec_type) in existing:
            return
        existing.add((student_id, competency_id, rec_type))
        rec = InterventionRecommendation(
            school_id=cls.school_id, class_id=cls.id, student_id=student_id, competency_id=competency_id,
            rec_type=rec_type, evidence=evidence, recommendation=text,
            activities=activities_for(rec_type, subject), status="pending_review", generated_by="system",
            created_by_id=actor.id,
        )
        db.add(rec)
        created.append(rec)

    for comp in data["competencies"]:
        if comp["mean_percentage"] < float(cfg["class_reinforcement_threshold"]) and comp["learners_assessed"] >= 3:
            add(None, comp["competency_id"], "reinforcement",
                f"Class mean of {comp['mean_percentage']}% across {comp['learners_assessed']} learners; "
                f"{comp['needs_support']} learner(s) below {cfg['developing_threshold']}%.",
                f"Re-teach or reinforce this competency with the whole class: {comp['description']}")
    for lr in data["learners"]:
        for gap in lr["competency_gaps"]:
            if gap["percentage"] < float(cfg["developing_threshold"]):
                add(lr["student_id"], gap["competency_id"], "remediation",
                    f"Earned {gap['percentage']}% on items mapped to this competency (mastery threshold "
                    f"{cfg['mastery_threshold']}%).",
                    f"Provide targeted remediation on: {gap['description']}")
            else:
                add(lr["student_id"], gap["competency_id"], "reinforcement",
                    f"Earned {gap['percentage']}% on this competency, close to the {cfg['mastery_threshold']}% mastery threshold.",
                    f"Provide additional practice exercises on: {gap['description']}")
        if lr["average"] is not None and lr["average"] >= float(cfg["enrichment_threshold"]) and lr["assessments_taken"] >= 1:
            add(lr["student_id"], None, "enrichment",
                f"Average of {lr['average']}% across {lr['assessments_taken']} assessment(s).",
                "Offer differentiated enrichment activities that extend learning beyond the competency.")
    db.flush()
    return created


def review_recommendation(rec: InterventionRecommendation, status: str, notes: str | None, actor: User,
                          recommendation: str | None = None, activities: list[str] | None = None) -> None:
    rec.status = status
    rec.teacher_notes = notes
    if recommendation:
        rec.recommendation = recommendation
    if activities is not None:
        rec.activities = activities
    rec.reviewed_by_id = actor.id
    rec.reviewed_at = datetime.now(timezone.utc)


def competency_lookup(db: Session, ids: list[int]) -> dict[int, LearningCompetency]:
    if not ids:
        return {}
    return {c.id: c for c in db.scalars(select(LearningCompetency).where(LearningCompetency.id.in_(ids)))}
