"""Database constraints, foreign keys and migration consistency."""
from __future__ import annotations

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.session import Base, engine
from app.models import (
    Assessment,
    AssessmentQuestion,
    Enrollment,
    ExaminationAttempt,
    InterventionRecommendation,
    LearningCompetency,
    Question,
    Student,
)


def test_migrations_match_models():
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diff == [], diff


def test_expected_tables_exist():
    expected = {"users", "roles", "permissions", "schools", "teachers", "students", "classes", "sections", "subjects",
                "enrollments", "curriculum_versions", "learning_competencies", "assessments", "assessment_blueprints",
                "tos_entries", "questions", "question_options", "question_tags", "assessment_questions",
                "examination_assignments", "examination_attempts", "student_answers", "grading_results",
                "grading_rubrics", "item_analysis_results", "competency_results", "intervention_recommendations",
                "notifications", "audit_logs", "system_settings"}
    with engine.connect() as conn:
        tables = {r[0] for r in conn.execute(text("select tablename from pg_tables where schemaname='public'"))}
    assert expected <= tables


def _expect_integrity_error(db, obj):
    db.add(obj)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_lrn_unique_within_school(db, world):
    _expect_integrity_error(db, Student(school_id=world.school.id, lrn=world.students[0].lrn, first_name="Dup",
                                        last_name="Learner"))


def test_duplicate_enrollment_rejected(db, world):
    _expect_integrity_error(db, Enrollment(class_id=world.cls.id, student_id=world.students[0].id))


def test_check_constraints(db, world):
    _expect_integrity_error(db, Question(owner_id=world.teacher.id, question_type="riddle", stem="What am I?"))
    _expect_integrity_error(db, Assessment(owner_id=world.teacher.id, title="Bad", status="live"))
    _expect_integrity_error(db, Assessment(owner_id=world.teacher.id, title="Bad", passing_percentage=150))
    _expect_integrity_error(db, LearningCompetency(curriculum_version_id=world.competencies[0].curriculum_version_id,
                                                   subject_id=world.subject.id, grade_level_id=world.grade.id,
                                                   quarter=5, description="Quarter five"))
    _expect_integrity_error(db, InterventionRecommendation(rec_type="punishment", evidence="x", recommendation="y"))


def test_question_used_in_assessment_cannot_be_deleted(db, world):
    a = Assessment(owner_id=world.teacher.id, title="Uses question")
    a.items = [AssessmentQuestion(question_id=world.questions[0].id)]
    db.add(a)
    db.commit()
    db.delete(db.get(Question, world.questions[0].id))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_attempt_numbers_unique_per_learner(db, world):
    a = Assessment(owner_id=world.teacher.id, title="Attempts")
    db.add(a)
    db.flush()
    db.add(ExaminationAttempt(assessment_id=a.id, student_id=world.students[0].id, attempt_number=1))
    db.flush()
    _expect_integrity_error(db, ExaminationAttempt(assessment_id=a.id, student_id=world.students[0].id, attempt_number=1))


def test_deleting_assessment_cascades_attempts(db, world):
    a = Assessment(owner_id=world.teacher.id, title="Cascade")
    db.add(a)
    db.flush()
    db.add(ExaminationAttempt(assessment_id=a.id, student_id=world.students[0].id, attempt_number=1))
    db.commit()
    db.delete(db.get(Assessment, a.id))
    db.commit()
    assert db.query(ExaminationAttempt).filter_by(assessment_id=a.id).count() == 0
