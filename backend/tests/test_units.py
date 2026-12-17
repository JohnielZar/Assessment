"""Unit tests for pure logic: security helpers, TOS allocation, answer checking and generators."""
from __future__ import annotations

import random

import pytest

from app.core.rate_limit import SlidingWindowLimiter
from app.core.security import (
    decrypt_secret,
    encrypt_secret,
    hash_password,
    hash_token,
    password_problems,
    verify_password,
)
from app.models import Question, QuestionOption
from app.services.ai import math_engine
from app.services.ai.templates import Spec, TemplateContext, generate_item, make_rubric
from app.services.grading import grade_response, text_match
from app.services.questions import QUESTION_TYPES, is_duplicate, validate_question
from app.services.tos import DEFAULT_COGNITIVE_WEIGHTS, LEVELS, compute_tos, largest_remainder, validate_tos


# ---------------------------------------------------------------- security
def test_password_hash_roundtrip_and_long_passwords():
    h = hash_password("Correct horse 9")
    assert verify_password("Correct horse 9", h)
    assert not verify_password("correct horse 9", h)
    long_pw = "a1" * 60  # > 72 bytes: bcrypt alone would truncate, the prehash must not
    assert verify_password(long_pw, hash_password(long_pw))
    assert not verify_password(long_pw[:-1] + "b", hash_password(long_pw))


@pytest.mark.parametrize("pw,ok", [("short1", False), ("allletters", False), ("12345678", False), ("Valid123", True)])
def test_password_policy(pw, ok):
    assert (password_problems(pw) == []) is ok


def test_token_hash_is_keyed_and_stable():
    assert hash_token("abc") == hash_token("abc")
    assert hash_token("abc") != hash_token("abd")
    assert "abc" not in hash_token("abc")


def test_secret_encryption_roundtrip():
    token = encrypt_secret("sk-test-123")
    assert "sk-test-123" not in token
    assert decrypt_secret(token) == "sk-test-123"


def test_rate_limiter_window():
    lim = SlidingWindowLimiter()
    assert all(lim.hit("k", 3) for _ in range(3))
    assert not lim.hit("k", 3)
    assert lim.hit("other", 3)


# ---------------------------------------------------------------- TOS
def test_largest_remainder_preserves_total():
    rng = random.Random(1)
    for _ in range(200):
        weights = [rng.randint(0, 9) for _ in range(rng.randint(1, 8))]
        if not sum(weights):
            continue
        total = rng.randint(1, 120)
        alloc = largest_remainder(total, weights)
        assert sum(alloc) == total
        assert all(a >= 0 for a in alloc)


def test_compute_tos_reconciles_rows_and_levels():
    rng = random.Random(7)
    for _ in range(100):
        entries = [{"competency_text": f"C{i}", "instructional_hours": rng.randint(1, 10)} for i in range(rng.randint(1, 7))]
        total = rng.randint(5, 80)
        tos = compute_tos(entries, total, DEFAULT_COGNITIVE_WEIGHTS)
        assert tos["errors"] == []
        assert sum(e["total_items"] for e in tos["entries"]) == total
        for e in tos["entries"]:
            assert sum(e[lvl] for lvl in LEVELS) == e["total_items"]
        for lvl in LEVELS:
            assert sum(e[lvl] for e in tos["entries"]) == tos["level_totals"][lvl]
        assert abs(sum(e["weight_percent"] for e in tos["entries"]) - 100) <= 0.1


def test_compute_tos_example_by_hand():
    entries = [{"competency_text": "A", "instructional_hours": 6}, {"competency_text": "B", "instructional_hours": 4}]
    tos = compute_tos(entries, 20, {"remember": 50, "understand": 50, "apply": 0, "analyze": 0, "evaluate": 0, "create": 0})
    a, b = tos["entries"]
    assert (a["weight_percent"], b["weight_percent"]) == (60.0, 40.0)
    assert (a["total_items"], b["total_items"]) == (12, 8)
    assert a["item_placement"] == "1-12" and b["item_placement"] == "13-20"
    assert (a["remember"] + b["remember"], a["understand"] + b["understand"]) == (10, 10)


def test_validate_tos_reports_mismatches():
    tos = {"total_items": 10, "cognitive_weights": DEFAULT_COGNITIVE_WEIGHTS, "entries": [
        {"competency_text": "A", "weight_percent": 70, "total_items": 6, "remember": 6},
        {"competency_text": "B", "weight_percent": 20, "total_items": 3, "remember": 2},
    ]}
    errors = " ".join(validate_tos(tos))
    assert "90.00%" in errors
    assert "add up to 9" in errors
    assert "Row 2" in errors


# ---------------------------------------------------------------- grading
def _q(qtype, key=None, options=None, correct=0):
    q = Question(question_type=qtype, stem="Stem ____", answer_key=key or {})
    for i, t in enumerate(options or []):
        o = QuestionOption(label=chr(65 + i), text=t, is_correct=i == correct, sort_order=i)
        o.id = 100 + i
        q.options.append(o)
    return q


def test_text_match_variants():
    assert text_match("  Photosynthesis ", ["photosynthesis"])[0]
    assert text_match("the denominator", ["denominator"])[0]
    assert text_match("0.5", ["1/2"])[0]
    ok, near = text_match("photosinthesis", ["photosynthesis"])
    assert not ok and near == "photosynthesis"
    assert text_match("Manila", ["manila"], case_sensitive=True)[0] is False


def test_grade_multiple_choice_and_true_false():
    q = _q("multiple_choice", options=["a", "b", "c", "d"], correct=2)
    assert grade_response(q, {"option_id": 102}, 2).score == 2
    assert grade_response(q, {"option_id": 101}, 2).score == 0
    assert grade_response(q, None, 2).status == "auto"
    tf = _q("true_false", {"value": False})
    assert grade_response(tf, {"value": False}, 1).is_correct
    assert grade_response(tf, "tama", 1).is_correct is False


def test_grade_identification_routes_near_miss_to_review():
    q = _q("identification", {"acceptable": ["mitochondrion", "mitochondria"]})
    assert grade_response(q, "Mitochondria", 1).score == 1
    out = grade_response(q, "mitochondrian", 1)
    assert out.status == "needs_review" and out.score == 0
    assert grade_response(q, "nucleus", 1).status == "auto"


def test_grade_partial_credit_formats():
    fb = _q("fill_blank", {"blanks": [["3"], ["4"]]})
    assert grade_response(fb, ["3", "5"], 2).score == 1
    m = _q("matching", {"pairs": [{"left": "a", "right": "1"}, {"left": "b", "right": "2"}]})
    assert grade_response(m, {"0": "1", "1": "1"}, 4).score == 2
    en = _q("enumeration", {"items": ["red", "blue|azure", "yellow"]})
    assert grade_response(en, ["Azure", "red", "green"], 3).score == 2
    assert grade_response(en, ["red", "red"], 3).score == 1  # duplicates are not double-counted


def test_open_ended_answers_are_never_auto_finalized():
    essay = _q("essay", {"model_answer": "x", "rubric": [{"name": "c", "max_points": 5}]})
    out = grade_response(essay, {"text": "A long answer"}, 5)
    assert out.status == "needs_review" and out.score is None
    sa = _q("short_answer", {"acceptable": ["cell"]})
    assert grade_response(sa, {"text": "Cell"}, 1).score == 1
    assert grade_response(sa, {"text": "a unit"}, 1).status == "needs_review"
    ps = _q("problem_solving", {"acceptable": ["60"], "numeric_tolerance": 0})
    assert grade_response(ps, {"text": "180/3 = 60"}, 4).score == 4
    assert grade_response(ps, {"text": "it is 70"}, 4).status == "needs_review"


# ---------------------------------------------------------------- generators
def test_math_engine_produces_distinct_options():
    rng = random.Random(3)
    for topic in math_engine.TOPICS:
        for diff in ("easy", "moderate", "difficult"):
            for _ in range(10):
                p = math_engine.make_problem(topic, diff, rng)
                values = [p.answer] + [d for d, _ in p.distractors]
                assert len(set(values)) == 4, (topic, diff, values)


REFERENCE = (
    "Photosynthesis is the process by which green plants make food using sunlight. "
    "Chlorophyll is the green pigment that captures light energy. "
    "The stomata are tiny openings that allow gas exchange in leaves. "
    "Respiration is the process that releases energy from food. "
    "The parts of a flower include the petals, sepals, stamen and pistil."
)


@pytest.mark.parametrize("subject,competency,ref", [
    ("Science", "Describes the process of photosynthesis.", REFERENCE),
    ("Mathematics", "Solves problems involving percent.", ""),
    ("Araling Panlipunan", "Explains the importance of natural resources.", ""),
])
def test_template_generator_outputs_valid_items_for_every_type(subject, competency, ref):
    ctx = TemplateContext(subject_name=subject, grade_name="Grade 7", reference_text=ref, rng=random.Random(11))
    for qtype in QUESTION_TYPES:
        for diff in ("easy", "difficult"):
            spec = Spec(question_type=qtype, difficulty=diff, cognitive_level="apply", competency_id=None,
                        competency_text=competency, points=2)
            item = generate_item(spec, ctx)
            errors = validate_question(item, allow_placeholders=True)
            assert errors == [], (qtype, diff, errors, item)
            assert item["question_type"] == qtype
            assert item["source"] == "template"


def test_rubric_points_add_up():
    for pts in (1, 2, 4, 5, 10):
        rubric = make_rubric("essay", pts)
        assert abs(sum(c["max_points"] for c in rubric) - pts) < 1e-9


def test_duplicate_detection():
    assert is_duplicate("What is the capital of the Philippines?", ["what is the capital of the philippines"])
    assert not is_duplicate("What is photosynthesis?", ["Name the parts of a flower."])


def test_validate_question_rejects_bad_keys():
    assert validate_question({"question_type": "multiple_choice", "stem": "Pick one", "points": 1,
                              "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": True}]})
    assert validate_question({"question_type": "fill_blank", "stem": "No blank here", "points": 1,
                              "answer_key": {"blanks": [["x"]]}})
    assert validate_question({"question_type": "true_false", "stem": "Sky is blue", "points": 1,
                              "answer_key": {"value": True}}) == []


# ---------------------------------------------------------------- template engine wording and topic detection
def test_competency_verbs_read_naturally():
    from app.services.ai.templates import parse_competency

    def objective(text: str) -> str:
        verb, obj = parse_competency(text)
        return f"Learners can {verb} {obj}."

    assert objective("Performs the four fundamental operations on integers and solves problems involving them.") == \
        "Learners can perform the four fundamental operations on integers and solve problems involving them."
    assert objective("Identifies the parts of a cell and describes their functions.") == \
        "Learners can identify the parts of a cell and describe their functions."
    assert objective("Represents, compares and performs operations on fractions.") == \
        "Learners can represent, compare and perform operations on fractions."
    assert objective("Solves problems involving percent, such as discounts.") == \
        "Learners can solve problems involving percent, such as discounts."
    assert objective("Fractions in daily life") == "Learners can explain fractions in daily life."


def test_topic_detection_uses_whole_words():
    from app.services.ai.math_engine import detect_topic

    assert detect_topic("Performs the four fundamental operations on integers") == "integers"  # 'operations' is not 'ratio'
    assert detect_topic("Solves problems involving ratio and proportion") == "ratio"
    assert detect_topic("Solves linear equations in one variable using inverse operations.") == "equations"
    assert detect_topic("Finds the mean, median and mode of ungrouped data") == "statistics"
    assert detect_topic("Computes discounts and sales tax (%)") == "percent"


def test_word_problem_answers_and_explanations_agree():
    import random

    from app.services.ai.math_engine import fmt, make_problem

    for seed in range(60):
        rng = random.Random(seed)
        for topic in ("integers", "ratio", "fractions", "percent", "area"):
            for diff in ("easy", "moderate", "difficult"):
                p = make_problem(topic, diff, rng)
                if p.word_question and p.word_explanation:
                    assert fmt(p.word_value) in p.word_explanation, (topic, diff, p.word_question, p.word_explanation)
                assert fmt(p.answer) not in {fmt(v) for v, _ in p.distractors}


def test_situational_math_items_have_one_correct_distinct_option():
    import random

    from app.services.ai.templates import Spec, TemplateContext, generate_item

    for seed in range(40):
        ctx = TemplateContext(rng=random.Random(seed), subject_name="Mathematics", existing_stems=[])
        item = generate_item(Spec(question_type="situational", difficulty="moderate", cognitive_level="apply",
                                  competency_id=None, competency_text="Performs operations on integers.", points=2), ctx)
        texts = [o["text"] for o in item["options"]]
        assert len(texts) == len(set(texts)) == 4
        assert sum(o["is_correct"] for o in item["options"]) == 1


def test_cors_origins_accept_comma_separated_and_json(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("CORS_ORIGINS", "http://a.example, http://b.example")
    assert Settings().cors_origins == ["http://a.example", "http://b.example"]
    monkeypatch.setenv("CORS_ORIGINS", '["http://c.example"]')
    assert Settings().cors_origins == ["http://c.example"]


def test_production_settings_reject_development_defaults():
    from app.core.config import Settings

    problems = Settings(environment="production", cookie_secure=False).validate_for_production()
    joined = " ".join(problems)
    assert "SECRET_KEY" in joined and "COOKIE_SECURE" in joined and "DATABASE_URL" in joined
    ok = Settings(
        environment="production",
        cookie_secure=True,
        secret_key="x" * 40,
        database_url="postgresql+psycopg://u:strong-password@db:5432/assessify",
    )
    assert ok.validate_for_production() == []
