"""Question format rules shared by the question bank, AI generator and importers.

Answer-key formats by question type
-----------------------------------
multiple_choice   options[] with exactly one is_correct
true_false        {"value": true|false}
identification    {"acceptable": [str, ...], "case_sensitive": false}
fill_blank        stem contains one "____" marker per blank; {"blanks": [[accepted...], ...]}
matching          {"pairs": [{"left": str, "right": str}, ...], "extra_choices": [str]}
enumeration       {"items": [str (alternatives separated by "|")], "ordered": false}
short_answer      {"acceptable": [str] (optional), "model_answer": str}
essay             {"model_answer": str, "rubric": [criterion]}  (or a linked grading rubric)
problem_solving   {"acceptable": [str] (optional), "numeric_tolerance": float, "model_answer": str, "rubric": [...]}
situational/hots  options[] (graded as multiple choice) OR open response like short_answer/essay
"""
from __future__ import annotations

import json
import re
from typing import Any

from app.models import COGNITIVE_LEVELS, DIFFICULTIES, QUESTION_TYPES

OBJECTIVE_TYPES = {"multiple_choice", "true_false", "identification", "matching", "fill_blank", "enumeration"}
OPEN_TYPES = {"short_answer", "essay", "problem_solving", "situational", "hots"}
OPTION_TYPES = {"multiple_choice", "situational", "hots"}
PLACEHOLDER = "[Complete this option]"
BLANK_RE = re.compile(r"_{3,}")

TYPE_LABELS = {
    "multiple_choice": "Multiple Choice",
    "true_false": "True or False",
    "identification": "Identification",
    "matching": "Matching Type",
    "fill_blank": "Fill in the Blanks",
    "enumeration": "Enumeration",
    "short_answer": "Short Answer",
    "essay": "Essay",
    "problem_solving": "Problem Solving",
    "situational": "Situational",
    "hots": "HOTS",
}


def blank_count(stem: str) -> int:
    return len(BLANK_RE.findall(stem or ""))


def has_options(question_type: str, options: list[Any] | None) -> bool:
    return question_type in OPTION_TYPES and bool(options)


def is_option_based(question_type: str, options: list[Any] | None) -> bool:
    return question_type == "multiple_choice" or has_options(question_type, options)


def validate_rubric(rubric: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(rubric, list) or not rubric:
        return ["Rubric must contain at least one criterion."]
    for i, c in enumerate(rubric, 1):
        if not isinstance(c, dict) or not str(c.get("name", "")).strip():
            errors.append(f"Rubric criterion {i} needs a name.")
            continue
        try:
            if float(c.get("max_points", 0)) <= 0:
                errors.append(f"Rubric criterion '{c['name']}' needs positive points.")
        except (TypeError, ValueError):
            errors.append(f"Rubric criterion '{c['name']}' has invalid points.")
    return errors


def validate_question(data: dict[str, Any], allow_placeholders: bool = False) -> list[str]:
    """Return human-readable validation errors (empty list when valid)."""
    errors: list[str] = []
    qtype = data.get("question_type")
    stem = (data.get("stem") or "").strip()
    options = data.get("options") or []
    key = data.get("answer_key") or {}
    if qtype not in QUESTION_TYPES:
        return [f"Unsupported question type: {qtype}"]
    if len(stem) < 5:
        errors.append("Question stem is too short.")
    if data.get("difficulty", "moderate") not in DIFFICULTIES:
        errors.append("Invalid difficulty.")
    if data.get("cognitive_level", "remember") not in COGNITIVE_LEVELS:
        errors.append("Invalid cognitive level.")
    try:
        if float(data.get("points", 1)) <= 0:
            errors.append("Points must be greater than zero.")
    except (TypeError, ValueError):
        errors.append("Points must be a number.")

    if is_option_based(qtype, options):
        texts = [str(o.get("text", "")).strip() for o in options]
        if len(options) < 2:
            errors.append("Provide at least two options.")
        if any(not t for t in texts):
            errors.append("Options cannot be empty.")
        if len({t.lower() for t in texts}) != len(texts):
            errors.append("Options must be unique.")
        if sum(1 for o in options if o.get("is_correct")) != 1:
            errors.append("Mark exactly one correct option.")
        if not allow_placeholders and any(PLACEHOLDER in t for t in texts):
            errors.append("Complete all placeholder options before saving.")
    elif qtype == "true_false":
        if not isinstance(key.get("value"), bool):
            errors.append("Select whether the statement is True or False.")
    elif qtype == "identification":
        if not [a for a in key.get("acceptable", []) if str(a).strip()]:
            errors.append("Provide at least one acceptable answer.")
    elif qtype == "fill_blank":
        n = blank_count(stem)
        blanks = key.get("blanks") or []
        if n == 0:
            errors.append("Mark each blank in the stem with four underscores (____).")
        elif len(blanks) != n:
            errors.append(f"The stem has {n} blank(s) but {len(blanks)} answer set(s) were provided.")
        elif any(not [a for a in b if str(a).strip()] for b in blanks):
            errors.append("Every blank needs at least one accepted answer.")
    elif qtype == "matching":
        pairs = key.get("pairs") or []
        if len(pairs) < 2:
            errors.append("Matching type needs at least two pairs.")
        lefts = [str(p.get("left", "")).strip().lower() for p in pairs]
        rights = [str(p.get("right", "")).strip().lower() for p in pairs]
        if any(not x for x in lefts + rights):
            errors.append("Matching pairs cannot be empty.")
        if len(set(lefts)) != len(lefts) or len(set(rights)) != len(rights):
            errors.append("Matching items must be unique.")
    elif qtype == "enumeration":
        items = [i for i in key.get("items", []) if str(i).strip()]
        if len(items) < 2:
            errors.append("Enumeration needs at least two expected items.")
    if qtype in ("essay",) or (qtype in OPEN_TYPES and not is_option_based(qtype, options)):
        rubric = key.get("rubric")
        if rubric:
            errors.extend(validate_rubric(rubric))
    if qtype == "problem_solving" and key.get("numeric_tolerance") is not None:
        try:
            if float(key["numeric_tolerance"]) < 0:
                errors.append("Numeric tolerance cannot be negative.")
        except (TypeError, ValueError):
            errors.append("Numeric tolerance must be a number.")
    if not allow_placeholders and PLACEHOLDER in stem:
        errors.append("Complete the placeholder text in the stem.")
    if not allow_placeholders and PLACEHOLDER in json.dumps(key):
        errors.append("Complete the placeholder text in the answer key.")
    return errors


def normalize_stem(stem: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", (stem or "").lower())).strip()


def similarity(a: str, b: str) -> float:
    """Jaccard similarity of word sets; used to avoid near-duplicate questions."""
    wa, wb = set(normalize_stem(a).split()), set(normalize_stem(b).split())
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def is_duplicate(stem: str, existing: list[str], threshold: float = 0.85) -> bool:
    norm = normalize_stem(stem)
    return any(norm == normalize_stem(e) or similarity(stem, e) >= threshold for e in existing)
