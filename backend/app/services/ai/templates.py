"""Template-based question generation used when no AI provider is configured (or as a fallback).

Strategies, in order of preference for each requested item:
1. Mathematics: procedural problems with computed keys (math_engine).
2. Reference material supplied by the teacher: extractive items built from definitions and lists.
3. Competency statement only: open-ended prompts with rubrics. Objective formats that cannot be
   written truthfully without content are returned as clearly flagged scaffolds for the teacher.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Any

from app.services.ai import math_engine as me
from app.services.questions import PLACEHOLDER, is_duplicate

PRONOUNS = {"it", "this", "that", "these", "those", "they", "he", "she", "there", "here", "which", "what", "one",
            "each", "all", "some", "many", "most", "we", "you", "i", "its", "their", "such", "another", "other"}
KNOWN_VERBS = {"describe", "explain", "identify", "compare", "contrast", "analyze", "analyse", "evaluate", "solve",
               "classify", "illustrate", "differentiate", "determine", "demonstrate", "discuss", "infer", "interpret",
               "recognize", "recall", "define", "list", "use", "apply", "construct", "create", "design", "relate",
               "distinguish", "examine", "investigate", "predict", "represent", "write", "read", "formulate",
               "simplify", "perform", "visualize", "give", "state", "summarize", "propose", "assess", "justify",
               "add", "subtract", "multiply", "divide", "measure", "calculate", "compute", "estimate", "graph",
               "translate", "organize", "observe", "conduct", "locate", "name", "express", "convert", "round", "order",
               "find", "label", "show", "match", "sort", "count", "model", "narrate", "compose", "appreciate",
               "explore", "reflect", "outline", "sequence", "connect", "make", "prove", "verify", "derive",
               "transform", "plot", "approximate", "trace", "follow", "point", "elicit", "practice", "value"}


def base_verb(word: str) -> str | None:
    """'Performs' -> 'perform', 'Identifies' -> 'identify', 'Distinguishes' -> 'distinguish'; None if not a known verb."""
    w = word.lower().strip(",;:")
    candidates = [w]
    if w.endswith("ies"):
        candidates.append(w[:-3] + "y")
    if w.endswith("es"):
        candidates.append(w[:-2])
    if w.endswith("s"):
        candidates.append(w[:-1])
    return next((c for c in candidates if c in KNOWN_VERBS), None)

LEVEL_FRACTIONS = [("Excellent", 1.0), ("Proficient", 0.75), ("Developing", 0.5), ("Beginning", 0.25)]
RUBRIC_TEMPLATES = {
    "essay": [("Content and accuracy", 0.4, "ideas are accurate and fully address the prompt"),
              ("Organization and coherence", 0.2, "ideas are logically organized and connected"),
              ("Use of examples and evidence", 0.25, "relevant examples support every main point"),
              ("Language and mechanics", 0.15, "clear expression with few or no errors")],
    "short_answer": [("Accuracy of ideas", 0.6, "the answer is correct and complete"),
                     ("Clarity of explanation", 0.4, "the explanation is clear and uses correct terms")],
    "open": [("Understanding of the concept", 0.35, "shows accurate understanding of the key concept"),
             ("Application to the situation", 0.35, "applies the concept appropriately to the situation"),
             ("Justification and reasoning", 0.3, "reasons are logical and supported")],
    "problem_solving": [("Understanding and strategy", 0.3, "chooses an appropriate strategy"),
                        ("Correct computation", 0.4, "computations are accurate"),
                        ("Final answer and explanation", 0.3, "states the answer with correct units and explains it")],
}


def make_rubric(kind: str, points: float) -> list[dict[str, Any]]:
    template = RUBRIC_TEMPLATES.get(kind, RUBRIC_TEMPLATES["open"])
    criteria: list[dict[str, Any]] = []
    remaining = float(points)
    for i, (name, weight, ideal) in enumerate(template):
        max_pts = remaining if i == len(template) - 1 else max(0.5, round(points * weight * 2) / 2)
        remaining -= max_pts
        levels = [
            {"label": label, "points": round(max_pts * frac * 2) / 2,
             "descriptor": (f"Fully {ideal}." if frac == 1 else f"Mostly {ideal}." if frac >= 0.75
                            else f"Partially {ideal}." if frac >= 0.5 else f"Minimally {ideal}; needs support.")}
            for label, frac in LEVEL_FRACTIONS
        ]
        criteria.append({"name": name, "description": ideal.capitalize() + ".", "max_points": max_pts, "levels": levels})
    if criteria and criteria[-1]["max_points"] <= 0:  # tiny point values: collapse into one criterion
        criteria = [{"name": "Overall quality", "description": "Holistic judgement of the response.",
                     "max_points": float(points),
                     "levels": [{"label": lab, "points": round(points * f * 2) / 2, "descriptor": lab} for lab, f in LEVEL_FRACTIONS]}]
    return criteria


@dataclass
class Spec:
    question_type: str
    difficulty: str
    cognitive_level: str
    competency_id: int | None
    competency_text: str
    points: float = 1.0


@dataclass
class Fact:
    term: str
    definition: str
    sentence: str


@dataclass
class TemplateContext:
    subject_name: str = ""
    grade_name: str = ""
    language: str = "English"
    reference_text: str = ""
    rng: random.Random = field(default_factory=random.Random)
    existing_stems: list[str] = field(default_factory=list)
    _facts: list[Fact] | None = None
    _lists: list[tuple[str, list[str]]] | None = None
    used_facts: set[str] = field(default_factory=set)

    @property
    def facts(self) -> list[Fact]:
        if self._facts is None:
            self._facts = extract_facts(self.reference_text)
        return self._facts

    @property
    def lists(self) -> list[tuple[str, list[str]]]:
        if self._lists is None:
            self._lists = extract_lists(self.reference_text)
        return self._lists


# ------------------------------------------------------------------ text extraction
def _sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if 20 <= len(s.strip()) <= 320]


_DEF_PATTERNS = [
    re.compile(r"^(?P<def>.{10,}?)\s+(?:is|are)\s+(?:called|known as|termed)\s+(?:the\s+|an?\s+)?(?P<term>[^,.;]{2,60})[.!]?$", re.I),
    re.compile(r"^(?:the\s+|an?\s+)?(?P<term>[a-z][\w'’ -]{1,60}?)\s+(?:is defined as|are defined as|refers to|refer to|means|is|are)\s+(?P<def>.{10,}?)[.!]?$", re.I),
]


def extract_facts(text: str) -> list[Fact]:
    facts: list[Fact] = []
    seen: set[str] = set()
    for s in _sentences(text):
        for pat in _DEF_PATTERNS:
            m = pat.match(s)
            if not m:
                continue
            term = m.group("term").strip(" ,;:")
            definition = m.group("def").strip(" ,;:")
            words = term.split()
            if not (1 <= len(words) <= 5) or words[0].lower() in PRONOUNS or len(definition.split()) < 3:
                continue
            if term.lower() in seen:
                break
            seen.add(term.lower())
            facts.append(Fact(term=term, definition=definition, sentence=s if s.endswith((".", "!")) else s + "."))
            break
    return facts


_LIST_RE = re.compile(
    r"(?P<head>[A-Z][^.:;]{3,80}?)\s+(?:include|includes|consist of|consists of|such as|namely|are)\s*:?\s+(?P<items>[^.;]+)"
)


def extract_lists(text: str) -> list[tuple[str, list[str]]]:
    out: list[tuple[str, list[str]]] = []
    for s in _sentences(text):
        m = _LIST_RE.search(s)
        if not m or "," not in m.group("items"):
            continue
        raw = re.split(r",\s*(?:and\s+|or\s+)?|\s+and\s+|\s+or\s+", m.group("items"))
        items = [re.sub(r"^(?:the|a|an)\s+", "", i.strip(" .;:"), flags=re.I) for i in raw]
        items = [i for i in items if i and len(i.split()) <= 6]
        if 3 <= len(items) <= 10:
            out.append((m.group("head").strip(), items))
    return out


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def _be(term: str) -> str:
    t = term.lower().strip()
    return "are" if t.endswith("s") and not t.endswith(("us", "ss", "is", "sis")) else "is"


def _lower_first(s: str) -> str:
    return s[:1].lower() + s[1:] if s and not s[:2].isupper() else s


def parse_competency(text: str) -> tuple[str, str]:
    cleaned = re.sub(r"\s*\([A-Za-z0-9.\-/ ]+\)\s*$", "", (text or "").strip()).rstrip(".")
    cleaned = re.sub(r"^(?:the learners?|learners?)\s+(?:should be able to\s+|will\s+|can\s+)?", "", cleaned, flags=re.I)
    if not cleaned:
        return "explain", "the lesson"
    first, _, rest = cleaned.partition(" ")
    verb = base_verb(first)
    if verb and rest:
        # "...and solves problems" -> "...and solve problems" so the clause reads after "Learners can <verb>"
        if first.endswith(","):  # "Represents, compares and performs ..."
            rest = ", " + rest
        rest = re.sub(r"(\band|\bor|\bthen|,)\s+([A-Za-z]+)",
                      lambda m: f"{m.group(1)} {base_verb(m.group(2)) or m.group(2)}" if m.group(2).lower().endswith("s") else m.group(0),
                      rest)
        rest = rest[2:] if rest.startswith(", ") and first.endswith(",") else rest
        if first.endswith(","):
            return verb + ",", _lower_first(rest)
        return verb, _lower_first(rest)
    return "explain", _lower_first(cleaned)


def _objective(spec: Spec, fallback_topic: str) -> str:
    if spec.competency_text:
        verb, obj = parse_competency(spec.competency_text)
        return f"Learners can {verb} {obj}."
    return f"Learners can answer questions about {fallback_topic}."


def _shuffle_options(rng: random.Random, correct: str, wrong: list[str]) -> list[dict[str, Any]]:
    opts = [{"text": correct, "is_correct": True}] + [{"text": w, "is_correct": False} for w in wrong]
    rng.shuffle(opts)
    return opts


def _replace_once(sentence: str, term: str, replacement: str) -> str | None:
    pattern = re.compile(r"\b" + re.escape(term) + r"\b", re.I)
    if not pattern.search(sentence):
        return None
    return pattern.sub(replacement, sentence, count=1)


# ------------------------------------------------------------------ math items
def _math_item(spec: Spec, ctx: TemplateContext) -> dict[str, Any] | None:
    rng = ctx.rng
    topic = me.detect_topic(spec.competency_text + " " + ctx.subject_name)
    qtype, diff = spec.question_type, spec.difficulty
    p = me.make_problem(topic, diff, rng)
    item: dict[str, Any] = {"options": [], "answer_key": {}, "explanation": p.explanation}

    if qtype in ("multiple_choice",):
        item["stem"] = p.question
        item["options"] = _shuffle_options(rng, me.fmt(p.answer), [me.fmt(v) for v, _ in p.distractors])
        wrong = "; ".join(f"{me.fmt(v)} ({why.lower()})" for v, why in p.distractors)
        item["explanation"] = f"{p.explanation} Common errors: {wrong}."
    elif qtype == "true_false":
        truth = rng.random() < 0.5
        shown = p.answer if truth else p.distractors[0][0]
        item["stem"] = f'Consider the problem: "{p.question}" True or False: the correct answer is {me.fmt(shown)}.'
        item["answer_key"] = {"value": truth}
        item["explanation"] = p.explanation + ("" if truth else f" The value {me.fmt(shown)} results from this error: {p.distractors[0][1].lower()}.")
    elif qtype == "identification":
        item["stem"] = f"{p.question} Write only the final answer."
        item["answer_key"] = {"acceptable": me.alternates(p.answer), "case_sensitive": False}
    elif qtype == "fill_blank":
        if topic in ("integers", "fractions", "decimals", "exponents"):
            item["stem"] = f"{p.expression} = ____"
        elif topic == "equations":
            item["stem"] = f"In the equation {p.expression}, x = ____."
        else:
            item["stem"] = f"{p.question} Answer: ____"
        item["answer_key"] = {"blanks": [me.alternates(p.answer)], "case_sensitive": False}
    elif qtype == "matching":
        problems = [p]
        tries = 0
        while len(problems) < 4 and tries < 40:
            tries += 1
            q = me.make_problem(topic, diff, rng)
            if all(me.fmt(q.answer) != me.fmt(x.answer) and q.expression != x.expression for x in problems):
                problems.append(q)
        use_expr = topic in ("integers", "fractions", "decimals", "exponents", "equations")
        prefix = "x = " if topic == "equations" else ""
        pairs = [{"left": (x.expression if use_expr else x.question), "right": prefix + me.fmt(x.answer)} for x in problems]
        extra = [prefix + me.fmt(p.distractors[0][0])]
        if any(extra[0] == pr["right"] for pr in pairs):
            extra = []
        item["stem"] = "Match each item in Column A with its correct answer in Column B."
        item["answer_key"] = {"pairs": pairs, "extra_choices": extra}
        item["explanation"] = " ".join(x.explanation for x in problems)
    elif qtype == "enumeration":
        e = me.factor_enumeration(diff, rng)
        item["stem"], item["explanation"] = e["stem"], e["explanation"]
        item["answer_key"] = {"items": e["items"], "ordered": False}
    elif qtype == "short_answer":
        item["stem"] = f"{p.question} Briefly explain how you got your answer."
        item["answer_key"] = {"acceptable": me.alternates(p.answer), "model_answer": p.explanation,
                              "rubric": make_rubric("short_answer", spec.points)}
    elif qtype in ("problem_solving", "situational"):
        wp = p
        for _ in range(12):
            if wp.word_question:
                break
            wp = me.make_problem(topic, rng.choice(["easy", "moderate", "difficult"]), rng)
        question = wp.word_question or f"Your classmate asks for help with this problem: {wp.question}"
        if qtype == "situational":
            item["stem"] = f"Situation: {question}"
            key = me.fmt(wp.word_value)
            wrong = [w for w in dict.fromkeys(me.fmt(v) for v, _ in wp.distractors) if w != key]
            step = 1
            while len(wrong) < 3:  # a story's answer can differ from the bare computation (e.g. signs)
                candidate = me.fmt(wp.word_value + step) if not isinstance(wp.word_value, str) else f"{key} + {step}"
                if candidate != key and candidate not in wrong:
                    wrong.append(candidate)
                step = -step if step > 0 else -step + 1
            item["options"] = _shuffle_options(rng, key, wrong[:3])
            item["explanation"] = wp.word_explanation or wp.explanation
        else:
            item["stem"] = f"{question} Show your complete solution."
            item["answer_key"] = {"acceptable": me.alternates(wp.word_value), "numeric_tolerance": 0.01,
                                  "model_answer": wp.word_explanation or wp.explanation,
                                  "rubric": make_rubric("problem_solving", spec.points)}
            item["explanation"] = wp.word_explanation or wp.explanation
    elif qtype == "hots":
        wrong_value, why = p.distractors[0]
        others = [w for _, w in p.distractors[1:] if w != why]
        options = list(dict.fromkeys([why] + others + ["The classmate's answer is correct.",
                                                       "The classmate rounded the answer too early."]))[:4]
        item["stem"] = (f'A classmate solved the problem "{p.question}" and got {me.fmt(wrong_value)}. '
                        f"Which statement best explains the classmate's error?")
        item["options"] = _shuffle_options(rng, why, [o for o in options if o != why][:3])
        item["explanation"] = (f"The correct answer is {me.fmt(p.answer)}. {p.explanation} "
                               f"The answer {me.fmt(wrong_value)} comes from this error: {why.lower()}.")
    elif qtype == "essay":
        item["stem"] = (f"In a short essay, explain the process of {p.skill or me.topic_label(topic)}. "
                        f"Use this example and justify each step of your solution: {p.question}")
        item["answer_key"] = {"model_answer": f"Answer: {me.fmt(p.answer)}. {p.explanation}",
                              "rubric": make_rubric("essay", spec.points)}
    else:
        return None
    return item


# ------------------------------------------------------------------ reference-material items
def _pick_fact(ctx: TemplateContext, need_sentence_term: bool = False) -> Fact | None:
    pool = [f for f in ctx.facts if f.term.lower() not in ctx.used_facts]
    if need_sentence_term:
        pool = [f for f in pool if re.search(r"\b" + re.escape(f.term) + r"\b", f.sentence, re.I)]
    if not pool:
        return None
    fact = ctx.rng.choice(pool)
    ctx.used_facts.add(fact.term.lower())
    return fact


def _other_terms(ctx: TemplateContext, exclude: str, k: int) -> list[str]:
    pool = [f.term for f in ctx.facts if f.term.lower() != exclude.lower()]
    for _, items in ctx.lists:
        pool += [i for i in items if i.lower() != exclude.lower()]
    pool = list(dict.fromkeys(p for p in pool if p.lower() not in exclude.lower() and exclude.lower() not in p.lower()))
    ctx.rng.shuffle(pool)
    return pool[:k]


def _text_item(spec: Spec, ctx: TemplateContext) -> dict[str, Any] | None:
    rng, qtype = ctx.rng, spec.question_type
    item: dict[str, Any] = {"options": [], "answer_key": {}}
    if qtype == "multiple_choice":
        fact = _pick_fact(ctx)
        if not fact:
            return None
        if spec.cognitive_level in ("remember",) or rng.random() < 0.6:
            wrong = _other_terms(ctx, fact.term, 3)
            if len(wrong) < 2:
                ctx.used_facts.discard(fact.term.lower())
                return None
            item["stem"] = f"Which term refers to {_lower_first(fact.definition)}?"
            item["options"] = _shuffle_options(rng, fact.term, wrong)
        else:
            others = [f.definition for f in ctx.facts if f.term != fact.term]
            rng.shuffle(others)
            if len(others) < 2:
                ctx.used_facts.discard(fact.term.lower())
                return None
            item["stem"] = f"Which statement best describes {fact.term}?"
            item["options"] = _shuffle_options(rng, _cap(fact.definition), [_cap(o) for o in others[:3]])
        item["explanation"] = fact.sentence
    elif qtype == "true_false":
        fact = _pick_fact(ctx, need_sentence_term=True)
        if not fact:
            return None
        truth = rng.random() < 0.5
        statement = fact.sentence
        if not truth:
            alt = _other_terms(ctx, fact.term, 1)
            swapped = _replace_once(fact.sentence, fact.term, alt[0]) if alt else None
            if not swapped:
                truth, swapped = True, fact.sentence
            statement = swapped
        item["stem"] = _cap(statement)
        item["answer_key"] = {"value": truth}
        item["explanation"] = "Correct statement: " + fact.sentence
    elif qtype == "identification":
        fact = _pick_fact(ctx)
        if not fact:
            return None
        item["stem"] = f"What term refers to {_lower_first(fact.definition)}?"
        base = re.sub(r"^(?:the|a|an)\s+", "", fact.term, flags=re.I)
        item["answer_key"] = {"acceptable": list(dict.fromkeys([fact.term, base])), "case_sensitive": False}
        item["explanation"] = fact.sentence
    elif qtype == "fill_blank":
        fact = _pick_fact(ctx, need_sentence_term=True)
        if not fact:
            return None
        stem = _replace_once(fact.sentence, fact.term, "____")
        if not stem:
            return None
        item["stem"] = stem
        item["answer_key"] = {"blanks": [[fact.term]], "case_sensitive": False}
        item["explanation"] = fact.sentence
    elif qtype == "matching":
        pool = [f for f in ctx.facts if f.term.lower() not in ctx.used_facts]
        if len(pool) < 3:
            pool = list(ctx.facts)
        if len(pool) < 3:
            return None
        chosen = rng.sample(pool, min(len(pool), 5))
        for f in chosen:
            ctx.used_facts.add(f.term.lower())
        item["stem"] = "Match each description in Column A with the correct term in Column B."
        chosen_terms = {f.term.lower() for f in chosen}
        extras = [t for t in _other_terms(ctx, chosen[0].term, 10) if t.lower() not in chosen_terms][:1]
        item["answer_key"] = {"pairs": [{"left": _cap(f.definition)[:160], "right": f.term} for f in chosen],
                              "extra_choices": extras}
        item["explanation"] = " ".join(f.sentence for f in chosen)
    elif qtype == "enumeration":
        lists = [(h, i) for h, i in ctx.lists if h.lower() not in ctx.used_facts]
        if not lists:
            return None
        head, items = rng.choice(lists)
        ctx.used_facts.add(head.lower())
        item["stem"] = f"Enumerate what {_lower_first(head)} {'include' if _be(head) == 'are' else 'includes'} (give all {len(items)})."
        item["answer_key"] = {"items": items, "ordered": False}
        item["explanation"] = f"{head}: {', '.join(items)}."
    elif qtype == "short_answer":
        fact = _pick_fact(ctx)
        if not fact:
            return None
        item["stem"] = f"In your own words, explain what {fact.term} is."
        item["answer_key"] = {"model_answer": fact.sentence, "rubric": make_rubric("short_answer", spec.points)}
        item["explanation"] = fact.sentence
    elif qtype in ("essay", "hots", "situational", "problem_solving"):
        if len(ctx.facts) < 2:
            return None
        f1, f2 = rng.sample(ctx.facts, 2)
        if qtype == "essay":
            item["stem"] = (f"Discuss how {f1.term} and {f2.term} are related. Use examples from the lesson to "
                            f"support your answer.")
            kind = "essay"
        elif qtype == "hots":
            swapped = _replace_once(f1.sentence, f1.term, f2.term) or f1.sentence
            item["stem"] = (f'Evaluate this claim: "{swapped}" Is the claim accurate? Justify your answer using '
                            f"what you learned about {f1.term} and {f2.term}.")
            kind = "open"
        elif qtype == "situational":
            item["stem"] = (f"Situation: During a group activity, a classmate says that {f2.term} "
                            f"{_be(f2.term)} {_lower_first(f1.definition)}. "
                            f"How would you respond to your classmate? Explain using concepts from the lesson.")
            kind = "open"
        else:
            verb, obj = parse_competency(spec.competency_text or f"apply {f1.term}")
            item["stem"] = (f"Propose a step-by-step plan that applies your knowledge of {f1.term} to {obj if obj else 'a real problem'} "
                            f"in your school or community. Explain the reasoning behind each step.")
            kind = "problem_solving"
        item["answer_key"] = {"model_answer": f"{f1.sentence} {f2.sentence}", "rubric": make_rubric(kind, spec.points)}
        item["explanation"] = f"{f1.sentence} {f2.sentence}"
    else:
        return None
    return item


# ------------------------------------------------------------------ competency-only items
def _open_item(spec: Spec, ctx: TemplateContext) -> dict[str, Any] | None:
    verb, obj = parse_competency(spec.competency_text or ctx.subject_name or "the lesson")
    qtype = spec.question_type
    templates = {
        "short_answer": (f"{_cap(verb)} {obj}. Answer in two to three sentences.", "short_answer"),
        "essay": (f"Write a well-organized essay in which you {verb} {obj}. Support your ideas with at least two examples.", "essay"),
        "hots": (f"How would you use your understanding of {obj} to solve a real problem in your school or community? "
                 f"Justify your answer.", "open"),
        "situational": (f"Situation: A classmate believes that learning to {verb} {obj} has no use in daily life. "
                        f"How would you respond? Use concepts from the lesson to support your answer.", "open"),
        "problem_solving": (f"Design a simple plan, investigation or solution that applies what you know about {obj}. "
                            f"Describe the steps and explain the expected outcome.", "problem_solving"),
    }
    if qtype not in templates:
        return None
    stem, kind = templates[qtype]
    if spec.difficulty == "difficult" and qtype in ("short_answer", "essay"):
        stem += " Explain why your answer is reasonable."
    return {"stem": stem, "options": [], "answer_key": {"model_answer": "", "rubric": make_rubric(kind, spec.points)},
            "explanation": "", "warnings": ["Add a model answer so grading is consistent."]}


def _scaffold_item(spec: Spec, ctx: TemplateContext) -> dict[str, Any]:
    _, obj = parse_competency(spec.competency_text or ctx.subject_name or "the lesson")
    qtype = spec.question_type
    note = ("Scaffold only: upload or paste reference material, or configure an AI provider, to generate complete "
            "content for this format. Complete the highlighted parts before approving.")
    item: dict[str, Any] = {"options": [], "answer_key": {}, "explanation": "", "needs_completion": True, "warnings": [note]}
    if qtype == "multiple_choice":
        variants = [f"Which of the following statements about {obj} is correct?",
                    f"Which of the following best describes {obj}?",
                    f"Which example best illustrates {obj}?",
                    f"Which of the following is an accurate conclusion about {obj}?",
                    f"Which situation shows a correct application of {obj}?"]
        used = {x.lower() for x in ctx.existing_stems}
        item["stem"] = next((v for v in variants if v.lower() not in used), variants[0])
        item["options"] = [{"text": f"{PLACEHOLDER} {label}", "is_correct": label == "A"} for label in "ABCD"]
    elif qtype == "true_false":
        item["stem"] = f"{PLACEHOLDER} Write a clear true-or-false statement about {obj}."
        item["answer_key"] = {"value": True}
    elif qtype == "identification":
        item["stem"] = f"What term refers to {PLACEHOLDER} (related to {obj})?"
        item["answer_key"] = {"acceptable": [PLACEHOLDER], "case_sensitive": False}
    elif qtype == "fill_blank":
        item["stem"] = f"{PLACEHOLDER} ____ (a sentence about {obj} with one key term removed)."
        item["answer_key"] = {"blanks": [[PLACEHOLDER]], "case_sensitive": False}
    elif qtype == "matching":
        item["stem"] = f"Match each item in Column A with the correct answer in Column B ({obj})."
        item["answer_key"] = {"pairs": [{"left": f"{PLACEHOLDER} {i}", "right": f"{PLACEHOLDER} {chr(64 + i)}"}
                                        for i in range(1, 5)], "extra_choices": []}
    elif qtype == "enumeration":
        item["stem"] = f"Enumerate {PLACEHOLDER} related to {obj}."
        item["answer_key"] = {"items": [f"{PLACEHOLDER} {i}" for i in range(1, 4)], "ordered": False}
    else:  # open types reach here only if templates failed
        item["stem"] = f"{PLACEHOLDER} Write a question about {obj}."
        item["answer_key"] = {"model_answer": "", "rubric": make_rubric("open", spec.points)}
    return item


# ------------------------------------------------------------------ public API
def generate_item(spec: Spec, ctx: TemplateContext, max_tries: int = 4) -> dict[str, Any]:
    is_math = me.is_math_subject(ctx.subject_name) or (
        not ctx.subject_name and me.detect_topic(spec.competency_text) != "integers"
    )
    item: dict[str, Any] | None = None
    strategy = "scaffold"
    for _ in range(max_tries):
        candidate = None
        if is_math:
            candidate, strategy = _math_item(spec, ctx), "math"
        if candidate is None and ctx.reference_text:
            candidate, strategy = _text_item(spec, ctx), "reference"
        if candidate is None:
            candidate, strategy = _open_item(spec, ctx), "competency"
        if candidate is None:
            candidate, strategy = _scaffold_item(spec, ctx), "scaffold"
        item = candidate
        if strategy == "scaffold" or not is_duplicate(candidate["stem"], ctx.existing_stems):
            break
    assert item is not None
    warnings = list(item.get("warnings", []))
    if strategy != "scaffold" and is_duplicate(item["stem"], ctx.existing_stems):
        warnings.append("This item is similar to an existing question; consider regenerating it.")
    if ctx.language and ctx.language.lower() not in ("english", "en"):
        warnings.append(f"The template engine writes in English; translate this item to {ctx.language} or configure an AI provider.")
    ctx.existing_stems.append(item["stem"])
    topic = spec.competency_text or ctx.subject_name or "the lesson"
    return {
        "question_type": spec.question_type,
        "stem": item["stem"],
        "options": item.get("options", []),
        "answer_key": item.get("answer_key", {}),
        "explanation": item.get("explanation", ""),
        "learning_objective": _objective(spec, topic),
        "difficulty": spec.difficulty,
        "cognitive_level": spec.cognitive_level,
        "competency_id": spec.competency_id,
        "competency_text": spec.competency_text,
        "points": spec.points,
        "needs_completion": bool(item.get("needs_completion")),
        "warnings": warnings,
        "source": "template",
        "strategy": strategy,
    }
