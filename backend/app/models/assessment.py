"""Question bank, TOS, assessments, examinations, grading and analytics tables."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.academic import GradeLevel, LearningCompetency, SchoolClass, Student, Subject
from app.models.core import User, utcnow

QUESTION_TYPES = (
    "multiple_choice",
    "true_false",
    "identification",
    "matching",
    "fill_blank",
    "enumeration",
    "short_answer",
    "essay",
    "problem_solving",
    "situational",
    "hots",
)
DIFFICULTIES = ("easy", "moderate", "difficult")
COGNITIVE_LEVELS = ("remember", "understand", "apply", "analyze", "evaluate", "create")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ",".join(f"'{v}'" for v in values) + ")"


class Attachment(Base):
    __tablename__ = "attachments"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(100), unique=True)
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    purpose: Mapped[str] = mapped_column(String(30), default="question_image")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReferenceMaterial(Base):
    __tablename__ = "reference_materials"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    filename: Mapped[str | None] = mapped_column(String(255))
    text_content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GradingRubric(Base):
    __tablename__ = "grading_rubrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    # [{"name": str, "description": str, "max_points": float, "levels": [{"label", "points", "descriptor"}]}]
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    @property
    def total_points(self) -> float:
        return float(sum(float(c.get("max_points", 0)) for c in self.criteria or []))


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        CheckConstraint(f"question_type IN {_in(QUESTION_TYPES)}", name="ck_question_type"),
        CheckConstraint(f"difficulty IN {_in(DIFFICULTIES)}", name="ck_question_difficulty"),
        CheckConstraint(f"cognitive_level IN {_in(COGNITIVE_LEVELS)}", name="ck_question_cognitive"),
        CheckConstraint("points > 0", name="ck_question_points"),
        CheckConstraint("review_status IN ('draft','approved','rejected')", name="ck_question_review"),
        CheckConstraint("visibility IN ('private','school')", name="ck_question_visibility"),
        Index("ix_question_catalog", "subject_id", "grade_level_id", "quarter"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id", ondelete="SET NULL"), index=True)
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"))
    grade_level_id: Mapped[int | None] = mapped_column(ForeignKey("grade_levels.id", ondelete="SET NULL"))
    quarter: Mapped[int | None] = mapped_column(Integer)
    competency_id: Mapped[int | None] = mapped_column(
        ForeignKey("learning_competencies.id", ondelete="SET NULL"), index=True
    )
    question_type: Mapped[str] = mapped_column(String(30), index=True)
    stem: Mapped[str] = mapped_column(Text)
    answer_key: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    explanation: Mapped[str] = mapped_column(Text, default="")
    learning_objective: Mapped[str] = mapped_column(Text, default="")
    difficulty: Mapped[str] = mapped_column(String(20), default="moderate")
    cognitive_level: Mapped[str] = mapped_column(String(20), default="remember")
    points: Mapped[float] = mapped_column(Float, default=1.0)
    language: Mapped[str] = mapped_column(String(30), default="English")
    image_attachment_id: Mapped[int | None] = mapped_column(ForeignKey("attachments.id", ondelete="SET NULL"))
    rubric_id: Mapped[int | None] = mapped_column(ForeignKey("grading_rubrics.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(20), default="manual")
    ai_provider: Mapped[str | None] = mapped_column(String(30))
    review_status: Mapped[str] = mapped_column(String(20), default="approved")
    needs_completion: Mapped[bool] = mapped_column(Boolean, default=False)
    visibility: Mapped[str] = mapped_column(String(20), default="private")
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    options: Mapped[list[QuestionOption]] = relationship(
        back_populates="question", cascade="all, delete-orphan", order_by="QuestionOption.sort_order", lazy="selectin"
    )
    tags: Mapped[list[QuestionTag]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    competency: Mapped[LearningCompetency | None] = relationship(lazy="joined")
    subject: Mapped[Subject | None] = relationship(lazy="joined")
    grade_level: Mapped[GradeLevel | None] = relationship(lazy="joined")
    rubric: Mapped[GradingRubric | None] = relationship(lazy="joined")
    owner: Mapped[User] = relationship(lazy="joined")


class QuestionOption(Base):
    __tablename__ = "question_options"
    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(5))
    text: Mapped[str] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    question: Mapped[Question] = relationship(back_populates="options")


class QuestionTag(Base):
    __tablename__ = "question_tags"
    __table_args__ = (UniqueConstraint("question_id", "tag", name="uq_question_tag"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    tag: Mapped[str] = mapped_column(String(50), index=True)


class AssessmentBlueprint(Base):
    """A Table of Specifications (TOS)."""

    __tablename__ = "assessment_blueprints"
    __table_args__ = (CheckConstraint("total_items > 0", name="ck_blueprint_items"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"))
    grade_level_id: Mapped[int | None] = mapped_column(ForeignKey("grade_levels.id", ondelete="SET NULL"))
    quarter: Mapped[int | None] = mapped_column(Integer)
    school_year: Mapped[str | None] = mapped_column(String(9))
    total_items: Mapped[int] = mapped_column(Integer)
    # e.g. {"remember": 30, "understand": 30, ...} in percent; sums to 100
    cognitive_weights: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    entries: Mapped[list[TosEntry]] = relationship(
        back_populates="blueprint", cascade="all, delete-orphan", order_by="TosEntry.sort_order", lazy="selectin"
    )
    subject: Mapped[Subject | None] = relationship(lazy="joined")
    grade_level: Mapped[GradeLevel | None] = relationship(lazy="joined")


class TosEntry(Base):
    __tablename__ = "tos_entries"
    __table_args__ = (
        CheckConstraint("instructional_hours >= 0", name="ck_tos_hours"),
        CheckConstraint("total_items >= 0", name="ck_tos_items"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    blueprint_id: Mapped[int] = mapped_column(ForeignKey("assessment_blueprints.id", ondelete="CASCADE"), index=True)
    competency_id: Mapped[int | None] = mapped_column(ForeignKey("learning_competencies.id", ondelete="SET NULL"))
    competency_text: Mapped[str] = mapped_column(Text)
    instructional_hours: Mapped[float] = mapped_column(Float, default=0)
    weight_percent: Mapped[float] = mapped_column(Float, default=0)
    total_items: Mapped[int] = mapped_column(Integer, default=0)
    remember: Mapped[int] = mapped_column(Integer, default=0)
    understand: Mapped[int] = mapped_column(Integer, default=0)
    apply: Mapped[int] = mapped_column(Integer, default=0)
    analyze: Mapped[int] = mapped_column(Integer, default=0)
    evaluate: Mapped[int] = mapped_column(Integer, default=0)
    create: Mapped[int] = mapped_column(Integer, default=0)
    item_placement: Mapped[str | None] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    blueprint: Mapped[AssessmentBlueprint] = relationship(back_populates="entries")


class Assessment(Base):
    __tablename__ = "assessments"
    __table_args__ = (
        CheckConstraint("status IN ('draft','published','archived')", name="ck_assessment_status"),
        CheckConstraint("results_release IN ('immediate','manual')", name="ck_assessment_release"),
        CheckConstraint("passing_percentage BETWEEN 0 AND 100", name="ck_assessment_passing"),
        CheckConstraint("max_attempts >= 1", name="ck_assessment_attempts"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    instructions: Mapped[str] = mapped_column(Text, default="")
    assessment_type: Mapped[str] = mapped_column(String(30), default="quiz")
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"))
    grade_level_id: Mapped[int | None] = mapped_column(ForeignKey("grade_levels.id", ondelete="SET NULL"))
    quarter: Mapped[int | None] = mapped_column(Integer)
    language: Mapped[str] = mapped_column(String(30), default="English")
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    passing_percentage: Mapped[float] = mapped_column(Float, default=75.0)
    randomize_questions: Mapped[bool] = mapped_column(Boolean, default=False)
    randomize_options: Mapped[bool] = mapped_column(Boolean, default=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    results_release: Mapped[str] = mapped_column(String(20), default="manual")
    results_released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    blueprint_id: Mapped[int | None] = mapped_column(ForeignKey("assessment_blueprints.id", ondelete="SET NULL"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    items: Mapped[list[AssessmentQuestion]] = relationship(
        back_populates="assessment",
        cascade="all, delete-orphan",
        order_by="AssessmentQuestion.sort_order",
        lazy="selectin",
    )
    assignments: Mapped[list[ExaminationAssignment]] = relationship(
        back_populates="assessment", cascade="all, delete-orphan", lazy="selectin"
    )
    subject: Mapped[Subject | None] = relationship(lazy="joined")
    grade_level: Mapped[GradeLevel | None] = relationship(lazy="joined")
    owner: Mapped[User] = relationship(lazy="joined")

    @property
    def total_points(self) -> float:
        return float(sum(i.effective_points for i in self.items))


class AssessmentQuestion(Base):
    __tablename__ = "assessment_questions"
    __table_args__ = (UniqueConstraint("assessment_id", "question_id", name="uq_assessment_question"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="RESTRICT"), index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    points: Mapped[float | None] = mapped_column(Float)

    assessment: Mapped[Assessment] = relationship(back_populates="items")
    question: Mapped[Question] = relationship(lazy="joined")

    @property
    def effective_points(self) -> float:
        return float(self.points if self.points is not None else self.question.points)


class ExaminationAssignment(Base):
    __tablename__ = "examination_assignments"
    __table_args__ = (
        CheckConstraint("class_id IS NOT NULL OR student_id IS NOT NULL", name="ck_assignment_target"),
        Index("ix_assignment_class", "class_id"),
        Index("ix_assignment_student", "student_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"))
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"))
    available_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    available_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    assessment: Mapped[Assessment] = relationship(back_populates="assignments")
    school_class: Mapped[SchoolClass | None] = relationship(lazy="joined")
    student: Mapped[Student | None] = relationship(lazy="joined")


class ExaminationAttempt(Base):
    __tablename__ = "examination_attempts"
    __table_args__ = (
        UniqueConstraint("assessment_id", "student_id", "attempt_number", name="uq_attempt_number"),
        CheckConstraint(
            "status IN ('in_progress','submitted','needs_review','graded')", name="ck_attempt_status"
        ),
        Index("ix_attempt_assessment_status", "assessment_id", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(ForeignKey("assessments.id", ondelete="CASCADE"))
    assignment_id: Mapped[int | None] = mapped_column(
        ForeignKey("examination_assignments.id", ondelete="SET NULL")
    )
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="in_progress")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auto_submitted: Mapped[bool] = mapped_column(Boolean, default=False)
    question_order: Mapped[list[int]] = mapped_column(JSON, default=list)
    option_orders: Mapped[dict[str, list[int]]] = mapped_column(JSON, default=dict)
    last_saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip_address: Mapped[str | None] = mapped_column(String(64))

    assessment: Mapped[Assessment] = relationship(lazy="joined")
    student: Mapped[Student] = relationship(lazy="joined")
    answers: Mapped[list[StudentAnswer]] = relationship(
        back_populates="attempt", cascade="all, delete-orphan", lazy="selectin"
    )
    result: Mapped[GradingResult | None] = relationship(
        back_populates="attempt", uselist=False, cascade="all, delete-orphan", lazy="selectin"
    )


class StudentAnswer(Base):
    __tablename__ = "student_answers"
    __table_args__ = (
        UniqueConstraint("attempt_id", "question_id", name="uq_answer_attempt_question"),
        CheckConstraint(
            "grading_status IN ('pending','auto','needs_review','ai_suggested','teacher_graded')",
            name="ck_answer_grading_status",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("examination_attempts.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="RESTRICT"), index=True)
    response: Mapped[Any] = mapped_column(JSON, nullable=True)
    is_flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    max_points: Mapped[float] = mapped_column(Float, default=1.0)
    auto_score: Mapped[float | None] = mapped_column(Float)
    ai_suggested_score: Mapped[float | None] = mapped_column(Float)
    ai_feedback: Mapped[str | None] = mapped_column(Text)
    manual_score: Mapped[float | None] = mapped_column(Float)
    final_score: Mapped[float | None] = mapped_column(Float)
    is_correct: Mapped[bool | None] = mapped_column(Boolean)
    grading_status: Mapped[str] = mapped_column(String(20), default="pending")
    grading_note: Mapped[str | None] = mapped_column(Text)
    rubric_scores: Mapped[dict[str, float] | None] = mapped_column(JSON)
    feedback: Mapped[str | None] = mapped_column(Text)
    override_reason: Mapped[str | None] = mapped_column(Text)
    graded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    attempt: Mapped[ExaminationAttempt] = relationship(back_populates="answers")
    question: Mapped[Question] = relationship(lazy="joined")


class GradingResult(Base):
    __tablename__ = "grading_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("examination_attempts.id", ondelete="CASCADE"), unique=True
    )
    total_score: Mapped[float] = mapped_column(Float, default=0)
    max_score: Mapped[float] = mapped_column(Float, default=0)
    percentage: Mapped[float] = mapped_column(Float, default=0)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    pending_items: Mapped[int] = mapped_column(Integer, default=0)
    is_final: Mapped[bool] = mapped_column(Boolean, default=False)
    teacher_feedback: Mapped[str | None] = mapped_column(Text)
    finalized_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    attempt: Mapped[ExaminationAttempt] = relationship(back_populates="result")


class CompetencyResult(Base):
    __tablename__ = "competency_results"
    __table_args__ = (UniqueConstraint("attempt_id", "competency_id", name="uq_competency_result"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("examination_attempts.id", ondelete="CASCADE"), index=True)
    competency_id: Mapped[int] = mapped_column(
        ForeignKey("learning_competencies.id", ondelete="CASCADE"), index=True
    )
    score: Mapped[float] = mapped_column(Float, default=0)
    max_score: Mapped[float] = mapped_column(Float, default=0)
    percentage: Mapped[float] = mapped_column(Float, default=0)
    item_count: Mapped[int] = mapped_column(Integer, default=0)

    competency: Mapped[LearningCompetency] = relationship(lazy="joined")


class ItemAnalysisResult(Base):
    __tablename__ = "item_analysis_results"
    __table_args__ = (UniqueConstraint("assessment_id", "question_id", name="uq_item_analysis"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"))
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    n_examinees: Mapped[int] = mapped_column(Integer, default=0)
    n_correct: Mapped[int] = mapped_column(Integer, default=0)
    n_omitted: Mapped[int] = mapped_column(Integer, default=0)
    difficulty_index: Mapped[float | None] = mapped_column(Float)
    difficulty_label: Mapped[str | None] = mapped_column(String(30))
    discrimination_index: Mapped[float | None] = mapped_column(Float)
    discrimination_label: Mapped[str | None] = mapped_column(String(40))
    upper_group_size: Mapped[int] = mapped_column(Integer, default=0)
    lower_group_size: Mapped[int] = mapped_column(Integer, default=0)
    upper_correct: Mapped[int] = mapped_column(Integer, default=0)
    lower_correct: Mapped[int] = mapped_column(Integer, default=0)
    distractors: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    flags: Mapped[list[str] | None] = mapped_column(JSON)
    recommendation: Mapped[str | None] = mapped_column(String(30))


class InterventionRecommendation(Base):
    __tablename__ = "intervention_recommendations"
    __table_args__ = (
        CheckConstraint(
            "rec_type IN ('remediation','reinforcement','enrichment')", name="ck_intervention_type"
        ),
        CheckConstraint(
            "status IN ('pending_review','approved','dismissed','completed')", name="ck_intervention_status"
        ),
        Index("ix_intervention_class_status", "class_id", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id", ondelete="SET NULL"))
    class_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"))
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    competency_id: Mapped[int | None] = mapped_column(ForeignKey("learning_competencies.id", ondelete="SET NULL"))
    assessment_id: Mapped[int | None] = mapped_column(ForeignKey("assessments.id", ondelete="SET NULL"))
    rec_type: Mapped[str] = mapped_column(String(20))
    evidence: Mapped[str] = mapped_column(Text, default="")
    recommendation: Mapped[str] = mapped_column(Text, default="")
    activities: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="pending_review")
    generated_by: Mapped[str] = mapped_column(String(20), default="system")
    teacher_notes: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    student: Mapped[Student | None] = relationship(lazy="joined")
    competency: Mapped[LearningCompetency | None] = relationship(lazy="joined")
    school_class: Mapped[SchoolClass | None] = relationship(lazy="joined")
