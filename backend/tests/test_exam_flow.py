"""End-to-end examination workflow at the API level: publish, take, autosave, submit, grade, release."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from app.models import ExaminationAttempt, InterventionRecommendation
from tests.conftest import publish_exam


def _answers_for(payload, correct=True):
    """Build responses from the learner payload (the learner view never contains keys)."""
    by_stem = {
        "What is 2 + 3?": "5", "What is 4 x 3?": "12",
    }
    out = []
    for q in payload["questions"]:
        kind = q["response_kind"]
        if kind == "option":
            target = by_stem.get(q["stem"])
            choice = next(o for o in q["options"] if (o["text"] == target) == correct)
            resp = {"option_id": choice["id"]}
        elif kind == "true_false":
            resp = {"value": correct}
        elif kind == "short_text":
            resp = "sum" if correct else "product"
        elif kind == "blanks":
            resp = ["6" if correct else "7"]
        elif kind == "matching":
            resp = {"0": "one", "1": "two"} if correct else {"0": "two", "1": "one"}
        elif kind == "list":
            resp = ["2", "4"] if correct else ["1"]
        else:
            resp = {"text": "Changing the order of addends does not change the sum."}
        out.append({"question_id": q["id"], "response": resp})
    return out


def test_full_exam_lifecycle(world, db):
    teacher = world.api(world.teacher)
    exam = publish_exam(teacher, world, randomize_questions=True, randomize_options=True)
    student = world.api(world.student_users[0].username)

    cards = student.get("/student/exams").json()
    assert [c["state"] for c in cards if c["assessment_id"] == exam["id"]] == ["available"]

    payload = student.post(f"/student/exams/{exam['id']}/start").json()
    blob = json.dumps(payload)
    assert "is_correct" not in blob and "answer_key" not in blob and "acceptable" not in blob
    assert payload["remaining_seconds"] <= 30 * 60

    # starting again resumes the same attempt (refresh-safe)
    again = student.post(f"/student/exams/{exam['id']}/start").json()
    assert again["attempt_id"] == payload["attempt_id"]

    answers = _answers_for(payload, correct=True)
    r = student.put(f"/student/attempts/{payload['attempt_id']}/answers", json={"answers": answers[:3]})
    assert r.status_code == 200 and r.json()["saved"] == 3
    resumed = student.get(f"/student/attempts/{payload['attempt_id']}").json()
    assert len(resumed["answers"]) == 3

    r = student.post(f"/student/attempts/{payload['attempt_id']}/submit", json={"answers": answers})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "needs_review"  # the essay waits for the teacher

    # duplicate submission is idempotent and does not create a second attempt
    r2 = student.post(f"/student/attempts/{payload['attempt_id']}/submit", json={"answers": answers})
    assert r2.status_code == 200
    assert db.query(ExaminationAttempt).filter_by(student_id=world.students[0].id).count() == 1

    # cannot change answers after submission
    r3 = student.put(f"/student/attempts/{payload['attempt_id']}/answers", json={"answers": answers[:1]})
    assert r3.status_code == 409

    # the teacher is notified with a link to the grading page (frontend route /grading/:attemptId)
    links = [n["link"] for n in teacher.get("/notifications").json()["items"]]
    assert f"/grading/{payload['attempt_id']}" in links

    # teacher grades the essay; result becomes final
    queue = teacher.get("/grading/queue").json()
    assert queue["counts"]["needs_review"] == 1
    detail = teacher.get(f"/grading/attempts/{payload['attempt_id']}").json()
    essay = next(q for q in detail["questions"] if q["question_type"] == "essay")
    assert essay["needs_review"] and essay["score"] is None
    sug = teacher.post(f"/grading/answers/{essay['answer_id']}/suggest").json()
    assert sug["suggested_score"] is not None
    still = teacher.get(f"/grading/attempts/{payload['attempt_id']}").json()
    assert still["result"]["is_final"] is False  # a suggestion never finalizes a grade

    too_high = teacher.put(f"/grading/answers/{essay['answer_id']}", json={"score": 6})
    assert too_high.status_code == 422
    bad_rubric = teacher.put(f"/grading/answers/{essay['answer_id']}",
                             json={"score": 4, "rubric_scores": {"Content": 3, "Clarity": 2}})
    assert bad_rubric.status_code == 422
    ok = teacher.put(f"/grading/answers/{essay['answer_id']}",
                     json={"score": 5, "rubric_scores": {"Content": 3, "Clarity": 2}, "feedback": "Well explained."})
    assert ok.status_code == 200, ok.text
    result = ok.json()["result"]
    assert result["pending_items"] == 0
    assert result["total_score"] == result["max_score"] == 14
    assert result["percentage"] == 100 and result["passed"] is True

    # results are visible to the learner (immediate release) with per-question feedback
    res = student.get(f"/student/results/{payload['attempt_id']}").json()
    assert res["result"]["percentage"] == 100
    assert any(q.get("feedback") == "Well explained." for q in res["questions"])
    assert res["competencies"]


def test_override_of_automatic_score_requires_reason(world):
    teacher = world.api(world.teacher)
    exam = publish_exam(teacher, world, question_ids=[world.questions[0].id, world.questions[3].id])
    student = world.api(world.student_users[1].username)
    payload = student.post(f"/student/exams/{exam['id']}/start").json()
    student.post(f"/student/attempts/{payload['attempt_id']}/submit",
                 json={"answers": _answers_for(payload, correct=False)})
    detail = teacher.get(f"/grading/attempts/{payload['attempt_id']}").json()
    ident = next(q for q in detail["questions"] if q["question_type"] == "identification")
    assert teacher.put(f"/grading/answers/{ident['answer_id']}", json={"score": 1}).status_code == 422
    r = teacher.put(f"/grading/answers/{ident['answer_id']}", json={"score": 1, "override_reason": "Accepted synonym."})
    assert r.status_code == 200
    audit = world.api(world.admin).get("/audit-logs?action=grading.answer_graded").json()
    assert audit["total"] >= 1


def test_manual_release_hides_results_until_released(world):
    teacher = world.api(world.teacher)
    exam = publish_exam(teacher, world, question_ids=[world.questions[0].id], results_release="manual")
    student = world.api(world.student_users[2].username)
    payload = student.post(f"/student/exams/{exam['id']}/start").json()
    student.post(f"/student/attempts/{payload['attempt_id']}/submit", json={"answers": _answers_for(payload)})
    hidden = student.get(f"/student/results/{payload['attempt_id']}").json()
    assert hidden.get("result") is None or hidden.get("released") is False
    assert "answer_key" not in json.dumps(hidden)
    assert teacher.post(f"/assessments/{exam['id']}/release-results").status_code == 200
    shown = student.get(f"/student/results/{payload['attempt_id']}").json()
    assert shown["result"]["percentage"] == 100


def test_attempt_limit_and_closed_window(world):
    teacher = world.api(world.teacher)
    exam = publish_exam(teacher, world, question_ids=[world.questions[0].id], max_attempts=1)
    student = world.api(world.student_users[3].username)
    payload = student.post(f"/student/exams/{exam['id']}/start").json()
    student.post(f"/student/attempts/{payload['attempt_id']}/submit", json={"answers": []})
    assert student.post(f"/student/exams/{exam['id']}/start").status_code == 409

    closed = teacher.post("/assessments", json={"title": "Closed exam", "subject_id": world.subject.id}).json()
    teacher.post(f"/assessments/{closed['id']}/items", json={"question_ids": [world.questions[0].id]})
    past = datetime.now(timezone.utc) - timedelta(days=2)
    teacher.post(f"/assessments/{closed['id']}/assignments", json={
        "class_id": world.cls.id, "available_from": past.isoformat(),
        "available_until": (past + timedelta(hours=1)).isoformat()})
    teacher.post(f"/assessments/{closed['id']}/publish")
    assert student.post(f"/student/exams/{closed['id']}/start").status_code == 403


def test_server_side_deadline_auto_submits(world, db):
    teacher = world.api(world.teacher)
    exam = publish_exam(teacher, world, question_ids=[world.questions[0].id, world.questions[2].id])
    student = world.api(world.student_users[4].username)
    payload = student.post(f"/student/exams/{exam['id']}/start").json()
    att = db.get(ExaminationAttempt, payload["attempt_id"])
    att.deadline_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.commit()
    r = student.put(f"/student/attempts/{payload['attempt_id']}/answers",
                    json={"answers": _answers_for(payload)})
    assert r.status_code == 409
    db.expire_all()
    att = db.get(ExaminationAttempt, payload["attempt_id"])
    assert att.status in ("graded", "needs_review") and att.auto_submitted


def test_questions_lock_after_attempts_exist(world):
    teacher = world.api(world.teacher)
    exam = publish_exam(teacher, world, question_ids=[world.questions[0].id])
    student = world.api(world.student_users[6].username)
    student.post(f"/student/exams/{exam['id']}/start")
    r = teacher.post(f"/assessments/{exam['id']}/items", json={"question_ids": [world.questions[1].id]})
    assert r.status_code == 409


def test_publish_requires_items_and_assignment(world):
    teacher = world.api(world.teacher)
    a = teacher.post("/assessments", json={"title": "Empty exam"}).json()
    r = teacher.post(f"/assessments/{a['id']}/publish")
    assert r.status_code in (409, 422)


def test_learner_sees_only_approved_recommendations_in_learner_wording(world, db):
    teacher = world.api(world.teacher)
    target = world.students[0]
    rec = InterventionRecommendation(
        class_id=world.cls.id, student_id=target.id, competency_id=world.competencies[0].id, rec_type="remediation",
        recommendation="Provide targeted remediation in a small group.", evidence="Scored 2 of 6 on the competency (33%).",
        activities=["Re-teach with manipulatives."], status="pending_review", generated_by="system")
    db.add(rec)
    db.commit()
    student = world.api(world.student_users[0].username)

    # recommendations awaiting teacher review are never shown to learners
    assert student.get("/student/dashboard").json()["recommendations"] == []
    assert student.get("/student/performance").json()["recommendations"] == []

    r = teacher.put(f"/analytics/interventions/{rec.id}", json={"status": "approved", "teacher_notes": "See me on Friday."})
    assert r.status_code == 200, r.text
    for path in ("/student/dashboard", "/student/performance"):
        recs = student.get(path).json()["recommendations"]
        assert len(recs) == 1, path
        shown = recs[0]
        blob = json.dumps(shown)
        assert shown["label"] == "Keep practising"
        assert shown["teacher_notes"] == "See me on Friday."
        assert "33%" not in blob and "small group" not in blob and "Re-teach" not in blob  # teacher-facing text stays private
        assert shown["evidence"] == ""

    # another learner never sees it
    other = world.api(world.student_users[1].username)
    assert other.get("/student/dashboard").json()["recommendations"] == []
