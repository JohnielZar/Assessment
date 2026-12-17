"""Question bank, AI generator (template fallback), TOS, learner import, reports and settings via the API."""
from __future__ import annotations

import csv
import io

import pytest
from openpyxl import load_workbook

from tests.conftest import publish_exam


# ---------------------------------------------------------------- question bank
def test_question_crud_validation_and_usage(world):
    t = world.api(world.teacher)
    bad = t.post("/questions", json={"question_type": "multiple_choice", "stem": "Pick the even number",
                                     "options": [{"text": "1"}, {"text": "3"}]})
    assert bad.status_code == 422
    r = t.post("/questions", json={"question_type": "multiple_choice", "stem": "Pick the even number",
                                   "options": [{"text": "1"}, {"text": "4", "is_correct": True}, {"text": "7"}],
                                   "subject_id": world.subject.id, "tags": ["parity"], "difficulty": "easy"})
    assert r.status_code == 201, r.text
    qid = r.json()["id"]
    listing = t.get("/questions?q=even&difficulty=easy").json()
    assert any(q["id"] == qid for q in listing["items"])
    upd = t.put(f"/questions/{qid}", json={"question_type": "multiple_choice", "stem": "Pick the even number below",
                                           "options": [{"text": "1"}, {"text": "4", "is_correct": True}, {"text": "9"}]})
    assert upd.status_code == 200 and upd.json()["stem"].endswith("below")
    publish_exam(t, world, question_ids=[qid])
    usage = t.get(f"/questions/{qid}/usage").json()
    assert len(usage) == 1 or len(usage.get("assessments", [])) == 1
    assert t.post(f"/questions/{qid}/archive").status_code == 200


def test_question_export_import_roundtrip(world):
    t = world.api(world.teacher)
    exported = t.get("/questions/export?format=json")
    assert exported.status_code == 200
    data = exported.content
    preview = t.post("/questions/import", data={"dry_run": "true"}, files={"file": ("bank.json", data, "application/json")})
    assert preview.status_code == 200, preview.text
    assert preview.json()["valid"] == len(world.questions)
    done = t.post("/questions/import", data={"dry_run": "false"}, files={"file": ("bank.json", data, "application/json")})
    assert done.status_code == 200
    assert t.get("/questions?page_size=100").json()["total"] == 2 * len(world.questions)


def test_csv_export_neutralizes_formulas(world, db):
    from app.models import Question

    q = db.get(Question, world.questions[0].id)
    q.stem = "=HYPERLINK(\"http://evil\")"
    db.commit()
    text = world.api(world.teacher).get("/questions/export?format=csv").text
    assert "=HYPERLINK" not in text.replace("'=HYPERLINK", "")


def test_csv_export_import_keeps_text_that_starts_like_a_formula(world, db):
    from app.models import Question

    q = db.get(Question, world.questions[0].id)
    q.stem = "-3 + 5 = ____ ?"
    db.commit()
    t = world.api(world.teacher)
    csv_bytes = t.get(f"/questions/export?format=csv&ids={q.id}").content
    assert b"'-3 + 5" in csv_bytes  # escaped for spreadsheets
    r = t.post("/questions/import", data={"dry_run": "false"}, files={"file": ("bank.csv", csv_bytes, "text/csv")})
    assert r.status_code == 200, r.text
    stems = [i["stem"] for i in t.get("/questions?page_size=100&search=3 %2B 5").json()["items"]]
    assert stems.count("-3 + 5 = ____ ?") == 2  # original and re-imported copy, without the escape


# ---------------------------------------------------------------- AI generator (no API key configured)
def test_generator_falls_back_to_templates_and_saves(world):
    t = world.api(world.teacher)
    status_ = t.get("/ai/status").json()
    assert status_["provider"] == "template"
    body = {"title": "Generated quiz", "subject_id": world.subject.id, "grade_level_id": world.grade.id, "quarter": 1,
            "competency_ids": [c.id for c in world.competencies],
            "type_counts": {"multiple_choice": 4, "true_false": 2, "identification": 1, "matching": 1,
                            "fill_blank": 1, "enumeration": 1, "short_answer": 1, "essay": 1, "problem_solving": 1,
                            "situational": 1, "hots": 1},
            "difficulty": {"easy": 30, "moderate": 50, "difficult": 20}, "seed": 42,
            "reference_text": "A prime number is a whole number greater than 1 with exactly two factors. "
                              "An even number is a number divisible by 2. The sum is the result of addition."}
    r = t.post("/ai/generate", json=body)
    assert r.status_code == 200, r.text
    gen = r.json()
    assert gen["provider"] == "template"
    assert len(gen["items"]) == 15
    assert "not officially validated" in gen["disclaimer"].lower() or "review" in gen["disclaimer"].lower()
    types = {it["question_type"] for it in gen["items"]}
    assert len(types) == 11
    stems = [it["stem"] for it in gen["items"]]
    assert len(set(stems)) == len(stems)
    # regenerate one item
    regen = t.post("/ai/regenerate", json={"spec": {"question_type": "multiple_choice", "difficulty": "easy",
                                                     "cognitive_level": "remember",
                                                     "competency_id": world.competencies[0].id, "points": 1},
                                           "request": body, "existing_stems": stems})
    assert regen.status_code == 200, regen.text
    # save only complete items; items that still need completion are rejected with a clear message
    complete = [it for it in gen["items"] if not it.get("needs_completion")]
    saved = t.post("/ai/save", json={"items": complete, "subject_id": world.subject.id, "create_assessment": True,
                                     "assessment": {"title": "Generated quiz draft"}})
    assert saved.status_code == 201, saved.text
    assert saved.json()["assessment_id"]
    incomplete = [it for it in gen["items"] if it.get("needs_completion")]
    if incomplete:
        assert t.post("/ai/save", json={"items": incomplete[:1]}).status_code == 422


def test_generation_is_deterministic_with_seed(world):
    t = world.api(world.teacher)
    body = {"title": "Seeded", "competency_text": "Solves problems involving percent.", "subject_id": world.subject.id,
            "type_counts": {"multiple_choice": 3}, "seed": 7}
    a = t.post("/ai/generate", json=body).json()
    b = t.post("/ai/generate", json=body).json()
    assert [i["stem"] for i in a["items"]] == [i["stem"] for i in b["items"]]


def test_invalid_generation_requests_are_rejected(world):
    t = world.api(world.teacher)
    assert t.post("/ai/generate", json={"title": "x", "type_counts": {"riddle": 2}}).status_code == 422
    assert t.post("/ai/generate", json={"title": "Okay title", "type_counts": {"essay": 1},
                                        "difficulty": {"easy": 90, "moderate": 50}}).status_code == 422


def test_assistant_tasks_run_without_ai_key(world):
    t = world.api(world.teacher)
    tasks = t.get("/ai/assistant/tasks").json()
    codes = {x["task"] for x in tasks["tasks"]}
    for task in ("create_rubric", "remediation_activities", "improve_question", "generate_quiz"):
        assert task in codes
        body = {"task": task, "message": "Fractions", "subject_id": world.subject.id,
                "competency_id": world.competencies[0].id, "question_id": world.questions[0].id, "count": 3}
        r = t.post("/ai/assistant", json=body)
        assert r.status_code == 200, (task, r.text)
        assert r.json()["provider"] == "template"


def test_ai_keys_are_never_returned(world):
    admin = world.api(world.admin)
    r = admin.put("/settings/ai/keys", json={"provider": "openai", "api_key": "sk-test-secret-value-123"})
    assert r.status_code == 200, r.text
    status_ = admin.get("/settings/ai/status").text
    settings_dump = admin.get("/settings").text
    assert "sk-test-secret-value-123" not in status_ + settings_dump


# ---------------------------------------------------------------- TOS
def test_tos_compute_save_and_export(world):
    t = world.api(world.teacher)
    entries = [{"competency_id": c.id, "competency_text": c.description, "instructional_hours": h}
               for c, h in zip(world.competencies, (3, 2))]
    computed = t.post("/tos/compute", json={"entries": entries, "total_items": 25}).json()
    assert computed["errors"] == []
    assert sum(e["total_items"] for e in computed["entries"]) == 25
    r = t.post("/tos", json={"title": "Quarter 1 TOS", "subject_id": world.subject.id, "grade_level_id": world.grade.id,
                             "quarter": 1, "total_items": 25, "entries": computed["entries"]})
    assert r.status_code == 201, r.text
    bp = r.json()
    bad_entries = [dict(e) for e in computed["entries"]]
    bad_entries[0]["remember"] += 1
    bad = t.put(f"/tos/{bp['id']}", json={"title": "Quarter 1 TOS", "total_items": 25, "entries": bad_entries})
    assert bad.status_code == 422
    for fmt, magic in (("pdf", b"%PDF"), ("xlsx", b"PK")):
        out = t.get(f"/reports/tos/{bp['id']}?format={fmt}")
        assert out.status_code == 200 and out.content.startswith(magic)


# ---------------------------------------------------------------- learners
def test_learner_registration_and_bulk_import(world):
    t = world.api(world.teacher)
    r = t.post("/learners", json={"lrn": "123456789012", "first_name": "Juan", "last_name": "Dela Cruz",
                                  "create_account": True, "class_id": world.cls.id})
    assert r.status_code == 201, r.text
    assert r.json()["username"] == "123456789012" and r.json()["temporary_password"]
    dup = t.post("/learners", json={"lrn": "123456789012", "first_name": "Juan", "last_name": "Again"})
    assert dup.status_code == 409
    assert t.post("/learners", json={"lrn": "12AB", "first_name": "Bad", "last_name": "Lrn"}).status_code == 422

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["lrn", "last_name", "first_name", "middle_name", "sex"])
    w.writerow(["200000000001", "Santos", "Maria", "", "F"])
    w.writerow(["200000000002", "Reyes", "Jose", "", "M"])
    w.writerow(["bad-lrn", "Cruz", "Pedro", "", "M"])
    data = buf.getvalue().encode()
    preview = t.post("/learners/import", data={"dry_run": "true", "class_id": str(world.cls.id)},
                     files={"file": ("learners.csv", data, "text/csv")}).json()
    assert preview["valid"] == 2 and len(preview["errors"]) == 1
    rows_ok = "\n".join(data.decode().splitlines()[:3]).encode()
    done = t.post("/learners/import", data={"dry_run": "false", "class_id": str(world.cls.id), "create_accounts": "true"},
                  files={"file": ("learners.csv", rows_ok, "text/csv")})
    assert done.status_code == 200, done.text
    roster = t.get(f"/classes/{world.cls.id}/students").json()
    assert {"200000000001", "200000000002"} <= {s["lrn"] for s in roster}
    assert t.get("/learners?q=Santos").json()["total"] == 1


def test_upload_rejects_disguised_files(world):
    t = world.api(world.teacher)
    r = t.post("/files/images", files={"file": ("x.png", b"<script>alert(1)</script>", "image/png")})
    assert r.status_code in (415, 422)
    png = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    r = t.post("/files/images", files={"file": ("ok.png", png, "image/png")})
    assert r.status_code == 201
    url = r.json()["url"].removeprefix("/api")
    # same school (including learners, who see images inside their examinations) can read it
    assert world.api(world.student_users[0].username).get(url).status_code == 200
    assert world.api(world.admin).get(url).status_code == 200
    # another school cannot, and cannot tell whether the id exists
    assert world.api(world.outsider).get(url).status_code == 404


# ---------------------------------------------------------------- reports
@pytest.mark.parametrize("report", ["exam_results", "item_analysis", "assessment_summary"])
def test_assessment_reports_in_all_formats(world, report):
    t = world.api(world.teacher)
    exam = publish_exam(t, world, question_ids=[world.questions[0].id])
    preview = t.get(f"/reports/{report}/{exam['id']}?format=json").json()
    assert preview["meta"]["School"] == "Test School"
    assert preview["meta"]["Teacher"] == "Teacher One"
    assert preview["meta"]["Subject"] == "Mathematics"
    pdf = t.get(f"/reports/{report}/{exam['id']}?format=pdf")
    assert pdf.content.startswith(b"%PDF") and "attachment" in pdf.headers["content-disposition"]
    xlsx = t.get(f"/reports/{report}/{exam['id']}?format=xlsx")
    wb = load_workbook(io.BytesIO(xlsx.content))
    assert wb.sheetnames
    csv_text = t.get(f"/reports/{report}/{exam['id']}?format=csv").content.decode("utf-8-sig")
    assert "Test School" in csv_text


@pytest.mark.parametrize("report", ["class_performance", "competency_mastery", "interventions"])
def test_class_reports(world, report):
    r = world.api(world.teacher).get(f"/reports/{report}/{world.cls.id}?format=pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_learner_and_school_reports(world):
    t = world.api(world.teacher)
    assert t.get(f"/reports/learner/{world.students[0].id}?format=xlsx").status_code == 200
    assert t.get(f"/reports/school_summary/{world.school.id}?format=pdf").status_code == 403
    sa = world.api(world.school_admin)
    assert sa.get(f"/reports/school_summary/{world.school.id}?format=pdf").status_code == 200
    assert sa.get(f"/reports/school_summary/{world.other_school.id}?format=pdf").status_code == 403


# ---------------------------------------------------------------- settings
def test_settings_validation(world):
    admin = world.api(world.admin)
    assert admin.put("/settings/item_analysis", json={"group_fraction": 0.9}).status_code == 422
    assert admin.put("/settings/item_analysis", json={"not_a_setting": 1}).status_code == 422
    ok = admin.put("/settings/item_analysis", json={"group_fraction": 0.25})
    assert ok.status_code == 200, ok.text
    assert admin.get("/settings").json()["settings"]["item_analysis"]["group_fraction"] == 0.25
