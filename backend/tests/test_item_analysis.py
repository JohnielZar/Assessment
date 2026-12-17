"""Item analysis against a small data set computed by hand.

Ten examinees answer three multiple-choice items (key = option A). Correctness matrix:

    learner  Q1 Q2 Q3  total
    s0        1  1  1   3
    s1        1  1  1   3
    s2        1  1  0   2
    s3        1  0  1   2
    s4        1  1  0   2
    s5        1  0  0   1
    s6        0  1  0   1
    s7        1  0  0   1
    s8        0  0  0   0
    s9        0  0  0   0

Group size = round(0.27 x 10) = 3. Upper = s0, s1, s2. Lower = s7, s8, s9 (ties broken by attempt order).
    Q1: p = 7/10 = 0.70; D = 3/3 - 1/3 = 0.667
    Q2: p = 5/10 = 0.50; D = 3/3 - 0/3 = 1.000
    Q3: p = 3/10 = 0.30; D = 2/3 - 0/3 = 0.667
    KR-20 = 3/2 x (1 - 0.67 / 1.05) = 0.543
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.models import (
    Assessment,
    AssessmentQuestion,
    ExaminationAssignment,
    ExaminationAttempt,
    Question,
    QuestionOption,
    StudentAnswer,
)
from app.services.grading import grade_attempt
from app.services.item_analysis import analyze

MATRIX = [(1, 1, 1), (1, 1, 1), (1, 1, 0), (1, 0, 1), (1, 1, 0), (1, 0, 0), (0, 1, 0), (1, 0, 0), (0, 0, 0), (0, 0, 0)]
Q1_WRONG = {6: "B", 8: "B", 9: "C"}


def _build(db, world, matrix):
    questions = []
    for n in range(3):
        q = Question(owner_id=world.teacher.id, school_id=world.school.id, question_type="multiple_choice",
                     stem=f"Item number {n + 1}?", competency_id=world.competencies[0].id, difficulty="moderate")
        for i, label in enumerate("ABCD"):
            q.options.append(QuestionOption(label=label, text=f"Option {label}", is_correct=label == "A", sort_order=i))
        db.add(q)
        questions.append(q)
    db.flush()
    a = Assessment(owner_id=world.teacher.id, school_id=world.school.id, title="Hand-computed", status="published",
                   passing_percentage=60)
    a.items = [AssessmentQuestion(question_id=q.id, sort_order=i) for i, q in enumerate(questions)]
    db.add(a)
    db.flush()
    asg = ExaminationAssignment(assessment_id=a.id, class_id=world.cls.id)
    db.add(asg)
    db.flush()
    for s_idx, row in enumerate(matrix):
        att = ExaminationAttempt(assessment_id=a.id, assignment_id=asg.id, student_id=world.students[s_idx].id,
                                 status="submitted", submitted_at=datetime.now(timezone.utc),
                                 question_order=[q.id for q in questions])
        db.add(att)
        db.flush()
        for q_idx, (q, ok) in enumerate(zip(questions, row)):
            opts = {o.label: o.id for o in q.options}
            label = "A" if ok else (Q1_WRONG.get(s_idx, "B") if q_idx == 0 else "B")
            att.answers.append(StudentAnswer(attempt_id=att.id, question_id=q.id, response={"option_id": opts[label]}))
        db.flush()
        grade_attempt(db, att)
    db.commit()
    return a


def test_difficulty_discrimination_and_distractors_match_hand_calculation(db, world):
    a = _build(db, world, MATRIX)
    result = analyze(db, a)
    items = result["items"]
    assert [it["difficulty_index"] for it in items] == [0.7, 0.5, 0.3]
    assert [it["discrimination_index"] for it in items] == [0.667, 1.0, 0.667]
    assert [it["upper_correct"] for it in items] == [3, 3, 2]
    assert [it["lower_correct"] for it in items] == [1, 0, 0]
    assert items[0]["difficulty_label"] == "Moderate" and items[2]["difficulty_label"] == "Moderate"
    q1 = {d["label"]: d for d in items[0]["distractors"]}
    assert (q1["A"]["count"], q1["B"]["count"], q1["C"]["count"], q1["D"]["count"]) == (7, 2, 1, 0)
    assert q1["B"]["percent"] == 20.0
    assert "non_functioning" in q1["D"]["flags"]
    assert "most_common_incorrect" in q1["B"]["flags"]
    summary = result["summary"]
    assert summary["n_examinees"] == 10 and summary["group_size"] == 3
    assert summary["raw_scores"]["mean"] == 1.5 and summary["raw_scores"]["max"] == 3 and summary["raw_scores"]["min"] == 0
    assert summary["kr20"] == pytest.approx(0.543, abs=0.001)
    assert any("Small sample" in w for w in result["warnings"])
    assert "27%" in result["method"]


def test_too_few_examinees_withholds_indices(db, world):
    a = _build(db, world, MATRIX[:5])
    result = analyze(db, a)
    assert all(it["difficulty_index"] is None and it["discrimination_index"] is None for it in result["items"])
    assert any("At least 10" in w for w in result["warnings"])
    assert all(it["recommendation"] == "insufficient_data" for it in result["items"])
    # option counts stay visible, but no distractor is judged (non-functioning etc.) on so few responses
    assert all(d["flags"] == [] for it in result["items"] for d in (it["distractors"] or []))
    assert sum(d["count"] for d in result["items"][0]["distractors"]) == 5
    assert result["summary"]["distractor_effectiveness"] is None
    assert result["summary"]["kr20"] is None


def test_item_analysis_endpoint_persists_results(db, world):
    a = _build(db, world, MATRIX)
    api = world.api(world.teacher)
    r = api.get(f"/analytics/item-analysis/{a.id}")
    assert r.status_code == 200
    from app.models import ItemAnalysisResult

    assert db.query(ItemAnalysisResult).filter_by(assessment_id=a.id).count() == 3


def test_class_analytics_and_recommendations_require_review(db, world):
    _build(db, world, MATRIX)
    api = world.api(world.teacher)
    data = api.get(f"/analytics/classes/{world.cls.id}").json()
    assert data["summary"]["enrolled"] == 12
    assert data["competencies"][0]["level"] in ("Mastered", "Developing", "Needs additional support")
    labels = {lr["level"] for lr in data["learners"] if lr["level"]}
    assert labels <= {"Mastered", "Developing", "Needs additional support"}
    gen = api.post(f"/analytics/classes/{world.cls.id}/interventions/generate").json()
    assert gen["created"] > 0
    assert all(item["status"] == "pending_review" for item in gen["items"])
    assert all(item["evidence"] for item in gen["items"])
    # generating again does not duplicate pending recommendations
    assert api.post(f"/analytics/classes/{world.cls.id}/interventions/generate").json()["created"] == 0
    rec = gen["items"][0]
    r = api.put(f"/analytics/interventions/{rec['id']}", json={"status": "approved", "teacher_notes": "Agreed."})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    # learners only ever see approved recommendations
    student_idx = next((i for i, s in enumerate(world.students) if s.id == rec["student_id"]), None)
    if student_idx is not None:
        perf = world.api(world.student_users[student_idx].username).get("/student/performance").json()
        assert all(x["status"] in ("approved", "completed") for x in perf["recommendations"])
