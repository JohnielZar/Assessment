"""Test configuration: a dedicated PostgreSQL database, migrated with Alembic, truncated between tests."""
from __future__ import annotations

import os

# The suite empties every table between tests, so it only ever uses TEST_DATABASE_URL (never DATABASE_URL)
# and refuses to run against a database whose name does not end in "_test".
_TEST_DB = os.environ.get("TEST_DATABASE_URL",
                          "postgresql+psycopg://assessify:assessify_dev_pw@localhost:5432/assessify_test")
if not _TEST_DB.rsplit("?", 1)[0].rstrip("/").endswith("_test"):
    raise SystemExit(f"Refusing to run tests: TEST_DATABASE_URL must name a database ending in '_test' (got {_TEST_DB.rsplit('@', 1)[-1]}).")
os.environ["DATABASE_URL"] = _TEST_DB
os.environ["ENVIRONMENT"] = "test"
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["AI_PROVIDER"] = "template"
for _k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
    os.environ.pop(_k, None)

import tempfile  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from alembic import command  # noqa: E402
from app.core.config import settings  # noqa: E402

settings.upload_dir = tempfile.mkdtemp(prefix="assessify-test-uploads-")

from app.core.rate_limit import limiter  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    CurriculumVersion,
    Enrollment,
    GradeLevel,
    LearningCompetency,
    Question,
    QuestionOption,
    Role,
    School,
    SchoolClass,
    Section,
    Student,
    Subject,
    User,
)
from app.services.bootstrap import bootstrap_reference_data  # noqa: E402

PASSWORD = "Passw0rdTest"
BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def _schema() -> None:
    assert "assessify_test" in str(engine.url), "Tests must run against the dedicated test database."
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
def _clean() -> None:
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    with SessionLocal() as db:
        bootstrap_reference_data(db)
        db.commit()
    limiter.reset()
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


class Api:
    """A browser-like client: cookie session plus the CSRF header on unsafe requests."""

    def __init__(self, username: str | None = None, password: str = PASSWORD) -> None:
        self.client = TestClient(app)
        self.user: dict[str, Any] | None = None
        if username:
            r = self.client.post("/api/auth/login", json={"identifier": username, "password": password})
            assert r.status_code == 200, r.text
            self.user = r.json()["user"]

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        h = {"X-CSRF-Token": self.client.cookies.get(settings.csrf_cookie_name) or ""}
        h.update(extra or {})
        return h

    def get(self, url: str, **kw: Any):
        return self.client.get("/api" + url, **kw)

    def post(self, url: str, **kw: Any):
        return self.client.post("/api" + url, headers=self._headers(kw.pop("headers", None)), **kw)

    def put(self, url: str, **kw: Any):
        return self.client.put("/api" + url, headers=self._headers(kw.pop("headers", None)), **kw)

    def delete(self, url: str, **kw: Any):
        return self.client.delete("/api" + url, headers=self._headers(kw.pop("headers", None)), **kw)


@dataclass
class World:
    school: School
    other_school: School
    admin: User
    school_admin: User
    teacher: User
    teacher2: User
    outsider: User
    subject: Subject
    grade: GradeLevel
    competencies: list[LearningCompetency]
    section: Section
    cls: SchoolClass
    students: list[Student]
    student_users: list[User]
    questions: list[Question] = field(default_factory=list)

    def api(self, who: str | User) -> Api:
        username = who.username if isinstance(who, User) else who
        return Api(username)


def _user(db, username: str, role: str, school: School | None, name: str | None = None) -> User:
    role_obj = db.query(Role).filter_by(code=role).one()
    u = User(username=username, full_name=name or username.title(), password_hash=hash_password(PASSWORD),
             role_id=role_obj.id, school_id=school.id if school else None)
    db.add(u)
    db.flush()
    return u


def make_questions(db, owner: User, school: School, subject: Subject, grade: GradeLevel,
                   comps: list[LearningCompetency]) -> list[Question]:
    def q(qtype, stem, comp, key=None, options=None, correct=0, points=1.0, difficulty="moderate"):
        obj = Question(owner_id=owner.id, school_id=school.id, subject_id=subject.id, grade_level_id=grade.id, quarter=1,
                       competency_id=comp.id, question_type=qtype, stem=stem, answer_key=key or {}, points=points,
                       difficulty=difficulty, cognitive_level="apply", visibility="private")
        for i, t in enumerate(options or []):
            obj.options.append(QuestionOption(label=chr(65 + i), text=t, is_correct=i == correct, sort_order=i))
        db.add(obj)
        return obj

    c1, c2 = comps
    items = [
        q("multiple_choice", "What is 2 + 3?", c1, options=["5", "6", "4", "23"]),
        q("multiple_choice", "What is 4 x 3?", c1, options=["12", "7", "43", "1"]),
        q("true_false", "Zero is an even number.", c1, key={"value": True}),
        q("identification", "What do you call the result of addition?", c1, key={"acceptable": ["sum"]}),
        q("fill_blank", "10 - 4 = ____", c2, key={"blanks": [["6", "six"]]}),
        q("matching", "Match the numbers to their words.", c2,
          key={"pairs": [{"left": "1", "right": "one"}, {"left": "2", "right": "two"}], "extra_choices": ["three"]},
          points=2),
        q("enumeration", "List two even numbers less than 5.", c2, key={"items": ["2", "4"]}, points=2),
        q("essay", "Explain why addition is commutative.", c2,
          key={"model_answer": "Changing the order of addends does not change the sum.",
               "rubric": [{"name": "Content", "max_points": 3}, {"name": "Clarity", "max_points": 2}]}, points=5),
    ]
    db.flush()
    return items


@pytest.fixture
def world(db) -> World:
    school = School(name="Test School", school_code="T-001", division="Test Division")
    other = School(name="Other School", school_code="T-002")
    db.add_all([school, other])
    db.flush()
    admin = _user(db, "admin", "system_admin", None, "Admin User")
    sadmin = _user(db, "head", "school_admin", school, "School Head")
    teacher = _user(db, "teacher1", "teacher", school, "Teacher One")
    teacher2 = _user(db, "teacher2", "teacher", school, "Teacher Two")
    outsider = _user(db, "teacher3", "teacher", other, "Teacher Three")
    grade = db.query(GradeLevel).filter_by(code="G7").one()
    subject = Subject(code="MATH", name="Mathematics")
    cv = CurriculumVersion(name="Test Curriculum")
    db.add_all([subject, cv])
    db.flush()
    comps = [LearningCompetency(curriculum_version_id=cv.id, subject_id=subject.id, grade_level_id=grade.id, quarter=1,
                                code=f"TEST-{i}", description=d, is_illustrative=True)
             for i, d in enumerate(["Adds and multiplies whole numbers.", "Subtracts and compares whole numbers."], 1)]
    db.add_all(comps)
    section = Section(school_id=school.id, grade_level_id=grade.id, name="Rizal", school_year="2026-2027")
    db.add(section)
    db.flush()
    cls = SchoolClass(school_id=school.id, section_id=section.id, subject_id=subject.id, teacher_id=teacher.id,
                      school_year="2026-2027", name="Math 7 - Rizal")
    db.add(cls)
    db.flush()
    students, student_users = [], []
    role = db.query(Role).filter_by(code="student").one()
    pw = hash_password(PASSWORD)
    for i in range(12):
        lrn = f"1000000000{i:02d}"
        u = User(username=lrn, full_name=f"Learner {i}", password_hash=pw, role_id=role.id, school_id=school.id)
        db.add(u)
        db.flush()
        s = Student(school_id=school.id, lrn=lrn, first_name=f"Learner{i}", last_name="Test", grade_level_id=grade.id,
                    user_id=u.id)
        db.add(s)
        db.flush()
        db.add(Enrollment(class_id=cls.id, student_id=s.id))
        students.append(s)
        student_users.append(u)
    questions = make_questions(db, teacher, school, subject, grade, comps)
    db.commit()
    return World(school, other, admin, sadmin, teacher, teacher2, outsider, subject, grade, comps, section, cls,
                 students, student_users, questions)


def publish_exam(api: Api, world: World, question_ids: list[int] | None = None, **overrides: Any) -> dict[str, Any]:
    """Create, fill, assign (to the world's class) and publish an assessment via the API."""
    body = {"title": "Unit Test Exam", "assessment_type": "quiz", "subject_id": world.subject.id,
            "grade_level_id": world.grade.id, "quarter": 1, "duration_minutes": 30, "passing_percentage": 60,
            "results_release": "immediate"}
    body.update(overrides)
    r = api.post("/assessments", json=body)
    assert r.status_code == 201, r.text
    a = r.json()
    ids = question_ids or [q.id for q in world.questions]
    assert api.post(f"/assessments/{a['id']}/items", json={"question_ids": ids}).status_code == 200
    r = api.post(f"/assessments/{a['id']}/assignments", json={"class_id": world.cls.id})
    assert r.status_code == 201, r.text
    r = api.post(f"/assessments/{a['id']}/publish")
    assert r.status_code == 200, r.text
    return r.json()
