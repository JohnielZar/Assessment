"""Item analysis, class and learner analytics, school analytics and intervention recommendations."""
from __future__ import annotations

import statistics
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import DB, ActiveUser, forbidden, is_school_admin, is_sysadmin, not_found, require_permission
from app.models import (
    Assessment,
    ExaminationAttempt,
    GradingResult,
    InterventionRecommendation,
    SchoolClass,
    Student,
    Subject,
    User,
)
from app.services.access import (
    can_view_learner_results,
    classes_query,
    get_assessment,
    get_class,
    get_student,
)
from app.services.analytics import (
    class_analytics,
    generate_recommendations,
    learner_analytics,
    recommendation_out,
    review_recommendation,
)
from app.services.audit import audit
from app.services.item_analysis import analyze

router = APIRouter(prefix="/analytics", tags=["Analytics"])
Viewer = Annotated[User, Depends(require_permission("analytics.view", "analytics.school", any_of=True))]
Intervener = Annotated[User, Depends(require_permission("interventions.manage"))]


@router.get("/item-analysis/{assessment_id}")
def item_analysis(assessment_id: int, db: DB, user: Viewer) -> dict[str, Any]:
    a = get_assessment(db, user, assessment_id)
    result = analyze(db, a, persist=a.owner_id == user.id)
    db.commit()
    return result


@router.get("/classes/{class_id}")
def class_view(class_id: int, db: DB, user: Viewer) -> dict[str, Any]:
    cls = get_class(db, user, class_id)
    return class_analytics(db, cls)


@router.get("/learners/{student_id}")
def learner_view(student_id: int, db: DB, user: Viewer) -> dict[str, Any]:
    student = get_student(db, user, student_id)
    if not can_view_learner_results(db, user, student):
        raise forbidden()
    teacher = user if not (is_sysadmin(user) or is_school_admin(user)) else None
    return learner_analytics(db, student, teacher=teacher)


@router.get("/overview")
def overview(db: DB, user: Viewer, school_id: int | None = None) -> dict[str, Any]:
    """Teacher: own classes. School admin: own school. System admin: any school (or all)."""
    q = classes_query(user).where(SchoolClass.is_archived.is_(False))
    if is_sysadmin(user) and school_id:
        q = q.where(SchoolClass.school_id == school_id)
    classes = list(db.scalars(q))
    rows = []
    for cls in classes:
        data = class_analytics(db, cls)
        rows.append({
            "class_id": cls.id, "name": cls.name, "subject": data["class"]["subject"],
            "section": data["class"]["section"], "grade_level": data["class"]["grade_level"],
            "teacher": cls.teacher.full_name if cls.teacher else None, **data["summary"],
            "weakest_competencies": data["competencies"][:3],
        })
    by_subject: dict[str, list[float]] = {}
    by_grade: dict[str, list[float]] = {}
    for r in rows:
        if r["class_average"] is not None:
            by_subject.setdefault(r["subject"], []).append(r["class_average"])
            by_grade.setdefault(r["grade_level"], []).append(r["class_average"])
    avgs = [r["class_average"] for r in rows if r["class_average"] is not None]
    return {
        "summary": {
            "classes": len(rows), "learners": sum(r["enrolled"] for r in rows),
            "assessments": sum(r["assessments"] for r in rows),
            "overall_average": round(statistics.fmean(avgs), 2) if avgs else None,
            "learners_needing_support": sum(r["learners_needing_support"] for r in rows),
        },
        "classes": rows,
        "by_subject": [{"subject": k, "average": round(statistics.fmean(v), 2), "classes": len(v)} for k, v in sorted(by_subject.items())],
        "by_grade_level": [{"grade_level": k, "average": round(statistics.fmean(v), 2), "classes": len(v)} for k, v in sorted(by_grade.items())],
    }


@router.get("/assessments/{assessment_id}/competencies")
def assessment_competencies(assessment_id: int, db: DB, user: Viewer) -> dict[str, Any]:
    from app.models import CompetencyResult

    a = get_assessment(db, user, assessment_id)
    attempt_ids = select(ExaminationAttempt.id).where(ExaminationAttempt.assessment_id == a.id,
                                                      ExaminationAttempt.status.in_(("graded", "needs_review")))
    rows = db.execute(
        select(CompetencyResult.competency_id, func.sum(CompetencyResult.score), func.sum(CompetencyResult.max_score),
               func.count(CompetencyResult.id))
        .where(CompetencyResult.attempt_id.in_(attempt_ids)).group_by(CompetencyResult.competency_id)).all()
    from app.services.analytics import competency_lookup, mastery_label
    from app.services.settings_service import get_setting

    cfg = get_setting(db, "analytics")
    comps = competency_lookup(db, [r[0] for r in rows])
    out = []
    for cid, score, max_score, n in rows:
        pct = round(float(score) / float(max_score) * 100, 1) if max_score else None
        out.append({"competency_id": cid, "description": comps[cid].description if cid in comps else "",
                    "code": comps[cid].code if cid in comps else None, "learners": n, "percentage": pct,
                    "level": mastery_label(pct, cfg)})
    out.sort(key=lambda r: (r["percentage"] is None, r["percentage"] or 0))
    return {"assessment_id": a.id, "title": a.title, "competencies": out}


# ---------- interventions ----------
@router.get("/interventions")
def list_interventions(db: DB, user: Viewer, class_id: int | None = None, student_id: int | None = None,
                       status_filter: str | None = None) -> list[dict[str, Any]]:
    q = select(InterventionRecommendation)
    if class_id:
        get_class(db, user, class_id)
        q = q.where(InterventionRecommendation.class_id == class_id)
    else:
        visible = classes_query(user).with_only_columns(SchoolClass.id)
        q = q.where(InterventionRecommendation.class_id.in_(visible))
    if student_id:
        q = q.where(InterventionRecommendation.student_id == student_id)
    if status_filter:
        q = q.where(InterventionRecommendation.status == status_filter)
    rows = db.scalars(q.order_by(InterventionRecommendation.created_at.desc()).limit(500))
    return [recommendation_out(r) for r in rows]


@router.post("/classes/{class_id}/interventions/generate")
def generate(class_id: int, request: Request, db: DB, user: Intervener) -> dict[str, Any]:
    cls = get_class(db, user, class_id, write=True)
    created = generate_recommendations(db, cls, user)
    audit(db, user, "interventions.generated", "class", cls.id, {"created": len(created)}, request)
    db.commit()
    return {"created": len(created), "items": [recommendation_out(r) for r in created],
            "note": "Recommendations are pending your review. Approve, edit or dismiss each one before acting on it."}


class ReviewIn(BaseModel):
    status: str = Field(pattern="^(approved|dismissed|completed|pending_review)$")
    teacher_notes: str | None = Field(default=None, max_length=3000)
    recommendation: str | None = Field(default=None, max_length=3000)
    activities: list[Annotated[str, Field(max_length=500)]] | None = Field(default=None, max_length=20)


@router.put("/interventions/{rec_id}")
def review(rec_id: int, payload: ReviewIn, request: Request, db: DB, user: Intervener) -> dict[str, Any]:
    rec = db.get(InterventionRecommendation, rec_id)
    if rec is None:
        raise not_found("Recommendation")
    if rec.class_id is None:
        raise forbidden()
    get_class(db, user, rec.class_id, write=True)
    review_recommendation(rec, payload.status, payload.teacher_notes, user, payload.recommendation, payload.activities)
    audit(db, user, "interventions.reviewed", "intervention", rec.id, {"status": payload.status}, request)
    db.commit()
    return recommendation_out(rec)


class ManualRecIn(BaseModel):
    class_id: int
    student_id: int | None = None
    competency_id: int | None = None
    rec_type: str = Field(pattern="^(remediation|reinforcement|enrichment)$")
    recommendation: str = Field(min_length=3, max_length=3000)
    evidence: str = Field(default="Teacher observation", max_length=3000)
    activities: list[Annotated[str, Field(max_length=500)]] = Field(default_factory=list, max_length=20)


@router.post("/interventions", status_code=status.HTTP_201_CREATED)
def create_manual(payload: ManualRecIn, request: Request, db: DB, user: Intervener) -> dict[str, Any]:
    cls = get_class(db, user, payload.class_id, write=True)
    if payload.student_id:
        from app.models import Enrollment

        enrolled = db.scalar(select(Enrollment.id).where(Enrollment.class_id == cls.id,
                                                         Enrollment.student_id == payload.student_id))
        if not enrolled:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The learner is not enrolled in this class.")
    rec = InterventionRecommendation(
        school_id=cls.school_id, class_id=cls.id, student_id=payload.student_id, competency_id=payload.competency_id,
        rec_type=payload.rec_type, evidence=payload.evidence, recommendation=payload.recommendation,
        activities=payload.activities, status="approved", generated_by="teacher", created_by_id=user.id,
        reviewed_by_id=user.id,
    )
    from datetime import datetime, timezone

    rec.reviewed_at = datetime.now(timezone.utc)
    db.add(rec)
    db.flush()
    audit(db, user, "interventions.created", "intervention", rec.id, None, request)
    db.commit()
    return recommendation_out(rec)


# ---------- system-wide (admin) ----------
@router.get("/system")
def system_stats(db: DB, user: ActiveUser) -> dict[str, Any]:
    if not is_sysadmin(user):
        raise forbidden()
    from app.models import School

    per_school = db.execute(
        select(School.id, School.name,
               select(func.count(Student.id)).where(Student.school_id == School.id, Student.is_archived.is_(False))
               .scalar_subquery(),
               select(func.count(Assessment.id)).where(Assessment.school_id == School.id).scalar_subquery(),
               select(func.avg(GradingResult.percentage)).join(ExaminationAttempt)
               .join(Assessment, Assessment.id == ExaminationAttempt.assessment_id)
               .where(Assessment.school_id == School.id, GradingResult.is_final.is_(True)).scalar_subquery())
    ).all()
    by_subject = db.execute(
        select(Subject.name, func.avg(GradingResult.percentage), func.count(GradingResult.id))
        .join(ExaminationAttempt, ExaminationAttempt.id == GradingResult.attempt_id)
        .join(Assessment, Assessment.id == ExaminationAttempt.assessment_id)
        .join(Subject, Subject.id == Assessment.subject_id)
        .where(GradingResult.is_final.is_(True)).group_by(Subject.name)
    ).all()
    return {
        "schools": [{"school_id": sid, "name": name, "learners": learners, "assessments": assessments,
                     "average": round(float(avg), 2) if avg is not None else None}
                    for sid, name, learners, assessments, avg in per_school],
        "by_subject": [{"subject": s, "average": round(float(a), 2), "results": n} for s, a, n in by_subject],
    }
