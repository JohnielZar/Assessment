"""Role-based and row-level access control is enforced by the API, not the UI."""
from __future__ import annotations

import pytest

from tests.conftest import publish_exam


@pytest.mark.parametrize("url", ["/learners", "/questions", "/assessments", "/grading/queue", "/tos",
                                 "/dashboard/teacher", "/users", "/audit-logs", "/settings"])
def test_students_cannot_reach_staff_endpoints(world, url):
    student = world.api(world.student_users[0].username)
    assert student.get(url).status_code == 403


@pytest.mark.parametrize("url", ["/student/dashboard", "/student/exams", "/student/results"])
def test_staff_cannot_use_student_portal(world, url):
    assert world.api(world.teacher).get(url).status_code == 403


def test_teacher_cannot_manage_users_or_settings(world):
    t = world.api(world.teacher)
    assert t.get("/users").status_code == 403
    assert t.post("/users", json={"username": "newbie", "full_name": "New Person", "role": "teacher"}).status_code == 403
    assert t.put("/settings/item_analysis", json={"group_fraction": 0.5}).status_code == 403
    assert t.get("/dashboard/admin").status_code == 403


def test_school_admin_is_limited_to_own_school(world):
    sa = world.api(world.school_admin)
    r = sa.post("/users", json={"username": "newteacher", "full_name": "New Teacher", "role": "teacher"})
    assert r.status_code == 201, r.text
    assert r.json()["user"]["school"]["id"] == world.school.id
    # cannot create a system administrator
    r = sa.post("/users", json={"username": "evil", "full_name": "Evil Admin", "role": "system_admin"})
    assert r.status_code in (403, 422)
    # cannot see or change users of another school
    assert sa.get(f"/users/{world.outsider.id}").status_code in (403, 404)
    assert sa.post(f"/users/{world.outsider.id}/deactivate").status_code in (403, 404)
    # cannot change AI provider configuration
    assert sa.put("/settings/ai/keys", json={"provider": "openai", "api_key": "sk-x"}).status_code == 403


def test_teacher_cannot_read_or_edit_another_teachers_assessment(world):
    owner = world.api(world.teacher)
    exam = publish_exam(owner, world)
    other = world.api(world.teacher2)
    outsider = world.api(world.outsider)
    for api in (other, outsider):
        assert api.get(f"/assessments/{exam['id']}").status_code == 403
        assert api.put(f"/assessments/{exam['id']}", json={"title": "Hijacked exam"}).status_code == 403
        assert api.get(f"/analytics/item-analysis/{exam['id']}").status_code == 403
        assert api.get(f"/reports/exam_results/{exam['id']}?format=json").status_code == 403


def test_school_admin_can_monitor_but_not_edit_teacher_assessment(world):
    exam = publish_exam(world.api(world.teacher), world)
    sa = world.api(world.school_admin)
    assert sa.get(f"/assessments/{exam['id']}").status_code == 200
    assert sa.put(f"/assessments/{exam['id']}", json={"title": "Changed by head"}).status_code == 403


def test_teacher_cannot_see_learners_outside_their_classes(world):
    other = world.api(world.teacher2)
    r = other.get(f"/learners/{world.students[0].id}/performance")
    assert r.status_code == 403
    outsider = world.api(world.outsider)
    assert outsider.get(f"/learners/{world.students[0].id}").status_code in (403, 404)


def test_teacher_cannot_edit_others_questions(world):
    q = world.questions[0]
    other = world.api(world.teacher2)
    assert other.get(f"/questions/{q.id}").status_code in (403, 404)  # private question
    assert other.put(f"/questions/{q.id}", json={"question_type": "true_false", "stem": "Changed stem here",
                                                  "answer_key": {"value": True}}).status_code in (403, 404)


def test_learner_cannot_access_another_learners_attempt(world):
    exam = publish_exam(world.api(world.teacher), world)
    a = world.api(world.student_users[0].username)
    b = world.api(world.student_users[1].username)
    attempt_id = a.post(f"/student/exams/{exam['id']}/start").json()["attempt_id"]
    assert b.get(f"/student/attempts/{attempt_id}").status_code in (403, 404)
    assert b.put(f"/student/attempts/{attempt_id}/answers",
                 json={"answers": [{"question_id": world.questions[0].id, "response": None}]}).status_code in (403, 404)
    assert b.post(f"/student/attempts/{attempt_id}/submit", json={}).status_code in (403, 404)
    assert b.get(f"/student/results/{attempt_id}").status_code in (403, 404)


def test_unassigned_learner_cannot_start_exam(world, db):
    from app.models import Enrollment

    exam = publish_exam(world.api(world.teacher), world)
    enrollment = db.query(Enrollment).filter_by(student_id=world.students[5].id).one()
    enrollment.status = "dropped"
    db.commit()
    r = world.api(world.student_users[5].username).post(f"/student/exams/{exam['id']}/start")
    assert r.status_code == 403


def test_permissions_are_editable_but_admin_core_is_protected(world):
    admin = world.api(world.admin)
    roles = admin.get("/roles").json()
    sysadmin = next(r for r in roles if r["code"] == "system_admin")
    r = admin.put(f"/roles/{sysadmin['id']}/permissions", json={"permissions": ["audit.view"]})
    assert r.status_code == 400 and "must keep" in r.text
