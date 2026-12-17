"""Role-specific dashboard data."""
from __future__ import annotations

import statistics
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import DB, ActiveUser, forbidden, is_school_admin, is_student, is_sysadmin, is_teacher
from app.models import (
    AIRequestLog,
    Assessment,
    AuditLog,
    Enrollment,
    ExaminationAttempt,
    GradingResult,
    InterventionRecommendation,
    Question,
    Role,
    School,
    SchoolClass,
    Section,
    Student,
    User,
    UserSession,
)
from app.services.analytics import class_analytics, mastery_label
from app.services.settings_service import get_setting

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _activity(db, user_filter) -> list[dict[str, Any]]:  # noqa: ANN001
    rows = db.scalars(select(AuditLog).where(user_filter).order_by(AuditLog.created_at.desc()).limit(12))
    return [{"id": r.id, "action": r.action, "entity_type": r.entity_type, "entity_id": r.entity_id,
             "user": r.user.full_name if r.user else None, "created_at": r.created_at.isoformat()} for r in rows]


def _schedule(assessments: list[Assessment]) -> dict[str, list[dict[str, Any]]]:
    now = _now()
    upcoming, active, completed = [], [], []
    for a in assessments:
        if a.status != "published":
            continue
        for asg in a.assignments:
            start, end = _aware(asg.available_from), _aware(asg.available_until)
            row = {"assessment_id": a.id, "title": a.title, "assignment_id": asg.id,
                   "target": asg.school_class.name if asg.school_class else (asg.student.full_name if asg.student else ""),
                   "available_from": start.isoformat() if start else None,
                   "available_until": end.isoformat() if end else None}
            if start and start > now:
                upcoming.append(row)
            elif end and end < now:
                completed.append(row)
            else:
                active.append(row)
    upcoming.sort(key=lambda r: r["available_from"] or "")
    completed.sort(key=lambda r: r["available_until"] or "", reverse=True)
    return {"upcoming": upcoming, "active": active, "completed": completed}


@router.get("/teacher")
def teacher_dashboard(db: DB, user: ActiveUser) -> dict[str, Any]:
    if not (is_teacher(user) or is_school_admin(user) or is_sysadmin(user)):
        raise forbidden()
    cfg = get_setting(db, "analytics")
    classes = list(db.scalars(select(SchoolClass).where(SchoolClass.teacher_id == user.id,
                                                        SchoolClass.is_archived.is_(False))))
    class_ids = [c.id for c in classes]
    learners = db.scalar(select(func.count(func.distinct(Enrollment.student_id))).where(
        Enrollment.class_id.in_(class_ids), Enrollment.status == "active")) if class_ids else 0
    assessments = list(db.scalars(select(Assessment).where(Assessment.owner_id == user.id,
                                                           Assessment.status != "archived")))
    aids = [a.id for a in assessments]
    sched = _schedule(assessments)
    in_progress = db.scalar(select(func.count(ExaminationAttempt.id)).where(
        ExaminationAttempt.assessment_id.in_(aids), ExaminationAttempt.status == "in_progress")) if aids else 0
    to_review = db.scalar(select(func.count(ExaminationAttempt.id)).where(
        ExaminationAttempt.assessment_id.in_(aids), ExaminationAttempt.status == "needs_review")) if aids else 0
    avg = db.scalar(select(func.avg(GradingResult.percentage)).join(ExaminationAttempt).where(
        ExaminationAttempt.assessment_id.in_(aids), GradingResult.is_final.is_(True))) if aids else None

    competency_rows: dict[int, dict[str, Any]] = {}
    support: list[dict[str, Any]] = []
    class_cards = []
    for cls in classes:
        data = class_analytics(db, cls)
        class_cards.append({"class_id": cls.id, "name": cls.name, "subject": cls.subject.name,
                            "section": cls.section.name, "grade_level": cls.section.grade_level.name,
                            "enrolled": data["summary"]["enrolled"], "average": data["summary"]["class_average"]})
        for c in data["competencies"]:
            row = competency_rows.setdefault(c["competency_id"], {**c, "values": []})
            row["values"].append(c["mean_percentage"])
        for lr in data["learners"]:
            if lr["needs_support"]:
                support.append({"student_id": lr["student_id"], "name": lr["name"], "class_id": cls.id,
                                "class_name": cls.name, "average": lr["average"],
                                "competencies": [g["description"] for g in lr["competency_gaps"]][:3]})
    competencies = []
    for row in competency_rows.values():
        mean = round(statistics.fmean(row.pop("values")), 1)
        competencies.append({"competency_id": row["competency_id"], "description": row["description"],
                             "code": row["code"], "mean_percentage": mean, "level": mastery_label(mean, cfg)})
    competencies.sort(key=lambda c: c["mean_percentage"])
    pending_recs = db.scalar(select(func.count(InterventionRecommendation.id)).where(
        InterventionRecommendation.class_id.in_(class_ids),
        InterventionRecommendation.status == "pending_review")) if class_ids else 0
    return {
        "stats": {
            "learners": learners or 0, "classes": len(classes),
            "sections": len({c.section_id for c in classes}),
            "assessments": len(assessments),
            "drafts": sum(1 for a in assessments if a.status == "draft"),
            "active_exams": len({r["assessment_id"] for r in sched["active"]}),
            "upcoming_exams": len({r["assessment_id"] for r in sched["upcoming"]}),
            "completed_exams": len({r["assessment_id"] for r in sched["completed"]}),
            "learners_in_exam_now": in_progress or 0,
            "attempts_to_review": to_review or 0,
            "average_performance": round(float(avg), 2) if avg is not None else None,
            "learners_needing_support": len({s["student_id"] for s in support}),
            "questions": db.scalar(select(func.count(Question.id)).where(Question.owner_id == user.id,
                                                                         Question.is_archived.is_(False))) or 0,
            "pending_recommendations": pending_recs or 0,
        },
        "classes": class_cards,
        "competency_mastery": competencies[:12],
        "learners_needing_support": support[:15],
        "upcoming_schedule": sched["upcoming"][:10],
        "active_exams": sched["active"][:10],
        "recent_activity": _activity(db, AuditLog.user_id == user.id),
        "criteria": cfg,
    }


@router.get("/school")
def school_dashboard(db: DB, user: ActiveUser, school_id: int | None = None) -> dict[str, Any]:
    if is_school_admin(user):
        sid = user.school_id
    elif is_sysadmin(user):
        sid = school_id or user.school_id
    else:
        raise forbidden()
    school = db.get(School, sid) if sid else None
    if school is None:
        return {"school": None, "stats": {}, "teachers": [], "recent_activity": []}
    teacher_role = db.scalar(select(Role.id).where(Role.code == "teacher"))
    teachers = list(db.scalars(select(User).where(User.school_id == sid, User.role_id == teacher_role)))
    classes = list(db.scalars(select(SchoolClass).where(SchoolClass.school_id == sid, SchoolClass.is_archived.is_(False))))
    assessments = list(db.scalars(select(Assessment).where(Assessment.school_id == sid, Assessment.status != "archived")))
    aids = [a.id for a in assessments]
    sched = _schedule(assessments)
    avg = db.scalar(select(func.avg(GradingResult.percentage)).join(ExaminationAttempt).where(
        ExaminationAttempt.assessment_id.in_(aids), GradingResult.is_final.is_(True))) if aids else None
    teacher_rows = []
    for t in teachers:
        t_aids = [a.id for a in assessments if a.owner_id == t.id]
        teacher_rows.append({
            "id": t.id, "name": t.full_name, "is_active": t.is_active,
            "classes": sum(1 for c in classes if c.teacher_id == t.id),
            "assessments": len(t_aids),
            "published": sum(1 for a in assessments if a.owner_id == t.id and a.status == "published"),
            "to_review": db.scalar(select(func.count(ExaminationAttempt.id)).where(
                ExaminationAttempt.assessment_id.in_(t_aids), ExaminationAttempt.status == "needs_review")) if t_aids else 0,
            "last_login": t.last_login_at.isoformat() if t.last_login_at else None,
        })
    school_users = select(User.id).where(User.school_id == sid)
    return {
        "school": {"id": school.id, "name": school.name, "school_code": school.school_code,
                   "division": school.division, "region": school.region},
        "stats": {
            "teachers": len(teachers), "active_teachers": sum(1 for t in teachers if t.is_active),
            "learners": db.scalar(select(func.count(Student.id)).where(Student.school_id == sid,
                                                                       Student.is_archived.is_(False))) or 0,
            "sections": db.scalar(select(func.count(Section.id)).where(Section.school_id == sid,
                                                                       Section.is_archived.is_(False))) or 0,
            "classes": len(classes), "assessments": len(assessments),
            "published": sum(1 for a in assessments if a.status == "published"),
            "active_exams": len({r["assessment_id"] for r in sched["active"]}),
            "upcoming_exams": len({r["assessment_id"] for r in sched["upcoming"]}),
            "average_performance": round(float(avg), 2) if avg is not None else None,
        },
        "teachers": teacher_rows,
        "upcoming_schedule": sched["upcoming"][:10],
        "recent_activity": _activity(db, AuditLog.user_id.in_(school_users)),
    }


@router.get("/admin")
def admin_dashboard(db: DB, user: ActiveUser) -> dict[str, Any]:
    if not is_sysadmin(user):
        raise forbidden()
    now = _now()
    by_role = dict(db.execute(select(Role.name, func.count(User.id)).join(User, User.role_id == Role.id)
                              .group_by(Role.name)).all())
    day_ago = now - timedelta(days=1)
    week_ago = now - timedelta(days=7)
    return {
        "stats": {
            "schools": db.scalar(select(func.count(School.id))) or 0,
            "users": db.scalar(select(func.count(User.id))) or 0,
            "active_users": db.scalar(select(func.count(User.id)).where(User.is_active.is_(True))) or 0,
            "learners": db.scalar(select(func.count(Student.id)).where(Student.is_archived.is_(False))) or 0,
            "classes": db.scalar(select(func.count(SchoolClass.id)).where(SchoolClass.is_archived.is_(False))) or 0,
            "assessments": db.scalar(select(func.count(Assessment.id))) or 0,
            "questions": db.scalar(select(func.count(Question.id)).where(Question.is_archived.is_(False))) or 0,
            "attempts": db.scalar(select(func.count(ExaminationAttempt.id))) or 0,
            "active_sessions": db.scalar(select(func.count(UserSession.id)).where(
                UserSession.revoked_at.is_(None), UserSession.expires_at > now)) or 0,
            "logins_24h": db.scalar(select(func.count(AuditLog.id)).where(
                AuditLog.action == "auth.login", AuditLog.created_at >= day_ago)) or 0,
            "failed_logins_24h": db.scalar(select(func.count(AuditLog.id)).where(
                AuditLog.action == "auth.login_failed", AuditLog.created_at >= day_ago)) or 0,
            "ai_requests_7d": db.scalar(select(func.count(AIRequestLog.id)).where(
                AIRequestLog.created_at >= week_ago)) or 0,
        },
        "users_by_role": [{"role": k, "count": v} for k, v in by_role.items()],
        "recent_activity": _activity(db, AuditLog.id.isnot(None)),
    }


@router.get("")
def my_dashboard(db: DB, user: ActiveUser) -> dict[str, str]:
    """Tell the frontend which dashboard to load for the current role."""
    if is_sysadmin(user):
        return {"dashboard": "admin"}
    if is_school_admin(user):
        return {"dashboard": "school"}
    if is_student(user):
        return {"dashboard": "student"}
    return {"dashboard": "teacher"}

