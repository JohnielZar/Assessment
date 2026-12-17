"""AI-powered assessment generator and teaching assistant endpoints."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import DB, require_permission
from app.api.routes.questions import OptionIn, QuestionIn, create_question
from app.core.config import settings
from app.core.rate_limit import enforce
from app.models import Assessment, AssessmentQuestion, User
from app.services.access import get_blueprint
from app.services.ai.assistant import TASKS, AssistantRequest, contextual_prompts, run_task
from app.services.ai.generator import GenerateRequest, RegenerateRequest, generate_assessment, regenerate_item
from app.services.ai.providers import configured_provider_name, get_provider
from app.services.audit import audit
from app.services.questions import OPTION_TYPES, validate_question

router = APIRouter(prefix="/ai", tags=["AI generation and assistant"])
AIUser = Annotated[User, Depends(require_permission("ai.use"))]


@router.get("/status")
def status_for_teacher(db: DB, user: AIUser) -> dict[str, Any]:
    name = configured_provider_name(db)
    live = get_provider(db, name) is not None if name != "template" else False
    return {
        "provider": name if live else "template", "configured_provider": name, "ai_available": live,
        "message": (f"Using {name} for generation." if live else
                    "No AI provider is configured. The built-in template engine is used: complete items for "
                    "mathematics and for reference material you provide, rubric-based open-ended items for any "
                    "competency, and clearly marked scaffolds otherwise."),
    }


@router.post("/generate")
def generate(payload: GenerateRequest, request: Request, db: DB, user: AIUser) -> dict[str, Any]:
    enforce(request, "ai", settings.rate_limit_ai_per_minute, identity=str(user.id))
    if payload.blueprint_id:
        get_blueprint(db, user, payload.blueprint_id)
    result = generate_assessment(db, user, payload)
    audit(db, user, "ai.generate", "assessment_draft", None,
          {"items": len(result["items"]), "provider": result["provider"], "title": payload.title}, request)
    db.commit()
    return result


@router.post("/regenerate")
def regenerate(payload: RegenerateRequest, request: Request, db: DB, user: AIUser) -> dict[str, Any]:
    enforce(request, "ai", settings.rate_limit_ai_per_minute, identity=str(user.id))
    try:
        item = regenerate_item(db, user, payload)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    db.commit()
    return item


class GeneratedItemIn(BaseModel):
    question_type: str
    stem: str = Field(min_length=5, max_length=10000)
    options: list[OptionIn] = Field(default_factory=list)
    answer_key: dict[str, Any] = Field(default_factory=dict)
    explanation: str = Field(default="", max_length=10000)
    learning_objective: str = Field(default="", max_length=2000)
    difficulty: str = "moderate"
    cognitive_level: str = "remember"
    competency_id: int | None = None
    points: float = Field(default=1, gt=0, le=100)
    source: str = "template"
    provider: str | None = None
    tags: list[str] = Field(default_factory=list)


class AssessmentDraftIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    assessment_type: str = "quiz"
    instructions: str = Field(default="", max_length=5000)
    duration_minutes: int | None = Field(default=None, ge=1, le=600)
    passing_percentage: float = Field(default=75, ge=0, le=100)
    blueprint_id: int | None = None


class SaveIn(BaseModel):
    items: list[GeneratedItemIn] = Field(min_length=1, max_length=100)
    subject_id: int | None = None
    grade_level_id: int | None = None
    quarter: int | None = Field(default=None, ge=1, le=4)
    language: str = "English"
    visibility: str = Field(default="private", pattern="^(private|school)$")
    create_assessment: bool = False
    assessment: AssessmentDraftIn | None = None


@router.post("/save", status_code=201)
def save_generated(payload: SaveIn, request: Request, db: DB,
                   user: User = Depends(require_permission("ai.use", "questions.manage"))) -> dict[str, Any]:
    """Save teacher-approved generated items to the question bank (and optionally as a draft assessment)."""
    errors = []
    payloads: list[QuestionIn] = []
    for i, item in enumerate(payload.items, 1):
        data = item.model_dump()
        data["options"] = [o.model_dump() for o in item.options] if item.question_type in OPTION_TYPES else []
        problems = validate_question(data)
        if problems:
            errors.append({"item": i, "errors": problems})
            continue
        payloads.append(QuestionIn(
            question_type=item.question_type, stem=item.stem,
            options=item.options if item.question_type in OPTION_TYPES else [],
            answer_key=item.answer_key, explanation=item.explanation, learning_objective=item.learning_objective,
            difficulty=item.difficulty, cognitive_level=item.cognitive_level, points=item.points,
            language=payload.language, subject_id=payload.subject_id, grade_level_id=payload.grade_level_id,
            quarter=payload.quarter, competency_id=item.competency_id, tags=item.tags + [item.source],
            visibility=payload.visibility, source="ai" if item.source == "ai" else "template",
            ai_provider=item.provider,
        ))
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            {"message": "Some items need changes before saving.", "items": errors})
    questions = [create_question(db, user, p) for p in payloads]
    assessment_id = None
    if payload.create_assessment:
        if payload.assessment is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Assessment details are required.")
        if payload.assessment.blueprint_id:
            get_blueprint(db, user, payload.assessment.blueprint_id)
        a = Assessment(owner_id=user.id, school_id=user.school_id, subject_id=payload.subject_id,
                       grade_level_id=payload.grade_level_id, quarter=payload.quarter, language=payload.language,
                       **payload.assessment.model_dump())
        a.items = [AssessmentQuestion(question_id=q.id, sort_order=i) for i, q in enumerate(questions)]
        db.add(a)
        db.flush()
        assessment_id = a.id
    audit(db, user, "ai.saved", "question", None,
          {"count": len(questions), "assessment_id": assessment_id}, request)
    db.commit()
    return {"question_ids": [q.id for q in questions], "assessment_id": assessment_id,
            "message": f"Saved {len(questions)} item(s) to your question bank."
                       + (" A draft assessment was created." if assessment_id else "")}


@router.get("/assistant/tasks")
def assistant_tasks(db: DB, user: AIUser, assessment_id: int | None = None, class_id: int | None = None):
    return {"tasks": [{"task": k, "label": v} for k, v in TASKS.items()],
            "suggestions": contextual_prompts(db, user, assessment_id, class_id)}


@router.post("/assistant")
def assistant(payload: AssistantRequest, request: Request, db: DB, user: AIUser) -> dict[str, Any]:
    enforce(request, "ai", settings.rate_limit_ai_per_minute, identity=str(user.id))
    try:
        result = run_task(db, user, payload)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    audit(db, user, "ai.assistant", "assistant", payload.task, {"used_ai": result.get("used_ai", False)}, request)
    db.commit()
    return result
