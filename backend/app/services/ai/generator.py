"""AI-assisted assessment generation with a template fallback.

Generation is stateless: items are returned to the teacher for review, editing, regeneration,
approval or rejection. Nothing enters the question bank until the teacher saves approved items.
Only teacher-supplied curriculum content is sent to an AI provider — never learner data.
"""
from __future__ import annotations

import json
import random
import time
import uuid
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AssessmentBlueprint,
    GradeLevel,
    LearningCompetency,
    Question,
    ReferenceMaterial,
    Subject,
    User,
)
from app.models.assessment import COGNITIVE_LEVELS, QUESTION_TYPES
from app.services.ai.providers import AIProviderError, get_provider, log_request, parse_json
from app.services.ai.templates import Spec, TemplateContext, generate_item, make_rubric
from app.services.questions import OPEN_TYPES, OPTION_TYPES, TYPE_LABELS, is_duplicate, validate_question
from app.services.tos import LEVELS

TYPE_COMPLEXITY = ["true_false", "identification", "fill_blank", "multiple_choice", "matching", "enumeration",
                   "short_answer", "situational", "problem_solving", "hots", "essay"]
TYPE_WEIGHT = {"short_answer": 2, "problem_solving": 3, "situational": 2, "hots": 3, "essay": 5}
MAX_REFERENCE_CHARS = 12000


class GenerateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    assessment_type: str = Field(default="quiz", max_length=30)
    subject_id: int | None = None
    grade_level_id: int | None = None
    quarter: int | None = Field(default=None, ge=1, le=4)
    competency_ids: list[int] = Field(default_factory=list, max_length=30)
    competency_text: str | None = Field(default=None, max_length=4000)
    type_counts: dict[str, int]
    difficulty: dict[str, float] = Field(default_factory=lambda: {"easy": 30, "moderate": 50, "difficult": 20})
    language: str = Field(default="English", max_length=30)
    duration_minutes: int | None = Field(default=None, ge=1, le=600)
    total_points: float | None = Field(default=None, gt=0, le=1000)
    reference_text: str | None = Field(default=None, max_length=50000)
    reference_material_ids: list[int] = Field(default_factory=list, max_length=10)
    blueprint_id: int | None = None
    provider: str | None = Field(default=None, description="Force 'template' to skip AI providers")
    seed: int | None = None

    @field_validator("type_counts")
    @classmethod
    def _types(cls, v: dict[str, int]) -> dict[str, int]:
        cleaned = {k: int(n) for k, n in v.items() if int(n) > 0}
        unknown = [k for k in cleaned if k not in QUESTION_TYPES]
        if unknown:
            raise ValueError(f"Unsupported question formats: {', '.join(unknown)}")
        total = sum(cleaned.values())
        if total < 1 or total > 100:
            raise ValueError("Request between 1 and 100 questions.")
        return cleaned

    @field_validator("difficulty")
    @classmethod
    def _difficulty(cls, v: dict[str, float]) -> dict[str, float]:
        d = {k: float(v.get(k, 0)) for k in ("easy", "moderate", "difficult")}
        if any(x < 0 for x in d.values()) or abs(sum(d.values()) - 100) > 0.5:
            raise ValueError("Difficulty distribution must add up to 100%.")
        return d

    @model_validator(mode="after")
    def _competency_present(self) -> GenerateRequest:
        return self

    @property
    def num_questions(self) -> int:
        return sum(self.type_counts.values())


class ItemSpecIn(BaseModel):
    question_type: str
    difficulty: str = "moderate"
    cognitive_level: str = "remember"
    competency_id: int | None = None
    competency_text: str = ""
    points: float = Field(default=1, gt=0)


class RegenerateRequest(BaseModel):
    spec: ItemSpecIn
    subject_id: int | None = None
    grade_level_id: int | None = None
    language: str = "English"
    reference_text: str | None = Field(default=None, max_length=50000)
    reference_material_ids: list[int] = Field(default_factory=list)
    existing_stems: list[str] = Field(default_factory=list, max_length=200)
    provider: str | None = None
    seed: int | None = None


def _bloom_for(qtype: str, difficulty: str) -> str:
    if qtype == "essay":
        return {"easy": "understand", "moderate": "evaluate", "difficult": "create"}[difficulty]
    if qtype == "hots":
        return {"easy": "analyze", "moderate": "evaluate", "difficult": "evaluate"}[difficulty]
    if qtype in ("situational", "problem_solving"):
        return {"easy": "apply", "moderate": "apply", "difficult": "analyze"}[difficulty]
    if qtype == "short_answer":
        return {"easy": "understand", "moderate": "understand", "difficult": "analyze"}[difficulty]
    return {"easy": "remember", "moderate": "understand", "difficult": "apply"}[difficulty]


def _difficulty_for_level(level: str) -> str:
    return "easy" if level == "remember" else "moderate" if level in ("understand", "apply") else "difficult"


def allocate_points(types: list[str], total_points: float | None) -> list[float]:
    weights = [TYPE_WEIGHT.get(t, 1) for t in types]
    if not total_points:
        return [float(w) for w in weights]
    s = sum(weights)
    raw = [total_points * w / s for w in weights]
    pts = [max(0.5, round(r * 2) / 2) for r in raw]
    diff = round((total_points - sum(pts)) * 2) / 2
    i = 0
    while abs(diff) >= 0.5 and i < 10000:
        idx = i % len(pts)
        step = 0.5 if diff > 0 else -0.5
        if pts[idx] + step >= 0.5:
            pts[idx] += step
            diff -= step
        i += 1
    return pts


def build_specs(req: GenerateRequest, competencies: list[tuple[int | None, str]],
                blueprint: AssessmentBlueprint | None, rng: random.Random) -> list[Spec]:
    from app.services.tos import largest_remainder

    n = req.num_questions
    type_list: list[str] = [t for t, c in req.type_counts.items() for _ in range(c)]
    diffs = largest_remainder(n, [req.difficulty["easy"], req.difficulty["moderate"], req.difficulty["difficult"]])
    diff_pool = ["easy"] * diffs[0] + ["moderate"] * diffs[1] + ["difficult"] * diffs[2]

    specs: list[Spec] = []
    if blueprint and blueprint.entries:
        # TOS-driven: one spec per planned item (competency x cognitive level), scaled to n if needed
        planned: list[tuple[int | None, str, str]] = []
        for e in blueprint.entries:
            for lvl in LEVELS:
                planned += [(e.competency_id, e.competency_text, lvl)] * int(getattr(e, lvl) or 0)
        if len(planned) != n and planned:
            idx = [round(i * len(planned) / n) for i in range(n)]
            planned = [planned[min(i, len(planned) - 1)] for i in idx]
        planned.sort(key=lambda p: LEVELS.index(p[2]))
        type_sorted = sorted(type_list, key=TYPE_COMPLEXITY.index)
        diff_sorted = sorted(diff_pool, key=["easy", "moderate", "difficult"].index)
        for (cid, ctext, lvl), qtype, diff in zip(planned, type_sorted, diff_sorted):
            specs.append(Spec(qtype, diff, lvl, cid, ctext))
    else:
        comps = competencies or [(None, "")]
        rng.shuffle(diff_pool)
        k = 0
        for qtype in req.type_counts:
            group = [d for d in diff_pool[k : k + req.type_counts[qtype]]]
            k += req.type_counts[qtype]
            for d in sorted(group, key=["easy", "moderate", "difficult"].index):
                cid, ctext = comps[len(specs) % len(comps)]
                specs.append(Spec(qtype, d, _bloom_for(qtype, d), cid, ctext))
    # keep items grouped by format in the order the teacher listed them
    order = list(req.type_counts.keys())
    specs.sort(key=lambda s: order.index(s.question_type) if s.question_type in order else 99)
    for spec, pts in zip(specs, allocate_points([s.question_type for s in specs], req.total_points)):
        spec.points = pts
    return specs


def _load_context(db: Session, user: User, subject_id: int | None, grade_level_id: int | None,
                  reference_text: str | None, material_ids: list[int]) -> tuple[str, str, str]:
    subject = db.get(Subject, subject_id) if subject_id else None
    grade = db.get(GradeLevel, grade_level_id) if grade_level_id else None
    texts = [reference_text or ""]
    if material_ids:
        mats = db.scalars(select(ReferenceMaterial).where(ReferenceMaterial.id.in_(material_ids)))
        for m in mats:
            if m.owner_id == user.id or (m.school_id and m.school_id == user.school_id):
                texts.append(m.text_content)
    return (subject.name if subject else "", grade.name if grade else "", "\n".join(t for t in texts if t).strip())


def _load_competencies(db: Session, user: User, req: GenerateRequest) -> list[tuple[int | None, str]]:
    comps: list[tuple[int | None, str]] = []
    if req.competency_ids:
        rows = db.scalars(select(LearningCompetency).where(LearningCompetency.id.in_(req.competency_ids)))
        for c in rows:
            if c.school_id is None or c.school_id == user.school_id:
                comps.append((c.id, c.description))
    for line in (req.competency_text or "").splitlines():
        if line.strip():
            comps.append((None, line.strip()))
    return comps


def _existing_stems(db: Session, user: User, subject_id: int | None) -> list[str]:
    q = select(Question.stem).where(Question.owner_id == user.id, Question.is_archived.is_(False))
    if subject_id:
        q = q.where(Question.subject_id == subject_id)
    return list(db.scalars(q.limit(500)))


SYSTEM_PROMPT = (
    "You are an experienced assessment designer who supports Philippine Department of Education (DepEd) K to 12 "
    "teachers. You write clear, unambiguous, curriculum-aligned test items with accurate answer keys. You never claim "
    "that items or competencies are officially validated or endorsed by DepEd; teachers review all items. "
    "Respond with valid JSON only."
)

FORMAT_RULES = """Format rules (answer_key shapes):
- multiple_choice: exactly 4 options, exactly one with "is_correct": true; distractors must be plausible and based on
  common misconceptions; never use "all of the above" or "none of the above". answer_key: {}
- true_false: answer_key {"value": true or false}; statement must be clearly true or clearly false.
- identification: answer_key {"acceptable": ["answer", "accepted variant"]}
- fill_blank: mark each blank in the stem with "____"; answer_key {"blanks": [["answer", "variant"], ...]} (one list per blank)
- matching: answer_key {"pairs": [{"left": "...", "right": "..."}, ...] (4-6 pairs), "extra_choices": ["one extra right-side choice"]}
- enumeration: answer_key {"items": ["item1", "item2", ...], "ordered": false}
- short_answer: answer_key {"acceptable": [optional short exact answers], "model_answer": "...", "rubric": [criteria]}
- essay, problem_solving: answer_key {"model_answer": "...", "rubric": [criteria]}; problem_solving may add
  "acceptable": ["final numeric answer"] and "numeric_tolerance": 0.01
- situational and hots: EITHER 4 options with one correct (graded like multiple choice) OR open response with
  answer_key {"model_answer": "...", "rubric": [criteria]}
Rubric criteria shape: {"name": "...", "description": "...", "max_points": number, "levels": [{"label": "Excellent",
"points": number, "descriptor": "..."}, ...]}; criteria max_points must add up to the item's points."""


def _ai_prompt(specs: list[Spec], offset: int, req_meta: dict[str, Any], reference: str, avoid: list[str]) -> str:
    spec_rows = [
        {"spec_index": offset + i, "question_type": s.question_type, "format_label": TYPE_LABELS[s.question_type],
         "difficulty": s.difficulty, "cognitive_level": s.cognitive_level, "competency": s.competency_text or None,
         "points": s.points}
        for i, s in enumerate(specs)
    ]
    parts = [
        f"Create exactly {len(specs)} assessment items, one per specification, in {req_meta['language']}.",
        f"Subject: {req_meta['subject'] or 'not specified'}. Grade level: {req_meta['grade'] or 'not specified'}. "
        f"Quarter: {req_meta.get('quarter') or 'not specified'}. Assessment: {req_meta['title']} ({req_meta['assessment_type']}).",
        "Specifications:\n" + json.dumps(spec_rows, ensure_ascii=False),
        FORMAT_RULES,
    ]
    if reference:
        parts.append("Teacher-provided reference material (base items on it; do not copy long passages):\n<<<\n"
                     + reference[:MAX_REFERENCE_CHARS] + "\n>>>")
    if avoid:
        parts.append("Do not repeat or closely paraphrase these existing questions:\n" + "\n".join(f"- {a[:160]}" for a in avoid[:40]))
    parts.append('Return: {"items": [{"spec_index": 0, "question_type": "...", "stem": "...", "options": '
                 '[{"text": "...", "is_correct": false}], "answer_key": {...}, "explanation": "why the answer is '
                 'correct", "learning_objective": "..."}]}')
    return "\n\n".join(parts)


def _coerce_ai_item(raw: dict[str, Any], spec: Spec, provider: str) -> dict[str, Any] | None:
    options = []
    for o in raw.get("options") or []:
        if isinstance(o, dict) and str(o.get("text", "")).strip():
            options.append({"text": str(o["text"]).strip(), "is_correct": bool(o.get("is_correct"))})
        elif isinstance(o, str) and o.strip():
            options.append({"text": o.strip(), "is_correct": False})
    if spec.question_type not in OPTION_TYPES:
        options = []
    key = raw.get("answer_key") if isinstance(raw.get("answer_key"), dict) else {}
    if spec.question_type in OPEN_TYPES and not options:
        rubric = key.get("rubric")
        kind = "essay" if spec.question_type == "essay" else "problem_solving" if spec.question_type == "problem_solving" \
            else "short_answer" if spec.question_type == "short_answer" else "open"
        try:
            total = sum(float(c.get("max_points", 0)) for c in rubric) if isinstance(rubric, list) else 0
        except (TypeError, ValueError, AttributeError):
            total = 0
        if not rubric or abs(total - spec.points) > 0.01:
            key["rubric"] = make_rubric(kind, spec.points)
    item = {
        "question_type": spec.question_type,
        "stem": str(raw.get("stem", "")).strip(),
        "options": options,
        "answer_key": key,
        "explanation": str(raw.get("explanation", "")).strip(),
        "learning_objective": str(raw.get("learning_objective", "")).strip(),
        "difficulty": spec.difficulty,
        "cognitive_level": spec.cognitive_level if spec.cognitive_level in COGNITIVE_LEVELS else "remember",
        "competency_id": spec.competency_id,
        "competency_text": spec.competency_text,
        "points": spec.points,
        "needs_completion": False,
        "warnings": ["AI-generated: verify accuracy and competency alignment before approving."],
        "source": "ai",
        "provider": provider,
    }
    return item if not validate_question(item) else None


def _ai_generate(db: Session, user: User, specs: list[Spec], meta: dict[str, Any], reference: str,
                 avoid: list[str], provider_name: str | None) -> tuple[dict[int, dict[str, Any]], list[str], str | None]:
    """Return ({spec_index: item}, warnings, provider_name) for items the AI produced validly."""
    if provider_name == "template":
        return {}, [], None
    provider = get_provider(db, provider_name)
    if provider is None:
        return {}, [], None
    produced: dict[int, dict[str, Any]] = {}
    warnings: list[str] = []
    batch_size = 8
    for offset in range(0, len(specs), batch_size):
        batch = specs[offset : offset + batch_size]
        started = time.perf_counter()
        try:
            text = provider.complete(SYSTEM_PROMPT, _ai_prompt(batch, offset, meta, reference, avoid), json_mode=True,
                                     max_tokens=6000)
            data = parse_json(text)
            raw_items = data.get("items", []) if isinstance(data, dict) else data
            for raw in raw_items if isinstance(raw_items, list) else []:
                if not isinstance(raw, dict):
                    continue
                try:
                    idx = int(raw.get("spec_index"))
                except (TypeError, ValueError):
                    continue
                if offset <= idx < offset + len(batch) and idx not in produced:
                    item = _coerce_ai_item(raw, specs[idx], provider.name)
                    if item and not is_duplicate(item["stem"], avoid):
                        produced[idx] = item
                        avoid.append(item["stem"])
            log_request(db, user.id, provider.name, "generate_assessment", "success", started)
        except AIProviderError as exc:
            log_request(db, user.id, provider.name, "generate_assessment", "error", started, str(exc))
            warnings.append(f"The AI provider ({provider.name}) was unavailable; the template engine was used instead.")
            break
    return produced, warnings, provider.name


def generate_assessment(db: Session, user: User, req: GenerateRequest) -> dict[str, Any]:
    seed = req.seed if req.seed is not None else random.randrange(1_000_000)
    rng = random.Random(seed)
    blueprint = db.get(AssessmentBlueprint, req.blueprint_id) if req.blueprint_id else None
    if blueprint and blueprint.owner_id != user.id and blueprint.school_id != user.school_id:
        blueprint = None
    subject_name, grade_name, reference = _load_context(db, user, req.subject_id, req.grade_level_id,
                                                       req.reference_text, req.reference_material_ids)
    competencies = _load_competencies(db, user, req)
    warnings: list[str] = []
    if not competencies and not blueprint:
        warnings.append("No learning competency was selected; map each item to a competency before saving.")
    specs = build_specs(req, competencies, blueprint, rng)
    avoid = _existing_stems(db, user, req.subject_id)
    meta = {"title": req.title, "assessment_type": req.assessment_type, "subject": subject_name, "grade": grade_name,
            "quarter": req.quarter, "language": req.language}

    ai_items, ai_warnings, provider_used = _ai_generate(db, user, specs, meta, reference, list(avoid), req.provider)
    warnings += ai_warnings
    ctx = TemplateContext(subject_name=subject_name, grade_name=grade_name, language=req.language,
                          reference_text=reference, rng=rng,
                          existing_stems=list(avoid) + [i["stem"] for i in ai_items.values()])
    items = []
    fallback_count = 0
    for idx, spec in enumerate(specs):
        item = ai_items.get(idx)
        if item is None:
            item = generate_item(spec, ctx)
            fallback_count += 1
        item["temp_id"] = uuid.uuid4().hex
        items.append(item)
    if provider_used and fallback_count:
        warnings.append(f"{fallback_count} item(s) did not pass validation from the AI provider and were created by the template engine.")
    scaffolds = sum(1 for i in items if i.get("needs_completion"))
    if scaffolds:
        warnings.append(f"{scaffolds} item(s) are scaffolds that need teacher completion. Add reference material or "
                        "configure an AI provider for complete objective items.")
    return {
        "items": items,
        "provider": provider_used or "template",
        "seed": seed,
        "warnings": warnings,
        "summary": {
            "requested": req.num_questions,
            "ai_items": len(ai_items),
            "template_items": fallback_count,
            "scaffolds": scaffolds,
            "total_points": sum(i["points"] for i in items),
        },
        "disclaimer": "Generated items are drafts for teacher review. They are not officially validated by DepEd.",
    }


def regenerate_item(db: Session, user: User, req: RegenerateRequest) -> dict[str, Any]:
    if req.spec.question_type not in QUESTION_TYPES:
        raise ValueError("Unsupported question type.")
    rng = random.Random(req.seed if req.seed is not None else random.randrange(1_000_000))
    subject_name, grade_name, reference = _load_context(db, user, req.subject_id, req.grade_level_id,
                                                       req.reference_text, req.reference_material_ids)
    spec = Spec(**req.spec.model_dump())
    avoid = list(req.existing_stems) + _existing_stems(db, user, req.subject_id)
    meta = {"title": "Single item", "assessment_type": "quiz", "subject": subject_name, "grade": grade_name,
            "quarter": None, "language": req.language}
    ai_items, warnings, provider_used = _ai_generate(db, user, [spec], meta, reference, list(avoid), req.provider)
    item = ai_items.get(0)
    if item is None:
        ctx = TemplateContext(subject_name=subject_name, grade_name=grade_name, language=req.language,
                              reference_text=reference, rng=rng, existing_stems=avoid)
        item = generate_item(spec, ctx)
    item["temp_id"] = uuid.uuid4().hex
    item["warnings"] = list(item.get("warnings", [])) + warnings
    return item
