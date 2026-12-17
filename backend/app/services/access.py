"""Row-level access rules. Every route that loads a scoped record goes through these helpers,
so authorization is enforced on the server regardless of what the UI shows."""
from __future__ import annotations

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.api.deps import forbidden, is_school_admin, is_student, is_sysadmin, is_teacher, not_found
from app.models import (
    Assessment,
    AssessmentBlueprint,
    Enrollment,
    ExaminationAttempt,
    GradingRubric,
    Question,
    SchoolClass,
    Student,
    User,
)


# ---------- classes ----------
def classes_query(user: User) -> Select:
    q = select(SchoolClass)
    if is_sysadmin(user):
        return q
    if is_school_admin(user):
        return q.where(SchoolClass.school_id == user.school_id)
    if is_teacher(user):
        return q.where(SchoolClass.teacher_id == user.id)
    return q.where(SchoolClass.id == -1)


def get_class(db: Session, user: User, class_id: int, write: bool = False) -> SchoolClass:
    cls = db.get(SchoolClass, class_id)
    if cls is None:
        raise not_found("Class")
    if is_sysadmin(user):
        return cls
    if is_school_admin(user) and cls.school_id == user.school_id:
        return cls
    if is_teacher(user) and cls.teacher_id == user.id:
        return cls
    raise forbidden()


def teacher_class_ids(db: Session, user: User) -> list[int]:
    return list(db.scalars(classes_query(user).with_only_columns(SchoolClass.id)))


# ---------- learners ----------
def students_query(user: User) -> Select:
    q = select(Student)
    if is_sysadmin(user):
        return q
    if is_school_admin(user) or is_teacher(user):
        return q.where(Student.school_id == user.school_id)
    return q.where(Student.user_id == user.id)


def get_student(db: Session, user: User, student_id: int) -> Student:
    student = db.get(Student, student_id)
    if student is None:
        raise not_found("Learner")
    if is_sysadmin(user):
        return student
    if (is_school_admin(user) or is_teacher(user)) and student.school_id == user.school_id:
        return student
    if is_student(user) and student.user_id == user.id:
        return student
    raise forbidden()


def can_view_learner_results(db: Session, user: User, student: Student) -> bool:
    """Teachers see performance data only for learners enrolled in their own classes."""
    if is_sysadmin(user):
        return True
    if is_school_admin(user):
        return student.school_id == user.school_id
    if is_student(user):
        return student.user_id == user.id
    if is_teacher(user):
        return (
            db.scalar(
                select(Enrollment.id)
                .join(SchoolClass, SchoolClass.id == Enrollment.class_id)
                .where(Enrollment.student_id == student.id, SchoolClass.teacher_id == user.id)
                .limit(1)
            )
            is not None
        )
    return False


# ---------- questions ----------
def questions_query(user: User) -> Select:
    q = select(Question)
    if is_sysadmin(user):
        return q
    return q.where(
        (Question.owner_id == user.id)
        | ((Question.visibility == "school") & (Question.school_id == user.school_id))
    )


def get_question(db: Session, user: User, question_id: int, write: bool = False) -> Question:
    question = db.get(Question, question_id)
    if question is None:
        raise not_found("Question")
    if is_sysadmin(user) or question.owner_id == user.id:
        return question
    if not write and question.visibility == "school" and question.school_id == user.school_id:
        return question
    raise forbidden()


# ---------- assessments ----------
def assessments_query(user: User) -> Select:
    q = select(Assessment)
    if is_sysadmin(user):
        return q
    if is_school_admin(user):
        return q.where(Assessment.school_id == user.school_id)
    return q.where(Assessment.owner_id == user.id)


def get_assessment(db: Session, user: User, assessment_id: int, write: bool = False) -> Assessment:
    assessment = db.get(Assessment, assessment_id)
    if assessment is None:
        raise not_found("Assessment")
    if is_sysadmin(user) or assessment.owner_id == user.id:
        return assessment
    if not write and is_school_admin(user) and assessment.school_id == user.school_id:
        return assessment
    raise forbidden()


def get_attempt_for_staff(db: Session, user: User, attempt_id: int, write: bool = False) -> ExaminationAttempt:
    attempt = db.get(ExaminationAttempt, attempt_id)
    if attempt is None:
        raise not_found("Attempt")
    get_assessment(db, user, attempt.assessment_id, write=write)
    return attempt


# ---------- TOS / rubrics ----------
def get_blueprint(db: Session, user: User, blueprint_id: int, write: bool = False) -> AssessmentBlueprint:
    bp = db.get(AssessmentBlueprint, blueprint_id)
    if bp is None:
        raise not_found("Table of specifications")
    if is_sysadmin(user) or bp.owner_id == user.id:
        return bp
    if not write and is_school_admin(user) and bp.school_id == user.school_id:
        return bp
    raise forbidden()


def get_rubric(db: Session, user: User, rubric_id: int, write: bool = False) -> GradingRubric:
    rubric = db.get(GradingRubric, rubric_id)
    if rubric is None:
        raise not_found("Rubric")
    if is_sysadmin(user) or rubric.owner_id == user.id:
        return rubric
    if not write and rubric.school_id == user.school_id:
        return rubric
    raise forbidden()
