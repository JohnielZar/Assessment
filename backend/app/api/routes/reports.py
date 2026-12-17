"""Downloadable reports in PDF, Excel and CSV, plus a JSON preview for the print-friendly view."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.api.deps import DB, forbidden, is_school_admin, is_sysadmin, not_found, require_permission
from app.models import School, User
from app.services import reports as R
from app.services.access import can_view_learner_results, get_assessment, get_blueprint, get_class, get_student
from app.services.audit import audit

router = APIRouter(prefix="/reports", tags=["Reports"])
Reporter = Annotated[User, Depends(require_permission("reports.generate", "reports.school", any_of=True))]

REPORT_TYPES: list[dict[str, Any]] = [
    {"code": "exam_results", "name": "Examination results", "target": "assessment",
     "description": "Scores, percentages and remarks of every learner assigned to an examination."},
    {"code": "item_analysis", "name": "Item analysis", "target": "assessment",
     "description": "Difficulty and discrimination indices, distractor analysis and test statistics."},
    {"code": "assessment_summary", "name": "Assessment summary", "target": "assessment",
     "description": "Item types, cognitive levels, competency coverage and item list."},
    {"code": "tos", "name": "Table of specifications", "target": "blueprint",
     "description": "Competency-by-cognitive-level distribution of items."},
    {"code": "class_performance", "name": "Class performance", "target": "class",
     "description": "Assessment completion, mean percentage scores and learner averages."},
    {"code": "competency_mastery", "name": "Competency mastery", "target": "class",
     "description": "Class mastery of each learning competency."},
    {"code": "interventions", "name": "Intervention recommendations", "target": "class",
     "description": "Remediation, reinforcement and enrichment recommendations with evidence."},
    {"code": "learner", "name": "Individual learner performance", "target": "student",
     "description": "One learner's assessment history, competency mastery and recommendations."},
    {"code": "school_summary", "name": "Consolidated school report", "target": "school",
     "description": "School-level summary across classes (school administrators)."},
]
_TARGET = {r["code"]: r["target"] for r in REPORT_TYPES}


@router.get("/types")
def types(user: Reporter) -> list[dict[str, Any]]:
    return [r for r in REPORT_TYPES if r["code"] != "school_summary" or is_sysadmin(user) or is_school_admin(user)]


def build(db, user: User, report: str, target_id: int) -> R.Report:  # noqa: ANN001
    target = _TARGET.get(report)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown report type.")
    if target == "assessment":
        a = get_assessment(db, user, target_id)
        return {"exam_results": R.exam_results, "item_analysis": R.item_analysis_report,
                "assessment_summary": R.assessment_summary}[report](db, user, a)
    if target == "blueprint":
        return R.tos_report(db, user, get_blueprint(db, user, target_id))
    if target == "class":
        cls = get_class(db, user, target_id)
        return {"class_performance": R.class_performance, "competency_mastery": R.competency_mastery,
                "interventions": R.interventions_report}[report](db, user, cls)
    if target == "student":
        student = get_student(db, user, target_id)
        if not can_view_learner_results(db, user, student):
            raise forbidden()
        teacher = None if (is_sysadmin(user) or is_school_admin(user)) else user
        return R.learner_report(db, user, student, teacher)
    # school
    if not (is_sysadmin(user) or is_school_admin(user)):
        raise forbidden()
    if is_school_admin(user) and target_id != user.school_id:
        raise forbidden()
    school = db.get(School, target_id)
    if school is None:
        raise not_found("School")
    return R.school_summary(db, user, school)


@router.get("/{report}/{target_id}")
def generate(report: str, target_id: int, request: Request, db: DB, user: Reporter,
             fmt: Annotated[str, Query(alias="format", pattern="^(pdf|xlsx|csv|json)$")] = "json") -> Any:
    rep = build(db, user, report, target_id)
    if fmt == "json":
        return rep.as_dict()
    content = R.render(rep, fmt)
    audit(db, user, "reports.generated", report, target_id, {"format": fmt}, request)
    db.commit()
    return Response(content, media_type=R.MIME[fmt],
                    headers={"Content-Disposition": f'attachment; filename="{R.filename(rep, fmt)}"',
                             "Cache-Control": "no-store"})
