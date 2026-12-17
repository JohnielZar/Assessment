"""Demonstration data. Everything created here is fictional and clearly labelled.

* Names are invented; LRNs start with 999 so they cannot collide with real learner reference numbers.
* Learning competencies are ILLUSTRATIVE (is_illustrative=True, codes start with "DEMO-") and are not
  official DepEd competencies. Teachers should replace them with entries from the official curriculum guide.
* Examination responses are simulated with a simple ability model, then graded by the real grading engine.

Usage:  python -m app.seed            (skips if demo data exists)
        python -m app.seed --reset    (deletes demo school data first)
"""
from __future__ import annotations

import argparse
import math
import random
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.logging import logger
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import (
    Assessment,
    AssessmentBlueprint,
    AssessmentQuestion,
    AuditLog,
    CurriculumVersion,
    Enrollment,
    ExaminationAssignment,
    ExaminationAttempt,
    GradeLevel,
    InterventionRecommendation,
    LearningCompetency,
    Notification,
    Question,
    QuestionOption,
    QuestionTag,
    Role,
    School,
    SchoolClass,
    Section,
    Student,
    StudentAnswer,
    Subject,
    TeacherProfile,
    TosEntry,
    User,
    UserSession,
)
from app.services.analytics import generate_recommendations, review_recommendation
from app.services.bootstrap import bootstrap_reference_data
from app.services.grading import grade_attempt, recompute_result
from app.services.item_analysis import analyze
from app.services.tos import DEFAULT_COGNITIVE_WEIGHTS, compute_tos

SCHOOL_CODE = "DEMO-0001"
SCHOOL_YEAR = "2026-2027"
DEMO_PASSWORDS = {
    "admin": "AdminDemo2026",
    "schooladmin": "SchoolDemo2026",
    "teacher": "TeacherDemo2026",
    "student": "StudentDemo2026",
}

FIRST = ["Andrea", "Benjamin", "Carla", "Daniel", "Elena", "Francis", "Gabriela", "Hector", "Isabel", "Joaquin",
         "Katrina", "Leonardo", "Marisol", "Nathaniel", "Olivia", "Patricio", "Querubin", "Rosalinda", "Samuel",
         "Teresita", "Ulysses", "Veronica", "Wilfredo", "Ximena", "Yolanda", "Zandro", "Aurora", "Bernardo",
         "Celeste", "Dominic", "Estela", "Fernando", "Gloria", "Ignacio", "Juliana", "Lorenzo", "Mirasol",
         "Noel", "Perla", "Ramil", "Soledad", "Tomas", "Vilma", "Alfredo", "Bianca", "Cesar", "Diwata", "Emilio",
         "Felicidad", "Gregorio"]
LAST = ["Abad", "Bautista", "Castillo", "Dimaculangan", "Estrada", "Flores", "Gatchalian", "Hernandez", "Ilagan",
        "Jimenez", "Katigbak", "Lualhati", "Magsaysay", "Navarro", "Ocampo", "Pascual", "Quiambao", "Ramos",
        "Salvador", "Tolentino", "Umali", "Villanueva", "Yap", "Zamora", "Aquino", "Buenaventura", "Cabrera",
        "Dela Paz", "Evangelista", "Fajardo"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ question content
def mc(stem, options, correct, comp, level, diff, expl="", objective="", points=1.0, qtype="multiple_choice", sim=None):
    spec = {"question_type": qtype, "stem": stem, "options": options, "correct": correct, "competency": comp,
            "cognitive_level": level, "difficulty": diff, "explanation": expl, "learning_objective": objective,
            "points": points}
    if sim:
        spec["sim"] = sim
    return spec


def other(qtype, stem, key, comp, level, diff, expl="", points=1.0, objective="", sim=None):
    spec = {"question_type": qtype, "stem": stem, "answer_key": key, "competency": comp, "cognitive_level": level,
            "difficulty": diff, "explanation": expl, "points": points, "learning_objective": objective}
    if sim:
        spec["sim"] = sim
    return spec


ESSAY_RUBRIC = [
    {"name": "Correctness of computation", "max_points": 2,
     "levels": [{"label": "Complete", "points": 2, "descriptor": "Both prices are computed correctly."},
                {"label": "Partial", "points": 1, "descriptor": "One price is computed correctly."},
                {"label": "Missing", "points": 0, "descriptor": "No correct computation."}]},
    {"name": "Decision and reasoning", "max_points": 2,
     "levels": [{"label": "Clear", "points": 2, "descriptor": "Chooses the better deal and explains why."},
                {"label": "Partial", "points": 1, "descriptor": "Chooses a deal with weak justification."},
                {"label": "Missing", "points": 0, "descriptor": "No decision or reasoning."}]},
    {"name": "Communication", "max_points": 1,
     "levels": [{"label": "Clear", "points": 1, "descriptor": "Explanation is organized and easy to follow."},
                {"label": "Unclear", "points": 0, "descriptor": "Explanation is hard to follow."}]},
]
SCI_RUBRIC = [
    {"name": "Classification", "max_points": 2,
     "levels": [{"label": "Accurate", "points": 2, "descriptor": "Correctly explains that air is a mixture of gases."},
                {"label": "Partial", "points": 1, "descriptor": "States air is a mixture without explanation."},
                {"label": "Inaccurate", "points": 0, "descriptor": "Classifies air incorrectly."}]},
    {"name": "Evidence", "max_points": 2,
     "levels": [{"label": "Two pieces", "points": 2, "descriptor": "Gives two valid pieces of evidence."},
                {"label": "One piece", "points": 1, "descriptor": "Gives one valid piece of evidence."},
                {"label": "None", "points": 0, "descriptor": "No valid evidence."}]},
]

MATH_ITEMS = [
    mc("What is (-8) + 5?", ["-3", "3", "-13", "13"], 0, "int", "remember", "easy",
       "Adding a positive number to -8 moves 5 units to the right on the number line: -8 + 5 = -3."),
    mc("Which integer is the greatest?", ["-15", "-7", "-2", "-10"], 2, "int", "understand", "easy",
       "On the number line, -2 is farthest to the right among the choices."),
    mc("The temperature at 6:00 a.m. was -4 degrees Celsius. By noon it rose by 9 degrees. What was the temperature at noon?",
       ["5 degrees Celsius", "-13 degrees Celsius", "13 degrees Celsius", "-5 degrees Celsius"], 0, "int", "apply",
       "moderate", "-4 + 9 = 5."),
    mc("What is (-6) x (-7)?", ["42", "-42", "-13", "13"], 0, "int", "apply", "moderate",
       "The product of two negative integers is positive: 6 x 7 = 42."),
    other("true_false", "The product of two negative integers is negative.", {"value": False}, "int", "understand",
          "easy", "The product of two negative integers is positive."),
    mc("Which fraction is equivalent to 0.75?", ["3/4", "7/5", "1/75", "4/3"], 0, "frac", "remember", "easy",
       "0.75 = 75/100 = 3/4."),
    mc("Which number is the largest?", ["3/5", "0.65", "5/8", "0.56"], 1, "frac", "understand", "moderate",
       "3/5 = 0.6 and 5/8 = 0.625, so 0.65 is the largest.", sim=(-0.7, 0.3)),  # flawed: negative discrimination
    other("identification", "What do you call the number below the fraction bar?",
          {"acceptable": ["denominator", "the denominator"], "case_sensitive": False}, "frac", "remember", "easy",
          "The denominator tells into how many equal parts the whole is divided."),
    other("fill_blank", "2/5 + 1/5 = ____", {"blanks": [["3/5", "0.6"]]}, "frac", "apply", "easy",
          "Add the numerators of similar fractions: (2 + 1)/5 = 3/5."),
    mc("What is 20% of 150?", ["30", "20", "7.5", "300"], 0, "pct", "apply", "moderate", "0.20 x 150 = 30."),
    mc("A shirt costs PHP 400 and is sold at a 15% discount. What is the sale price?",
       ["PHP 340", "PHP 60", "PHP 385", "PHP 460"], 0, "pct", "apply", "difficult",
       "Discount = 0.15 x 400 = 60; sale price = 400 - 60 = 340."),
    other("true_false", "50% of a number is the same as half of the number.", {"value": True}, "pct", "understand",
          "easy", "50% = 50/100 = 1/2.", sim=(1.0, -3.2)),  # very easy item
    other("identification", "In a percent problem, what term refers to the whole or the original amount?",
          {"acceptable": ["base", "the base"], "case_sensitive": False}, "pct", "remember", "moderate",
          "Rate x Base = Percentage."),
    mc("Solve for x: x + 7 = 12", ["5", "19", "-5", "12"], 0, "eq", "apply", "easy",
       "Subtract 7 from both sides: x = 5."),
    mc("Solve for x: 3x - 4 = 11", ["5", "7/3", "15", "3"], 0, "eq", "apply", "difficult",
       "Add 4 to both sides (3x = 15), then divide by 3 (x = 5)."),
    other("matching", "Match each equation in Column A with its solution in Column B.",
          {"pairs": [{"left": "x + 3 = 5", "right": "x = 2"}, {"left": "2x = 10", "right": "x = 5"},
                     {"left": "x - 4 = 3", "right": "x = 7"}, {"left": "x / 3 = 3", "right": "x = 9"}],
           "extra_choices": ["x = 8"]}, "eq", "understand", "moderate", "Apply inverse operations.", points=4),
    other("enumeration", "Enumerate the four basic operations on integers.",
          {"items": ["addition", "subtraction", "multiplication", "division"], "ordered": False}, "int", "remember",
          "easy", "", points=4),
    mc("Ana ate 1/4 of a pizza and Ben ate 2/8 of the same pizza. Which statement is true?",
       ["They ate equal amounts.", "Ben ate more because 8 is greater than 4.",
        "Ana ate more because 1/4 has a smaller denominator.", "Together they ate 3/12 of the pizza."], 0, "frac",
       "analyze", "difficult", "2/8 simplifies to 1/4, so both ate the same amount.", sim=(0.25, 0.8)),  # weak item
    other("problem_solving", "Maria has PHP 250. She buys 3 identical notebooks and has PHP 70 left. How much does each "
          "notebook cost? Show your solution.",
          {"acceptable": ["60"], "numeric_tolerance": 0,
           "model_answer": "250 - 70 = 180 spent; 180 / 3 = 60. Each notebook costs PHP 60.",
           "rubric": [{"name": "Solution", "max_points": 2}, {"name": "Final answer", "max_points": 2}]},
          "eq", "apply", "moderate", "Money spent is 180; dividing by 3 gives 60.", points=4),
    other("essay", "A store offers two deals on a PHP 300 bag: a 20% discount or a PHP 50 discount coupon. Which deal "
          "is better? Explain your reasoning with computations.",
          {"model_answer": "A 20% discount saves 0.20 x 300 = PHP 60, so the price becomes PHP 240. The coupon gives "
                           "PHP 250. The 20% discount is the better deal because it saves PHP 10 more.",
           "rubric": ESSAY_RUBRIC}, "pct", "evaluate", "difficult", "", points=5),
]
MATH_EXTRA = [
    mc("What is (-15) / 3?", ["-5", "5", "-12", "-45"], 0, "int", "apply", "easy",
       "A negative divided by a positive is negative: -15 / 3 = -5."),
    mc("Which expression has a value of 0?", ["(-4) + 4", "(-4) - 4", "(-4) x (-4)", "4 - (-4)"], 0, "int",
       "understand", "moderate", "Opposites add up to zero."),
    mc("Which is equal to 1.25?", ["5/4", "1/25", "12/5", "125/10"], 0, "frac", "understand", "moderate",
       "1.25 = 125/100 = 5/4."),
]

SCI_ITEMS = [
    mc("What do you call a testable prediction in a scientific investigation?",
       ["Hypothesis", "Conclusion", "Observation", "Variable"], 0, "inv", "remember", "easy"),
    mc("In an experiment on how sunlight affects plant growth, which is the independent variable?",
       ["Amount of sunlight", "Height of the plant", "Type of soil", "Amount of water"], 0, "inv", "understand",
       "moderate", "The independent variable is the factor deliberately changed by the investigator."),
    other("true_false", "A fair test changes only one variable at a time.", {"value": True}, "inv", "understand", "easy"),
    other("identification", "What do you call the variable that is measured in an experiment?",
          {"acceptable": ["dependent variable", "dependent", "responding variable"]}, "inv", "remember", "moderate"),
    mc("Which of the following is a mixture?", ["Saltwater", "Distilled water", "Oxygen", "Table salt"], 0, "mix",
       "understand", "easy", "Saltwater is salt dissolved in water; its components keep their properties."),
    mc("Which method best separates sand from water?", ["Filtration", "Evaporation", "Using a magnet", "Melting"], 0,
       "mix", "apply", "moderate"),
    other("true_false", "A compound can be separated into its elements by filtering.", {"value": False}, "mix",
          "understand", "moderate", "Compounds are separated only by chemical means.", sim=(0.2, 0.0)),
    other("matching", "Match each cell part in Column A with its function in Column B.",
          {"pairs": [{"left": "Nucleus", "right": "Controls the activities of the cell"},
                     {"left": "Cell membrane", "right": "Controls what enters and leaves the cell"},
                     {"left": "Mitochondrion", "right": "Releases energy from food"},
                     {"left": "Chloroplast", "right": "Site of photosynthesis"}],
           "extra_choices": ["Gives the cell a rigid shape"]}, "cell", "remember", "moderate", points=4),
    mc("Which structure is found in plant cells but not in animal cells?",
       ["Cell wall", "Cell membrane", "Nucleus", "Mitochondrion"], 0, "cell", "understand", "easy"),
    other("fill_blank", "The jelly-like material inside the cell where organelles are found is the ____.",
          {"blanks": [["cytoplasm"]]}, "cell", "remember", "moderate"),
    other("short_answer", "What is the basic structural and functional unit of life?",
          {"acceptable": ["cell", "the cell"], "model_answer": "The cell."}, "cell", "remember", "easy"),
    other("essay", "Explain why air is classified as a mixture. Give two pieces of evidence.",
          {"model_answer": "Air is a mixture because it contains different gases such as nitrogen, oxygen, carbon "
                           "dioxide and water vapor that are not chemically combined. Its composition varies from place "
                           "to place and its components can be separated physically, for example by liquefying air.",
           "rubric": SCI_RUBRIC}, "mix", "analyze", "difficult", points=4),
]

COMPETENCIES = {
    # key: (subject code, code, description)
    "int": ("MATH", "DEMO-M7-Q1-01", "Performs the four fundamental operations on integers and solves problems involving them."),
    "frac": ("MATH", "DEMO-M7-Q1-02", "Represents, compares and performs operations on fractions and decimals."),
    "pct": ("MATH", "DEMO-M7-Q1-03", "Solves problems involving percent, such as discounts and percentage of a whole."),
    "eq": ("MATH", "DEMO-M7-Q1-04", "Solves linear equations in one variable using inverse operations."),
    "inv": ("SCI", "DEMO-S7-Q1-01", "Describes the components of a fair scientific investigation."),
    "mix": ("SCI", "DEMO-S7-Q1-02", "Distinguishes mixtures from substances based on their properties."),
    "cell": ("SCI", "DEMO-S7-Q1-03", "Identifies the parts of a cell and describes their functions."),
}
SUBJECTS = [("MATH", "Mathematics"), ("SCI", "Science"), ("ENG", "English"), ("FIL", "Filipino"),
            ("AP", "Araling Panlipunan"), ("MAPEH", "MAPEH"), ("VE", "Values Education"),
            ("TLE", "Technology and Livelihood Education")]


# ------------------------------------------------------------------ helpers
def _role(db: Session, code: str) -> Role:
    return db.scalar(select(Role).where(Role.code == code))


def _user(db: Session, username: str, full_name: str, role: str, school: School | None, pw_hash: str,
          email: str | None = None) -> User:
    u = User(username=username, full_name=full_name, email=email, password_hash=pw_hash, role_id=_role(db, role).id,
             school_id=school.id if school else None, must_change_password=False)
    db.add(u)
    db.flush()
    return u


def _question(db: Session, spec: dict[str, Any], owner: User, school: School, subject: Subject, grade: GradeLevel,
              comps: dict[str, LearningCompetency]) -> Question:
    q = Question(owner_id=owner.id, school_id=school.id, subject_id=subject.id, grade_level_id=grade.id, quarter=1,
                 competency_id=comps[spec["competency"]].id, question_type=spec["question_type"], stem=spec["stem"],
                 answer_key=spec.get("answer_key", {}), explanation=spec.get("explanation", ""),
                 learning_objective=spec.get("learning_objective", ""), difficulty=spec["difficulty"],
                 cognitive_level=spec["cognitive_level"], points=spec["points"], source="manual",
                 review_status="approved", visibility="school")
    for i, text in enumerate(spec.get("options", [])):
        q.options.append(QuestionOption(label=chr(65 + i), text=text, is_correct=i == spec["correct"], sort_order=i))
    q.tags.append(QuestionTag(tag="demo"))
    db.add(q)
    db.flush()
    if "sim" in spec:
        SIM[q.id] = spec["sim"]
    return q


def _assessment(db: Session, owner: User, school: School, subject: Subject, grade: GradeLevel, title: str,
                questions: list[Question], **kw: Any) -> Assessment:
    a = Assessment(owner_id=owner.id, school_id=school.id, subject_id=subject.id, grade_level_id=grade.id, quarter=1,
                   title=title, **kw)
    for i, q in enumerate(questions):
        a.items.append(AssessmentQuestion(question_id=q.id, sort_order=i))
    db.add(a)
    db.flush()
    return a


B = {"easy": -1.0, "moderate": 0.0, "difficult": 1.0}
SIM: dict[int, tuple[float, float]] = {}  # question id -> (discrimination a, difficulty b) for the response simulation


def _p(theta: float, diff: str, qid: int | None = None) -> float:
    a, b = SIM.get(qid, (1.7, B[diff])) if qid is not None else (1.7, B[diff])
    return 1 / (1 + math.exp(-a * (theta - b)))


ESSAY_ANSWERS = {
    "high": "20% of 300 is 60, so the bag costs 300 - 60 = 240 with the discount. With the coupon it costs 300 - 50 = "
            "250. The 20% discount is better because it saves 10 pesos more.",
    "mid": "The discount is better because 20% of 300 is 60 which is more than 50.",
    "low": "The coupon is better because 50 is bigger than 20.",
}
SCI_ESSAY = {
    "high": "Air is a mixture because it is made of different gases like nitrogen, oxygen and carbon dioxide that are "
            "not chemically combined. The amount of water vapor in air changes from place to place, and the gases can "
            "be separated by cooling air into a liquid.",
    "mid": "Air is a mixture because it has many gases like oxygen and nitrogen.",
    "low": "Air is a substance because we cannot see it.",
}


def _simulate_response(rng: random.Random, q: Question, theta: float) -> Any:
    if rng.random() < max(0.0, 0.04 - theta * 0.02):
        return None  # omitted
    ok = rng.random() < _p(theta, q.difficulty, q.id)
    key = q.answer_key or {}
    t = q.question_type
    if q.options:
        correct = next(o for o in q.options if o.is_correct)
        if ok:
            return {"option_id": correct.id}
        wrong = [o for o in q.options if not o.is_correct]
        weights = [6, 3, 0.4][: len(wrong)]  # last distractor is rarely chosen (shows a non-functioning distractor)
        return {"option_id": rng.choices(wrong, weights=weights)[0].id}
    if t == "true_false":
        return {"value": key["value"] if ok else not key["value"]}
    if t == "identification":
        if ok:
            return key["acceptable"][0]
        return rng.choice(["numerator", "percentage", "rate", "independent variable"]) if rng.random() < 0.85 else \
            key["acceptable"][0][:-2] + "er"  # occasional misspelling -> teacher review
    if t == "fill_blank":
        return [b[0] if ok else rng.choice(["3/10", "2/5", "nucleus"]) for b in key["blanks"]]
    if t == "matching":
        pairs = key["pairs"]
        rights = [p["right"] for p in pairs] + key.get("extra_choices", [])
        out = {}
        for i, p in enumerate(pairs):
            out[str(i)] = p["right"] if rng.random() < _p(theta, q.difficulty, q.id) else rng.choice(rights)
        return out
    if t == "enumeration":
        items = list(key["items"])
        n = sum(1 for _ in items if rng.random() < _p(theta, "easy"))
        return items[:n] + (["exponent"] if n < len(items) else [])
    if t == "short_answer":
        return {"text": "cell" if ok else "atom"}
    if t == "problem_solving":
        return {"text": "250 - 70 = 180. 180 / 3 = 60. Each notebook costs PHP 60." if ok else
                "250 - 70 = 180. 180 x 3 = 540. Each notebook costs PHP 540." if rng.random() < 0.5 else
                "250 / 3 = 83.33. Each notebook costs PHP 83."}
    if t == "essay":
        bank = ESSAY_ANSWERS if q.subject and q.subject.code == "MATH" else SCI_ESSAY
        level = "high" if theta > 0.6 else "mid" if theta > -0.5 else "low"
        return {"text": bank[level]}
    return None


def _teacher_grade(db: Session, ans: StudentAnswer, teacher: User, theta: float, when: datetime) -> None:
    q = ans.question
    if q.question_type == "essay":
        rubric = q.answer_key.get("rubric") or []
        ratio = 1.0 if theta > 0.6 else 0.6 if theta > -0.5 else 0.2
        scores = {c["name"]: round(c["max_points"] * ratio * 2) / 2 for c in rubric}
        total = min(sum(scores.values()), ans.max_points)
        ans.rubric_scores = scores
        ans.feedback = ("Clear computations and a well-justified decision." if ratio == 1.0 else
                        "Good start. Show each computation to support your answer." if ratio > 0.3 else
                        "Review how to compute a percent of a number, then compare the two prices.")
    elif q.question_type == "problem_solving":  # final answer did not match: partial credit for correct set-up
        text = str((ans.response or {}).get("text", ""))
        total = 1.0 if "180" in text else 0.0
        ans.feedback = "Correct first step; check the operation in the second step." if total else \
            "Find the amount spent first, then divide by the number of notebooks."
    else:  # near-miss spellings are accepted; other answers flagged for review receive no credit
        near_miss = "misspelling" in (ans.grading_note or "")
        total = ans.max_points if near_miss else 0.0
        ans.feedback = "Accepted; watch the spelling." if near_miss else "Review this concept in your notes."
        if near_miss:
            ans.override_reason = "Minor misspelling of the correct answer."
    ans.manual_score = total
    ans.final_score = total
    ans.is_correct = total >= ans.max_points
    ans.grading_status = "teacher_graded"
    ans.graded_by_id = teacher.id
    ans.graded_at = when


def _take_exam(db: Session, rng: random.Random, a: Assessment, asg: ExaminationAssignment, student: Student,
               theta: float, start: datetime) -> ExaminationAttempt:
    order = [i.question_id for i in a.items]
    if a.randomize_questions:
        rng.shuffle(order)
    option_orders = {str(i.question_id): [o.id for o in i.question.options] for i in a.items if i.question.options}
    att = ExaminationAttempt(assessment_id=a.id, assignment_id=asg.id, student_id=student.id, attempt_number=1,
                             status="submitted", started_at=start, question_order=order, option_orders=option_orders,
                             deadline_at=start + timedelta(minutes=a.duration_minutes or 60),
                             submitted_at=start + timedelta(minutes=rng.randint(22, (a.duration_minutes or 60) - 2)))
    db.add(att)
    db.flush()
    for item in a.items:
        resp = _simulate_response(rng, item.question, theta)
        att.answers.append(StudentAnswer(attempt_id=att.id, question_id=item.question_id, response=resp,
                                         saved_at=att.submitted_at))
    att.last_saved_at = att.submitted_at
    db.flush()
    grade_attempt(db, att)
    return att


# ------------------------------------------------------------------ main
def reset_demo(db: Session) -> None:
    school = db.scalar(select(School).where(School.school_code == SCHOOL_CODE))
    if school is None:
        return
    sid = school.id
    users = list(db.scalars(select(User.id).where(User.school_id == sid)))
    assessments = list(db.scalars(select(Assessment.id).where(Assessment.school_id == sid)))
    db.execute(delete(InterventionRecommendation).where(InterventionRecommendation.school_id == sid))
    db.execute(delete(ExaminationAttempt).where(ExaminationAttempt.assessment_id.in_(assessments)))
    db.execute(delete(Assessment).where(Assessment.id.in_(assessments)))
    db.execute(delete(AssessmentBlueprint).where(AssessmentBlueprint.school_id == sid))
    db.execute(delete(Question).where(Question.school_id == sid))
    classes = list(db.scalars(select(SchoolClass.id).where(SchoolClass.school_id == sid)))
    db.execute(delete(Enrollment).where(Enrollment.class_id.in_(classes)))
    db.execute(delete(SchoolClass).where(SchoolClass.school_id == sid))
    db.execute(delete(Section).where(Section.school_id == sid))
    db.execute(delete(Student).where(Student.school_id == sid))
    db.execute(delete(LearningCompetency).where(LearningCompetency.code.like("DEMO-%")))
    db.execute(delete(Notification).where(Notification.user_id.in_(users)))
    db.execute(delete(UserSession).where(UserSession.user_id.in_(users)))
    db.execute(delete(AuditLog).where(AuditLog.user_id.in_(users)))
    db.execute(delete(TeacherProfile).where(TeacherProfile.user_id.in_(users)))
    db.execute(delete(User).where(User.id.in_(users)))
    db.execute(delete(School).where(School.id == sid))
    admin = db.scalar(select(User).where(User.username == "admin"))
    if admin is not None:
        db.execute(delete(UserSession).where(UserSession.user_id == admin.id))
        db.execute(delete(AuditLog).where(AuditLog.user_id == admin.id))
        db.delete(admin)
    db.flush()


def seed(db: Session, reset: bool = False) -> dict[str, Any]:
    bootstrap_reference_data(db)
    if reset:
        reset_demo(db)
    if db.scalar(select(School).where(School.school_code == SCHOOL_CODE)):
        return {"status": "skipped", "reason": "Demo data already present. Use --reset to recreate it."}
    rng = random.Random(20260617)
    now = _now()

    school = School(name="Demo Integrated School (Demonstration Only)", school_code=SCHOOL_CODE,
                    region="Demo Region", division="Demo Schools Division", district="Demo District",
                    address="Fictional address for demonstration", head_name="Dr. Juana Example (Demo)")
    db.add(school)
    db.flush()

    hashes = {k: hash_password(v) for k, v in DEMO_PASSWORDS.items()}
    if not db.scalar(select(User).where(User.username == "admin")):
        _user(db, "admin", "System Administrator (Demo)", "system_admin", None, hashes["admin"], "admin@example.org")
    _user(db, "schooladmin", "Rosa Example (Demo School Head)", "school_admin", school, hashes["schooladmin"],
          "schooladmin@example.org")
    t1 = _user(db, "teacher.reyes", "Ana Reyes (Demo)", "teacher", school, hashes["teacher"], "teacher.reyes@example.org")
    t2 = _user(db, "teacher.santos", "Mark Santos (Demo)", "teacher", school, hashes["teacher"],
               "teacher.santos@example.org")
    db.add_all([TeacherProfile(user_id=t1.id, school_id=school.id, employee_number="DEMO-T-001",
                               position="Teacher III", department="Mathematics"),
                TeacherProfile(user_id=t2.id, school_id=school.id, employee_number="DEMO-T-002",
                               position="Teacher II", department="Science")])

    g7 = db.scalar(select(GradeLevel).where(GradeLevel.code == "G7"))
    subjects = {}
    for code, name in SUBJECTS:
        s = db.scalar(select(Subject).where(Subject.code == code))
        if s is None:
            s = Subject(code=code, name=name)
            db.add(s)
        subjects[code] = s
    cv = db.scalar(select(CurriculumVersion).where(CurriculumVersion.name == "Illustrative Curriculum (Demo)"))
    if cv is None:
        cv = CurriculumVersion(name="Illustrative Curriculum (Demo)", effective_school_year=SCHOOL_YEAR,
                               description="Sample competencies for demonstration only. Replace with competencies "
                                           "from the official curriculum guide.")
        db.add(cv)
    db.flush()
    comps = {}
    for key, (subj, code, desc) in COMPETENCIES.items():
        c = LearningCompetency(curriculum_version_id=cv.id, subject_id=subjects[subj].id, grade_level_id=g7.id,
                               quarter=1, code=code, description=desc, is_illustrative=True,
                               source_reference="Illustrative sample created for the demo; not an official competency.")
        db.add(c)
        comps[key] = c
    db.flush()

    sampaguita = Section(school_id=school.id, grade_level_id=g7.id, name="Sampaguita", school_year=SCHOOL_YEAR,
                         adviser_id=t1.id)
    narra = Section(school_id=school.id, grade_level_id=g7.id, name="Narra", school_year=SCHOOL_YEAR, adviser_id=t2.id)
    db.add_all([sampaguita, narra])
    db.flush()
    math_s = SchoolClass(school_id=school.id, section_id=sampaguita.id, subject_id=subjects["MATH"].id, teacher_id=t1.id,
                         school_year=SCHOOL_YEAR, name="Mathematics 7 - Sampaguita")
    math_n = SchoolClass(school_id=school.id, section_id=narra.id, subject_id=subjects["MATH"].id, teacher_id=t1.id,
                         school_year=SCHOOL_YEAR, name="Mathematics 7 - Narra")
    sci_s = SchoolClass(school_id=school.id, section_id=sampaguita.id, subject_id=subjects["SCI"].id, teacher_id=t2.id,
                        school_year=SCHOOL_YEAR, name="Science 7 - Sampaguita")
    db.add_all([math_s, math_n, sci_s])
    db.flush()

    # learners (fictional) with portal accounts; one shared demo password hash
    student_role = _role(db, "student")
    learners: list[tuple[Student, float, SchoolClass]] = []
    pairs = [(f, la) for la in LAST for f in FIRST]
    rng.shuffle(pairs)
    for i in range(50):
        first, last = pairs[i]
        lrn = f"999{100000000 + i:09d}"[-12:]
        st = Student(school_id=school.id, lrn=lrn, first_name=first, last_name=last, sex=rng.choice(["M", "F"]),
                     grade_level_id=g7.id, created_by_id=t1.id)
        u = User(username=lrn, full_name=f"{first} {last}", password_hash=hashes["student"], role_id=student_role.id,
                 school_id=school.id, must_change_password=False)
        db.add_all([st, u])
        db.flush()
        st.user_id = u.id
        home = math_s if i < 32 else math_n
        db.add(Enrollment(class_id=home.id, student_id=st.id))
        if i < 32:
            db.add(Enrollment(class_id=sci_s.id, student_id=st.id))
        learners.append((st, rng.gauss(0.45, 1.0), home))
    db.flush()

    # question bank
    math_q = [_question(db, s, t1, school, subjects["MATH"], g7, comps) for s in MATH_ITEMS]
    extra_q = [_question(db, s, t1, school, subjects["MATH"], g7, comps) for s in MATH_EXTRA]
    sci_q = [_question(db, s, t2, school, subjects["SCI"], g7, comps) for s in SCI_ITEMS]

    # TOS for the math summative test
    entries = [{"competency_id": comps[k].id, "competency_text": comps[k].description, "instructional_hours": h}
               for k, h in (("int", 5), ("frac", 5), ("pct", 4), ("eq", 4))]
    tos = compute_tos(entries, 20, DEFAULT_COGNITIVE_WEIGHTS)
    bp = AssessmentBlueprint(owner_id=t1.id, school_id=school.id, title="Mathematics 7 Quarter 1 Summative TOS (Demo)",
                             subject_id=subjects["MATH"].id, grade_level_id=g7.id, quarter=1, school_year=SCHOOL_YEAR,
                             total_items=20, cognitive_weights=dict(DEFAULT_COGNITIVE_WEIGHTS),
                             notes="Demonstration TOS based on illustrative competencies.")
    for row in tos["entries"]:
        bp.entries.append(TosEntry(**{k: row[k] for k in (
            "competency_id", "competency_text", "instructional_hours", "weight_percent", "total_items", "remember",
            "understand", "apply", "analyze", "evaluate", "create", "item_placement", "sort_order")}))
    db.add(bp)
    db.flush()

    # assessments
    window_start = now - timedelta(days=14)
    summative = _assessment(
        db, t1, school, subjects["MATH"], g7, "Mathematics 7 - Quarter 1 Summative Test (Demo)", math_q,
        assessment_type="summative", duration_minutes=60, passing_percentage=75, randomize_questions=True,
        randomize_options=False, status="published", published_at=window_start, blueprint_id=bp.id,
        results_release="manual", results_released_at=now - timedelta(days=10),
        instructions="Read each question carefully. Choose or write the best answer. Show your solution for problem "
                     "solving items.")
    sci_quiz = _assessment(
        db, t2, school, subjects["SCI"], g7, "Science 7 - Quarter 1 Quiz (Demo)", sci_q, assessment_type="quiz",
        duration_minutes=40, passing_percentage=75, status="published", published_at=window_start,
        results_release="immediate", instructions="Answer all questions. You may review your answers before submitting.")
    asg_ms = ExaminationAssignment(assessment_id=summative.id, class_id=math_s.id, available_from=window_start,
                                   available_until=window_start + timedelta(days=2), created_by_id=t1.id)
    asg_mn = ExaminationAssignment(assessment_id=summative.id, class_id=math_n.id, available_from=window_start,
                                   available_until=window_start + timedelta(days=2), created_by_id=t1.id)
    asg_sci = ExaminationAssignment(assessment_id=sci_quiz.id, class_id=sci_s.id,
                                    available_from=window_start + timedelta(days=3),
                                    available_until=window_start + timedelta(days=4), created_by_id=t2.id)
    db.add_all([asg_ms, asg_mn, asg_sci])
    db.flush()

    active_quiz = _assessment(
        db, t1, school, subjects["MATH"], g7, "Mathematics 7 - Integers Quiz (Demo, open now)",
        [math_q[0], math_q[1], math_q[2], math_q[3], math_q[4], extra_q[0], extra_q[1]], assessment_type="quiz",
        duration_minutes=20, passing_percentage=75, randomize_questions=True, randomize_options=True,
        max_attempts=2, status="published", published_at=now - timedelta(hours=2), results_release="immediate",
        instructions="This short quiz checks your understanding of integer operations. You have 20 minutes.")
    db.add(ExaminationAssignment(assessment_id=active_quiz.id, class_id=math_s.id, available_from=now - timedelta(hours=2),
                                 available_until=now + timedelta(days=7), created_by_id=t1.id))
    db.add(ExaminationAssignment(assessment_id=active_quiz.id, class_id=math_n.id, available_from=now - timedelta(hours=2),
                                 available_until=now + timedelta(days=7), created_by_id=t1.id))
    upcoming = _assessment(
        db, t2, school, subjects["SCI"], g7, "Science 7 - Quarter 1 Long Test (Demo, upcoming)",
        sci_q[:7] + [sci_q[8]], assessment_type="long_test", duration_minutes=45, passing_percentage=75,
        status="published", published_at=now, results_release="manual", randomize_options=True,
        instructions="Long test covering scientific investigations and mixtures.")
    db.add(ExaminationAssignment(assessment_id=upcoming.id, class_id=sci_s.id, available_from=now + timedelta(days=3),
                                 available_until=now + timedelta(days=3, hours=4), created_by_id=t2.id))
    _assessment(db, t1, school, subjects["MATH"], g7, "Mathematics 7 - Quarter 2 Long Test (Demo draft)",
                [extra_q[2], math_q[5], math_q[6]], assessment_type="long_test", duration_minutes=45,
                status="draft", instructions="Draft assessment for demonstration.")
    db.flush()

    # simulated attempts graded by the real engine
    leave_pending = 3
    for st, theta, home in learners:
        asg = asg_ms if home is math_s else asg_mn
        start = window_start + timedelta(hours=rng.randint(1, 30))
        att = _take_exam(db, rng, summative, asg, st, theta, start)
        for ans in att.answers:
            if ans.grading_status in ("needs_review", "pending"):
                if ans.question.question_type == "essay" and home is math_s and leave_pending > 0 and st.id % 5 == 0:
                    continue
                _teacher_grade(db, ans, t1, theta, att.submitted_at + timedelta(days=1))
        if any(a.grading_status in ("needs_review", "pending") for a in att.answers):
            leave_pending -= 1
        recompute_result(db, att, finalized_by=t1.id)
        if home is math_s:
            st_att = _take_exam(db, rng, sci_quiz, asg_sci, st, theta + rng.gauss(0, 0.4),
                                window_start + timedelta(days=3, hours=rng.randint(1, 20)))
            for ans in st_att.answers:
                if ans.grading_status in ("needs_review", "pending"):
                    _teacher_grade(db, ans, t2, theta, st_att.submitted_at + timedelta(days=1))
            recompute_result(db, st_att, finalized_by=t2.id)
    db.flush()

    analyze(db, summative, persist=True)
    analyze(db, sci_quiz, persist=True)
    recs = generate_recommendations(db, math_s, t1) + generate_recommendations(db, math_n, t1) + \
        generate_recommendations(db, sci_s, t2)
    for r in recs[: max(4, len(recs) // 3)]:
        review_recommendation(r, "approved", "Reviewed during the demo setup.", t1 if r.class_id != sci_s.id else t2)
    db.add_all([
        Notification(user_id=t1.id, title="Welcome to ASSESSIFY",
                     message="This demo school contains illustrative data only.", link="/"),
        Notification(user_id=t1.id, title="Essays awaiting grading",
                     message="Some essay answers in the Quarter 1 Summative Test still need your review.",
                     link="/grading"),
    ])
    db.flush()
    return {
        "status": "created", "school": school.name, "learners": len(learners), "questions": len(math_q) + len(extra_q) + len(sci_q),
        "assessments": 5, "recommendations": len(recs),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Load ASSESSIFY demonstration data.")
    parser.add_argument("--reset", action="store_true", help="Delete existing demo data before seeding.")
    args = parser.parse_args()
    with SessionLocal() as db:
        result = seed(db, reset=args.reset)
        db.commit()
    logger.info("seed", extra={"result": result})
    print(result)
    if result["status"] == "created":
        print("\nDemo accounts (development only):")
        print(f"  System admin : admin / {DEMO_PASSWORDS['admin']}")
        print(f"  School admin : schooladmin / {DEMO_PASSWORDS['schooladmin']}")
        print(f"  Teachers     : teacher.reyes, teacher.santos / {DEMO_PASSWORDS['teacher']}")
        print(f"  Learners     : LRN 999100000000 to 999100000049 / {DEMO_PASSWORDS['student']}")


if __name__ == "__main__":
    main()
