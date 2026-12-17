"""Table of Specifications (TOS) generator."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select

from app.api.deps import DB, is_sysadmin, not_found, require_permission
from app.models import Assessment, AssessmentBlueprint, LearningCompetency, TosEntry, User
from app.schemas.common import ORM, Message
from app.services.access import get_blueprint
from app.services.audit import audit
from app.services.tos import DEFAULT_COGNITIVE_WEIGHTS, LEVELS, compute_tos, summarize, validate_tos

router = APIRouter(prefix="/tos", tags=["Table of Specifications"])
Manage = Annotated[User, Depends(require_permission("tos.manage"))]


class EntryIn(BaseModel):
    competency_id: int | None = None
    competency_text: str = Field(default="", max_length=2000)
    instructional_hours: float = Field(default=0, ge=0, le=1000)
    weight_percent: float | None = Field(default=None, ge=0, le=100)
    total_items: int | None = Field(default=None, ge=0, le=500)
    remember: int = Field(default=0, ge=0)
    understand: int = Field(default=0, ge=0)
    apply: int = Field(default=0, ge=0)
    analyze: int = Field(default=0, ge=0)
    evaluate: int = Field(default=0, ge=0)
    create: int = Field(default=0, ge=0)
    item_placement: str | None = Field(default=None, max_length=200)


class ComputeIn(BaseModel):
    entries: list[EntryIn] = Field(min_length=1, max_length=50)
    total_items: int = Field(gt=0, le=500)
    cognitive_weights: dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_COGNITIVE_WEIGHTS))
    mode: str = Field(default="hours", pattern="^(hours|manual)$")


class BlueprintIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    subject_id: int | None = None
    grade_level_id: int | None = None
    quarter: int | None = Field(default=None, ge=1, le=4)
    school_year: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{4}$")] | None = None
    total_items: int = Field(gt=0, le=500)
    cognitive_weights: dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_COGNITIVE_WEIGHTS))
    notes: str = Field(default="", max_length=4000)
    entries: list[EntryIn] = Field(min_length=1, max_length=50)


class BlueprintOut(ORM):
    id: int
    title: str
    subject_id: int | None
    subject: str | None
    grade_level_id: int | None
    grade_level: str | None
    quarter: int | None
    school_year: str | None
    total_items: int
    total_hours: float
    cognitive_weights: dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_COGNITIVE_WEIGHTS))
    notes: str
    entries: list[dict[str, Any]]
    level_totals: dict[str, int]
    errors: list[str]
    linked_assessments: int = 0
    owner_id: int
    created_at: datetime
    updated_at: datetime


def _resolve_texts(db, user: User, entries: list[EntryIn]) -> list[dict[str, Any]]:
    out = []
    for e in entries:
        data = e.model_dump()
        if e.competency_id:
            comp = db.get(LearningCompetency, e.competency_id)
            if comp is None or (comp.school_id not in (None, user.school_id) and not is_sysadmin(user)):
                raise not_found("Competency")
            if not data["competency_text"].strip():
                data["competency_text"] = comp.description
        out.append(data)
    return out


def blueprint_out(db, bp: AssessmentBlueprint) -> BlueprintOut:
    entries = [{
        "id": e.id, "competency_id": e.competency_id, "competency_text": e.competency_text,
        "instructional_hours": e.instructional_hours, "weight_percent": e.weight_percent, "total_items": e.total_items,
        **{lvl: getattr(e, lvl) for lvl in LEVELS}, "item_placement": e.item_placement, "sort_order": e.sort_order,
    } for e in bp.entries]
    data = {"entries": entries, "total_items": bp.total_items, "cognitive_weights": bp.cognitive_weights}
    return BlueprintOut(
        id=bp.id, title=bp.title, subject_id=bp.subject_id, subject=bp.subject.name if bp.subject else None,
        grade_level_id=bp.grade_level_id, grade_level=bp.grade_level.name if bp.grade_level else None,
        quarter=bp.quarter, school_year=bp.school_year, total_items=bp.total_items,
        total_hours=sum(e.instructional_hours for e in bp.entries), cognitive_weights=bp.cognitive_weights,
        notes=bp.notes, entries=entries, level_totals=summarize(entries), errors=validate_tos(data),
        linked_assessments=db.scalar(select(func.count(Assessment.id)).where(Assessment.blueprint_id == bp.id)) or 0,
        owner_id=bp.owner_id, created_at=bp.created_at, updated_at=bp.updated_at,
    )


@router.post("/compute")
def compute(payload: ComputeIn, db: DB, user: Manage) -> dict[str, Any]:
    """Stateless calculation used by the TOS editor before saving."""
    entries = _resolve_texts(db, user, payload.entries)
    if payload.mode == "hours" and sum(e["instructional_hours"] for e in entries) <= 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter instructional time for at least one competency.")
    return compute_tos(entries, payload.total_items, payload.cognitive_weights, payload.mode)


@router.post("/validate")
def validate(payload: BlueprintIn, user: Manage) -> dict[str, Any]:
    data = {"entries": [e.model_dump() for e in payload.entries], "total_items": payload.total_items,
            "cognitive_weights": payload.cognitive_weights}
    return {"errors": validate_tos(data), "level_totals": summarize(data["entries"])}


def _apply(db, user: User, bp: AssessmentBlueprint, payload: BlueprintIn) -> None:
    entries = _resolve_texts(db, user, payload.entries)
    data = {"entries": entries, "total_items": payload.total_items, "cognitive_weights": payload.cognitive_weights}
    errors = validate_tos(data)
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(errors))
    for k, v in payload.model_dump(exclude={"entries"}).items():
        setattr(bp, k, v)
    bp.entries = [TosEntry(
        competency_id=e["competency_id"], competency_text=e["competency_text"].strip(),
        instructional_hours=e["instructional_hours"], weight_percent=e["weight_percent"] or 0,
        total_items=e["total_items"] or 0, item_placement=e.get("item_placement"), sort_order=i,
        **{lvl: e[lvl] for lvl in LEVELS},
    ) for i, e in enumerate(entries)]


@router.get("", response_model=list[BlueprintOut])
def list_blueprints(db: DB, user: Manage):
    q = select(AssessmentBlueprint)
    if user.role_code == "school_admin":
        q = q.where((AssessmentBlueprint.owner_id == user.id) | (AssessmentBlueprint.school_id == user.school_id))
    elif not is_sysadmin(user):
        q = q.where(AssessmentBlueprint.owner_id == user.id)
    return [blueprint_out(db, bp) for bp in db.scalars(q.order_by(AssessmentBlueprint.updated_at.desc()))]


@router.post("", response_model=BlueprintOut, status_code=201)
def create_blueprint(payload: BlueprintIn, request: Request, db: DB, user: Manage):
    bp = AssessmentBlueprint(owner_id=user.id, school_id=user.school_id)
    _apply(db, user, bp, payload)
    db.add(bp)
    db.flush()
    audit(db, user, "tos.created", "tos", bp.id, {"title": bp.title, "items": bp.total_items}, request)
    db.commit()
    return blueprint_out(db, bp)


@router.get("/{bp_id}", response_model=BlueprintOut)
def get_one(bp_id: int, db: DB, user: Manage):
    return blueprint_out(db, get_blueprint(db, user, bp_id))


@router.put("/{bp_id}", response_model=BlueprintOut)
def update_blueprint(bp_id: int, payload: BlueprintIn, request: Request, db: DB, user: Manage):
    bp = get_blueprint(db, user, bp_id, write=True)
    _apply(db, user, bp, payload)
    audit(db, user, "tos.updated", "tos", bp.id, None, request)
    db.commit()
    db.refresh(bp)
    return blueprint_out(db, bp)


@router.delete("/{bp_id}", response_model=Message)
def delete_blueprint(bp_id: int, request: Request, db: DB, user: Manage):
    bp = get_blueprint(db, user, bp_id, write=True)
    db.delete(bp)
    audit(db, user, "tos.deleted", "tos", bp_id, None, request)
    db.commit()
    return Message(message="Table of specifications deleted.")


@router.get("/{bp_id}/coverage")
def coverage(bp_id: int, assessment_id: int, db: DB, user: Manage) -> dict[str, Any]:
    """Compare a TOS plan with the actual items of an assessment (by competency and cognitive level)."""
    from app.services.access import get_assessment

    bp = get_blueprint(db, user, bp_id)
    a = get_assessment(db, user, assessment_id)
    actual: dict[tuple[int | None, str], int] = {}
    for item in a.items:
        k = (item.question.competency_id, item.question.cognitive_level)
        actual[k] = actual.get(k, 0) + 1
    rows = []
    for e in bp.entries:
        rows.append({"competency_text": e.competency_text, "competency_id": e.competency_id,
                     "planned": {lvl: getattr(e, lvl) for lvl in LEVELS},
                     "actual": {lvl: actual.get((e.competency_id, lvl), 0) for lvl in LEVELS}})
    return {"blueprint_id": bp.id, "assessment_id": a.id, "rows": rows,
            "planned_total": bp.total_items, "actual_total": len(a.items)}
