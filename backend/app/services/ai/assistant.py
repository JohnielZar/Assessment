"""AI Teaching Assistant.

Every task works without an AI provider (template/rule-based fallback). When a provider is
configured, narrative tasks are sent to it with an *anonymised* context: aggregate statistics,
question text and teacher-provided material only — never learner names, LRNs or responses.
All outputs are drafts that the teacher reviews before anything is saved or published.
"""
from __future__ import annotations

import json
import math
import re
import time
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Assessment, LearningCompetency, Question, SchoolClass, Subject, User
from app.services.access import get_assessment, get_class, get_question
from app.services.ai import math_engine as me
from app.services.ai.generator import GenerateRequest, generate_assessment
from app.services.ai.providers import AIProviderError, get_provider, log_request
from app.services.ai.templates import make_rubric, parse_competency
from app.services.analytics import activities_for, class_analytics
from app.services.item_analysis import analyze
from app.services.questions import TYPE_LABELS

TASKS: dict[str, str] = {
    "generate_quiz": "Generate a quiz",
    "generate_exam": "Generate an examination",
    "question_variations": "Create question variations",
    "improve_question": "Improve an existing question",
    "hots_questions": "Generate HOTS questions",
    "create_distractors": "Create distractors",
    "answer_explanation": "Generate answer explanations",
    "remediation_activities": "Generate remediation activities",
    "enrichment_activities": "Generate enrichment activities",
    "create_rubric": "Create a rubric",
    "analyze_results": "Analyze examination results",
    "suggest_interventions": "Suggest competency-based interventions",
    "ask": "Ask the assistant",
}
ITEM_TASKS = {"generate_quiz", "generate_exam", "hots_questions", "question_variations"}


class AssistantRequest(BaseModel):
    task: str
    message: str = Field(default="", max_length=4000)
    question_id: int | None = None
    assessment_id: int | None = None
    class_id: int | None = None
    competency_id: int | None = None
    subject_id: int | None = None
    grade_level_id: int | None = None
    reference_material_ids: list[int] = Field(default_factory=list, max_length=5)
    reference_text: str | None = Field(default=None, max_length=50000)
    count: int = Field(default=5, ge=1, le=20)
    points: float = Field(default=10, gt=0, le=100)
    provider: str | None = None


SYSTEM = (
    "You are ASSESSIFY's teaching assistant for Philippine DepEd K to 12 teachers. Give practical, evidence-based, "
    "classroom-ready guidance in clear English using Markdown headings and bullet lists. Use respectful, asset-based "
    "language about learners (never label them negatively). Do not invent official DepEd competency codes or claim "
    "official validation. Base analysis only on the data provided."
)


# ------------------------------------------------------------------ context (anonymised)
def build_context(db: Session, user: User, req: AssistantRequest) -> dict[str, Any]:
    ctx: dict[str, Any] = {}
    if req.question_id:
        q = get_question(db, user, req.question_id)
        ctx["question"] = {
            "type": q.question_type, "stem": q.stem, "options": [{"text": o.text, "correct": o.is_correct} for o in q.options],
            "answer_key": q.answer_key, "explanation": q.explanation, "difficulty": q.difficulty,
            "cognitive_level": q.cognitive_level, "competency": q.competency.description if q.competency else None,
            "subject": q.subject.name if q.subject else None, "points": q.points,
        }
        ctx["_question"] = q
    if req.assessment_id:
        a = get_assessment(db, user, req.assessment_id)
        ia = analyze(db, a, persist=False)
        ctx["assessment"] = {
            "title": a.title, "subject": a.subject.name if a.subject else None, "items": len(a.items),
            "summary": {k: v for k, v in ia["summary"].items() if k != "score_distribution"},
            "warnings": ia["warnings"],
            "items_detail": [{
                "number": it["order"], "type": it["question_type"], "stem": it["stem"][:200],
                "competency": it["competency"], "p": it["difficulty_index"], "D": it["discrimination_index"],
                "difficulty": it["difficulty_label"], "discrimination": it["discrimination_label"],
                "recommendation": it["recommendation"], "flags": it["flags"],
                "nonfunctioning_distractors": [d["text"] for d in (it["distractors"] or []) if "non_functioning" in d["flags"]],
            } for it in ia["items"]],
        }
        ctx["_analysis"] = ia
    if req.class_id:
        cls = get_class(db, user, req.class_id)
        data = class_analytics(db, cls)
        ctx["class"] = {
            "subject": data["class"]["subject"], "grade_level": data["class"]["grade_level"],
            "summary": data["summary"],
            "competencies": [{k: c[k] for k in ("description", "mean_percentage", "level", "learners_assessed",
                                                 "mastered", "developing", "needs_support")} for c in data["competencies"]],
            "assessments": [{k: a[k] for k in ("title", "mps", "pass_rate", "completion_rate")} for a in data["assessments"]],
        }
        ctx["_class"] = cls
    if req.competency_id:
        c = db.get(LearningCompetency, req.competency_id)
        if c is not None and (c.school_id in (None, user.school_id) or user.role_code == "system_admin"):
            ctx["competency"] = {"description": c.description, "subject": c.subject.name,
                                 "grade_level": c.grade_level.name, "quarter": c.quarter,
                                 "is_illustrative": c.is_illustrative}
    if req.subject_id:
        s = db.get(Subject, req.subject_id)
        if s:
            ctx["subject"] = s.name
    return ctx


def _public(ctx: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in ctx.items() if not k.startswith("_")}


def _subject_name(ctx: dict[str, Any]) -> str:
    return (ctx.get("subject") or (ctx.get("question") or {}).get("subject") or (ctx.get("competency") or {}).get("subject")
            or (ctx.get("class") or {}).get("subject") or (ctx.get("assessment") or {}).get("subject") or "")


def _competency_text(ctx: dict[str, Any], req: AssistantRequest) -> str:
    return ((ctx.get("competency") or {}).get("description") or (ctx.get("question") or {}).get("competency")
            or req.message.strip() or "")


# ------------------------------------------------------------------ item tasks
def _items_task(db: Session, user: User, req: AssistantRequest, ctx: dict[str, Any]) -> dict[str, Any]:
    comp_text = _competency_text(ctx, req)
    if req.task == "question_variations":
        return _variations(db, user, req, ctx)
    if req.task == "generate_quiz":
        counts = {"multiple_choice": req.count}
        title = "Quiz"
    elif req.task == "hots_questions":
        counts = {"hots": math.ceil(req.count / 2)}
        if req.count // 2:
            counts["situational"] = req.count // 2
        title = "HOTS questions"
    else:
        n = req.count
        mc = max(1, round(n * 0.5))
        tf = max(0, round(n * 0.2))
        ident = max(0, round(n * 0.2))
        essay = max(0, n - mc - tf - ident)
        counts = {k: v for k, v in {"multiple_choice": mc, "true_false": tf, "identification": ident,
                                    "essay": essay}.items() if v}
        title = "Examination"
    gen = GenerateRequest(
        title=title, subject_id=req.subject_id or ((ctx.get("_question").subject_id) if ctx.get("_question") else None),
        grade_level_id=req.grade_level_id, competency_ids=[req.competency_id] if req.competency_id else [],
        competency_text=None if req.competency_id else (comp_text or None), type_counts=counts,
        reference_text=req.reference_text, reference_material_ids=req.reference_material_ids, provider=req.provider,
    )
    result = generate_assessment(db, user, gen)
    return {"title": f"{title} draft ({len(result['items'])} items)",
            "content": "Review each draft item, edit as needed, then save approved items to your question bank.\n\n"
                       + "\n".join(f"- {w}" for w in result["warnings"]),
            "items": result["items"], "used_ai": result["provider"] != "template", "provider": result["provider"]}


def _variations(db: Session, user: User, req: AssistantRequest, ctx: dict[str, Any]) -> dict[str, Any]:
    q: Question | None = ctx.get("_question")
    if q is None:
        return {"title": "Select a question", "content": "Choose a question from your bank to create variations."}
    subject = q.subject.name if q.subject else ""
    if me.is_math_subject(subject):
        gen = GenerateRequest(title="Variations", subject_id=q.subject_id, grade_level_id=q.grade_level_id,
                              competency_ids=[q.competency_id] if q.competency_id else [],
                              competency_text=None if q.competency_id else q.stem,
                              type_counts={q.question_type: req.count},
                              difficulty={q.difficulty: 100, **{d: 0 for d in ("easy", "moderate", "difficult") if d != q.difficulty}},
                              provider=req.provider)
        result = generate_assessment(db, user, gen)
        return {"title": f"{len(result['items'])} parallel versions", "items": result["items"],
                "content": "Parallel items with new numbers and the same skill and difficulty.",
                "used_ai": result["provider"] != "template", "provider": result["provider"]}
    items = []
    base = {"difficulty": q.difficulty, "cognitive_level": q.cognitive_level, "competency_id": q.competency_id,
            "competency_text": q.competency.description if q.competency else "", "points": q.points,
            "explanation": q.explanation, "learning_objective": q.learning_objective, "needs_completion": False,
            "source": "template", "warnings": ["Variation of an existing item: check wording and accuracy."]}
    correct = next((o.text for o in q.options if o.is_correct), None)
    wrong = [o.text for o in q.options if not o.is_correct]
    stem = q.stem.rstrip()
    reworded = re.sub(r"^Which term refers to", "What do you call", stem)
    reworded = re.sub(r"^Which of the following", "Identify which of the following", reworded) if reworded == stem else reworded
    if correct and reworded != stem:
        items.append({**base, "question_type": "multiple_choice", "stem": reworded,
                      "options": [{"text": t, "is_correct": t == correct} for t in list(reversed([correct] + wrong))],
                      "answer_key": {}})
    if correct:
        items.append({**base, "question_type": "identification", "stem": re.sub(r"\?$", "", stem) + "? Write your answer.",
                      "options": [], "answer_key": {"acceptable": [correct], "case_sensitive": False}})
        items.append({**base, "question_type": "true_false", "difficulty": "easy",
                      "stem": f'True or False: The correct answer to "{stem}" is "{correct}".', "options": [],
                      "answer_key": {"value": True}})
        if wrong:
            items.append({**base, "question_type": "true_false",
                          "stem": f'True or False: The correct answer to "{stem}" is "{wrong[0]}".', "options": [],
                          "answer_key": {"value": False}})
    if not items:
        return {"title": "No automatic variations", "content": "Automatic variations are available for multiple-choice "
                "and mathematics items without an AI provider. Configure an AI provider for other formats."}
    import uuid

    for it in items[: req.count]:
        it["temp_id"] = uuid.uuid4().hex
    return {"title": f"{min(len(items), req.count)} variations", "items": items[: req.count],
            "content": "Format variations of the selected item (answer keys derived from the original key).",
            "used_ai": False, "provider": "template"}


# ------------------------------------------------------------------ narrative fallbacks
QUALITY_RULES = [
    (re.compile(r"\b(all|none) of the above\b", re.I), "Avoid 'all/none of the above'; they reduce discrimination."),
    (re.compile(r"\b(always|never|only|all|none)\b", re.I), "Absolute words (always, never, only) are clues that an option is false."),
]


def _improve(ctx: dict[str, Any]) -> dict[str, Any]:
    q = ctx.get("question")
    if not q:
        return {"title": "Select a question", "content": "Choose a question to review."}
    issues: list[str] = []
    stem = q["stem"]
    if len(stem) < 25:
        issues.append("The stem is very short. Make sure it presents a complete problem on its own.")
    if re.search(r"\b(not|except)\b", stem, re.I) and not re.search(r"\b(NOT|EXCEPT)\b", stem):
        issues.append("Negative wording (not/except) should be emphasized in CAPITAL LETTERS or avoided.")
    if q["type"] == "multiple_choice":
        opts = q["options"]
        if len(opts) < 4:
            issues.append("Use four options so guessing has less effect on scores.")
        lengths = [len(o["text"]) for o in opts]
        correct_len = next((len(o["text"]) for o in opts if o["correct"]), 0)
        if lengths and correct_len == max(lengths) and correct_len > 1.5 * (sum(lengths) / len(lengths)):
            issues.append("The correct option is noticeably longer than the others; balance option lengths.")
        for o in opts:
            for pattern, msg in QUALITY_RULES:
                if pattern.search(o["text"]) and msg not in issues:
                    issues.append(msg)
        if stem.rstrip().endswith((" a", " an")):
            issues.append("Ending the stem with 'a' or 'an' gives a grammatical clue; move the article into the options.")
        if not stem.rstrip().endswith(("?", ":", "____")) and len(stem.split()) > 3:
            issues.append("Phrase the stem as a direct question or a clear incomplete statement.")
    if not q.get("explanation"):
        issues.append("Add an explanation so learners understand the correct answer during review.")
    if not q.get("competency"):
        issues.append("Map the item to a learning competency so mastery can be tracked.")
    ia = None
    if ctx.get("assessment"):
        ia = next((i for i in ctx["assessment"]["items_detail"] if i["stem"] == stem[:200]), None)
    if ia and ia.get("p") is not None:
        if ia["recommendation"] in ("revise", "reject"):
            issues.append(f"Item analysis suggests '{ia['recommendation']}' (p = {ia['p']}, D = {ia['D']}).")
        for d in ia.get("nonfunctioning_distractors") or []:
            issues.append(f"Distractor '{d}' was rarely chosen; replace it with a common misconception.")
    if not issues:
        issues.append("No common item-writing problems were detected. Check content accuracy and alignment with the competency.")
    content = "### Item review\n" + "\n".join(f"- {i}" for i in issues) + (
        "\n\n### Checklist\n- One clearly correct answer\n- Plausible distractors based on misconceptions\n"
        "- Clear, grade-appropriate language\n- Aligned with the intended competency and cognitive level")
    return {"title": "Suggestions to improve this item", "content": content}


def _distractors(db: Session, user: User, ctx: dict[str, Any]) -> dict[str, Any]:
    q = ctx.get("question")
    if not q:
        return {"title": "Select a question", "content": "Choose a multiple-choice question first."}
    correct = next((o["text"] for o in q["options"] if o["correct"]), None) or \
        ((q.get("answer_key") or {}).get("acceptable") or [None])[0]
    if correct is None:
        return {"title": "No correct answer found", "content": "Add the correct answer before generating distractors."}
    suggestions: list[str] = []
    num = None
    try:
        num = float(str(correct).replace(",", ""))
    except ValueError:
        pass
    if num is not None:
        cands = [-num, num * 10, num / 10 if num else 1, num + 1, num - 1, num * 2]
        suggestions = [me.fmt(round(c, 4)) for c in cands if me.fmt(round(c, 4)) != me.fmt(num)]
        rationale = ("Numeric distractors reflect common errors: sign error, misplaced decimal point (x10 / ÷10), "
                     "off-by-one counting and doubling.")
    else:
        qobj: Question = ctx["_question"]
        rows = db.scalars(select(Question).where(Question.owner_id == user.id, Question.subject_id == qobj.subject_id,
                                                 Question.id != qobj.id, Question.is_archived.is_(False)).limit(200))
        pool: list[str] = []
        for other in rows:
            pool += [o.text for o in other.options if o.is_correct]
            pool += [str(a) for a in (other.answer_key or {}).get("acceptable", [])]
        existing = {o["text"].lower() for o in q["options"]}
        suggestions = [p for p in dict.fromkeys(pool) if p.lower() not in existing and p.lower() != str(correct).lower()
                       and len(p) <= 120][:6]
        rationale = ("Drawn from correct answers of related items in your question bank (same subject), so they are "
                     "plausible concepts learners have studied.")
    if not suggestions:
        return {"title": "Not enough material", "content": "Add more items in this subject or configure an AI provider "
                "to generate misconception-based distractors."}
    return {"title": "Distractor suggestions", "content": f"Correct answer: **{correct}**\n\n" + "\n".join(
        f"- {s}" for s in suggestions) + f"\n\n_{rationale}_ Choose distractors that are plausible but clearly incorrect."}


def _explanation(ctx: dict[str, Any]) -> dict[str, Any]:
    q = ctx.get("question")
    if not q:
        return {"title": "Select a question", "content": "Choose a question first."}
    correct = next((o["text"] for o in q["options"] if o["correct"]), None)
    key = q.get("answer_key") or {}
    if correct is None:
        if "value" in key:
            correct = "True" if key["value"] else "False"
        else:
            correct = ", ".join(map(str, key.get("acceptable") or key.get("items") or [])) or key.get("model_answer") or "—"
    lines = [f"**Correct answer:** {correct}"]
    if q.get("explanation"):
        lines.append(f"\n**Why:** {q['explanation']}")
    else:
        lines.append("\n**Why:** _Add the reasoning or the source sentence that supports this answer._")
    wrong = [o["text"] for o in q["options"] if not o["correct"]]
    if wrong:
        lines.append("\n**Why the other options are incorrect:**")
        lines += [f"- {w}: _state the misconception this option represents._" for w in wrong]
    if q.get("competency"):
        lines.append(f"\n**Competency:** {q['competency']}")
    return {"title": "Answer explanation draft", "content": "\n".join(lines)}


def _activities(req: AssistantRequest, ctx: dict[str, Any]) -> dict[str, Any]:
    rec_type = "remediation" if req.task == "remediation_activities" else "enrichment"
    comp = _competency_text(ctx, req) or "the target competency"
    acts = activities_for(rec_type, _subject_name(ctx))
    evidence = ""
    if ctx.get("class"):
        match = next((c for c in ctx["class"]["competencies"] if c["description"] == comp), None)
        if match:
            evidence = (f"\n\n**Class evidence:** mean of {match['mean_percentage']}% on this competency; "
                        f"{match['needs_support']} learner(s) need additional support and {match['mastered']} have mastered it.")
    verb, obj = parse_competency(comp)
    header = ("Remediation plan" if rec_type == "remediation" else "Enrichment plan") + f" for: {comp}"
    steps = ("\n\n**Suggested flow (40 minutes):**\n1. Activate prior knowledge (5 min)\n"
             f"2. Guided modelling: {verb} {obj} with a worked example (10 min)\n3. Guided practice in pairs (15 min)\n"
             "4. Short formative check and feedback (10 min)") if rec_type == "remediation" else (
             "\n\n**Differentiation ideas:**\n- Tiered tasks with increasing complexity\n"
             "- Learner choice of product (poster, explainer video, short report)\n- Peer-teaching role")
    return {"title": header, "content": "\n".join(f"- {a}" for a in acts) + steps + evidence, "activities": acts}


def _rubric(req: AssistantRequest) -> dict[str, Any]:
    msg = req.message.lower()
    kind = "problem_solving" if "problem" in msg else "short_answer" if "short" in msg else \
        "open" if any(w in msg for w in ("situation", "hots", "performance", "project")) else "essay"
    rubric = make_rubric(kind, req.points)
    table = ["| Criterion | " + " | ".join(lvl["label"] for lvl in rubric[0]["levels"]) + " |",
             "|---|" + "---|" * len(rubric[0]["levels"])]
    for c in rubric:
        table.append(f"| **{c['name']}** ({c['max_points']} pts) | " +
                     " | ".join(f"{lvl['points']} – {lvl['descriptor']}" for lvl in c["levels"]) + " |")
    return {"title": f"Analytic rubric ({req.points:g} points)", "content": "\n".join(table), "rubric": rubric}


def _analyze_results(ctx: dict[str, Any]) -> dict[str, Any]:
    a = ctx.get("assessment")
    if not a:
        return {"title": "Select an assessment", "content": "Choose an assessment with submitted attempts."}
    s = a["summary"]
    if not s["n_examinees"]:
        return {"title": a["title"], "content": "No submitted attempts yet."}
    lines = [f"### {a['title']}",
             f"- Examinees: **{s['n_examinees']}**; mean percentage score (MPS): **{s['mps']}%**; "
             f"pass rate: **{s['pass_rate']}%** (passing mark {s['passing_percentage']}%).",
             f"- Score spread: SD {s['percent_scores']['sd']} percentage points; range "
             f"{s['percent_scores']['min']}–{s['percent_scores']['max']}%."]
    if s.get("kr20") is not None:
        rel = "acceptable for classroom tests" if s["kr20"] >= 0.7 else "low; interpret total scores with caution"
        lines.append(f"- Reliability (KR-20): {s['kr20']} — {rel}.")
    for w in a["warnings"]:
        lines.append(f"- ⚠️ {w}")
    revise = [i for i in a["items_detail"] if i["recommendation"] in ("revise", "reject")]
    if revise:
        lines.append("\n### Items to review")
        for i in revise[:10]:
            reason = []
            if i["D"] is not None and i["D"] < 0:
                reason.append("negative discrimination — check the answer key and wording")
            elif i["D"] is not None:
                reason.append(f"discrimination {i['D']} ({i['discrimination']})")
            if i["p"] is not None:
                reason.append(f"difficulty {i['p']} ({i['difficulty']})")
            if i["nonfunctioning_distractors"]:
                reason.append("non-functioning distractor(s): " + ", ".join(i["nonfunctioning_distractors"][:3]))
            lines.append(f"- Item {i['number']} ({TYPE_LABELS.get(i['type'], i['type'])}): {'; '.join(reason)}.")
    weak: dict[str, list[float]] = {}
    for i in a["items_detail"]:
        if i["competency"] and i["p"] is not None:
            weak.setdefault(i["competency"], []).append(i["p"])
    if weak:
        ranked = sorted(((sum(v) / len(v), k) for k, v in weak.items()))[:3]
        lines.append("\n### Competencies to reinforce")
        lines += [f"- {k} (average item difficulty index {round(p, 2)})" for p, k in ranked]
    lines.append("\n_These are statistical indicators to guide teacher judgement, not final decisions._")
    return {"title": "Results analysis", "content": "\n".join(lines)}


def _interventions(ctx: dict[str, Any]) -> dict[str, Any]:
    c = ctx.get("class")
    if not c:
        return {"title": "Select a class", "content": "Choose a class to analyse competency mastery."}
    if not c["competencies"]:
        return {"title": "No competency data yet", "content": "Map questions to competencies and grade attempts first."}
    lines = [f"### {c['subject']} – {c['grade_level']}",
             f"- Class average: {c['summary']['class_average']}%; learners who may need additional support: "
             f"{c['summary']['learners_needing_support']} of {c['summary']['enrolled']}."]
    for comp in c["competencies"][:5]:
        if comp["level"] == "Mastered":
            action = "Maintain with spiral review; offer enrichment to learners who mastered it."
        elif comp["level"] == "Developing":
            action = "Reinforce with additional practice and formative checks."
        else:
            action = "Re-teach in small groups with concrete examples and guided practice."
        lines.append(f"\n**{comp['description']}** — mean {comp['mean_percentage']}% ({comp['level']}); "
                     f"{comp['needs_support']} need support, {comp['developing']} developing, {comp['mastered']} mastered.\n"
                     f"- Suggested action: {action}")
    lines.append("\nUse **Learning Analytics → Generate recommendations** to create individual, teacher-reviewed "
                 "intervention records.")
    return {"title": "Competency-based intervention suggestions", "content": "\n".join(lines)}


def _ask_fallback(req: AssistantRequest) -> dict[str, Any]:
    msg = req.message.lower()
    hints = {
        "rubric": "create_rubric", "distractor": "create_distractors", "hots": "hots_questions",
        "remedia": "remediation_activities", "enrich": "enrichment_activities", "quiz": "generate_quiz",
        "exam": "generate_exam", "explain": "answer_explanation", "improve": "improve_question",
        "analy": "analyze_results", "intervention": "suggest_interventions", "variation": "question_variations",
    }
    match = next((task for key, task in hints.items() if key in msg), None)
    content = ("No external AI provider is configured, so free-form chat is limited. The assistant's structured tools "
               "work fully offline:\n" + "\n".join(f"- **{label}**" for t, label in TASKS.items() if t != "ask"))
    if match:
        content = f"It looks like you want to **{TASKS[match]}**. Select that tool above and add context.\n\n" + content
    return {"title": "Assistant", "content": content, "suggested_task": match}


NARRATIVE_INSTRUCTIONS = {
    "improve_question": "Review the question for item-writing flaws and propose an improved version (stem, options, key, explanation).",
    "create_distractors": "Propose 4-6 plausible distractors based on common learner misconceptions, each with a one-line rationale.",
    "answer_explanation": "Write a learner-friendly explanation of the correct answer and why each distractor is incorrect.",
    "remediation_activities": "Propose a remediation plan with 4-6 concrete activities and a 40-minute lesson flow for the competency.",
    "enrichment_activities": "Propose enrichment and differentiated activities that extend the competency (HOTS).",
    "create_rubric": "Create an analytic rubric with 3-5 criteria and 4 performance levels whose points add up to the requested total.",
    "analyze_results": "Interpret the examination statistics: overall performance, reliability, items to revise, and teaching implications.",
    "suggest_interventions": "Suggest competency-based interventions for the class (whole class, small group, enrichment).",
    "ask": "Answer the teacher's question helpfully and concisely.",
}


def run_task(db: Session, user: User, req: AssistantRequest) -> dict[str, Any]:
    if req.task not in TASKS:
        raise ValueError("Unknown assistant task.")
    ctx = build_context(db, user, req)
    public_ctx = _public(ctx)
    privacy = ("Context sent to AI providers contains only aggregate statistics, question text and teacher-provided "
               "material. No learner names, LRNs or responses are shared.")
    if req.task in ITEM_TASKS:
        out = _items_task(db, user, req, ctx)
        return {"task": req.task, "privacy_note": privacy, **out}

    provider = None if req.provider == "template" else get_provider(db, req.provider)
    if provider is not None:
        started = time.perf_counter()
        prompt = (f"Task: {NARRATIVE_INSTRUCTIONS.get(req.task, TASKS[req.task])}\n\n"
                  f"Teacher's request: {req.message or '(none)'}\n\n"
                  f"Context (JSON, anonymised):\n{json.dumps(public_ctx, ensure_ascii=False, default=str)[:12000]}")
        if req.task == "create_rubric":
            prompt += f"\n\nTotal points: {req.points}."
        try:
            text = provider.complete(SYSTEM, prompt, max_tokens=2500)
            log_request(db, user.id, provider.name, f"assistant:{req.task}", "success", started)
            extra = _rubric(req) if req.task == "create_rubric" else {}
            return {"task": req.task, "title": TASKS[req.task], "content": text, "used_ai": True,
                    "provider": provider.name, "privacy_note": privacy,
                    **({"rubric": extra["rubric"]} if extra else {})}
        except AIProviderError as exc:
            log_request(db, user.id, provider.name, f"assistant:{req.task}", "error", started, str(exc))

    fallback = {
        "improve_question": lambda: _improve(ctx),
        "create_distractors": lambda: _distractors(db, user, ctx),
        "answer_explanation": lambda: _explanation(ctx),
        "remediation_activities": lambda: _activities(req, ctx),
        "enrichment_activities": lambda: _activities(req, ctx),
        "create_rubric": lambda: _rubric(req),
        "analyze_results": lambda: _analyze_results(ctx),
        "suggest_interventions": lambda: _interventions(ctx),
        "ask": lambda: _ask_fallback(req),
    }[req.task]()
    return {"task": req.task, "used_ai": False, "provider": "template", "privacy_note": privacy, **fallback}


def contextual_prompts(db: Session, user: User, assessment_id: int | None, class_id: int | None) -> list[dict[str, str]]:
    prompts = []
    if assessment_id:
        a = db.get(Assessment, assessment_id)
        if a and a.owner_id == user.id:
            prompts += [{"task": "analyze_results", "label": f"Analyze results of '{a.title}'"},
                        {"task": "create_rubric", "label": "Create a rubric for the essay items"}]
    if class_id:
        c = db.get(SchoolClass, class_id)
        if c and c.teacher_id == user.id:
            prompts += [{"task": "suggest_interventions", "label": f"Suggest interventions for {c.name}"},
                        {"task": "remediation_activities", "label": "Plan remediation for the weakest competency"}]
    prompts += [{"task": "generate_quiz", "label": "Generate a 5-item quiz from a competency"},
                {"task": "hots_questions", "label": "Write HOTS questions"}]
    return prompts
