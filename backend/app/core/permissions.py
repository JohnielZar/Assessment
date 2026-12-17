"""Role and permission catalogue.

Permissions are stored in the database (roles, permissions, role_permissions) so a system
administrator can adjust them. This module defines the canonical codes and the defaults
installed by migrations/seed.
"""
from __future__ import annotations

SYSTEM_ADMIN = "system_admin"
SCHOOL_ADMIN = "school_admin"
TEACHER = "teacher"
STUDENT = "student"

ROLE_LABELS = {
    SYSTEM_ADMIN: "System Administrator",
    SCHOOL_ADMIN: "School Administrator",
    TEACHER: "Teacher",
    STUDENT: "Student",
}

PERMISSIONS: dict[str, str] = {
    "users.manage": "Create, update and deactivate any user account",
    "users.manage_school": "Manage teacher and learner accounts within own school",
    "roles.manage": "Edit role-permission assignments",
    "schools.manage": "Create and edit schools",
    "settings.manage": "Change system settings",
    "ai.configure": "Configure AI providers and keys",
    "audit.view": "View audit logs",
    "curriculum.manage": "Manage grade levels, subjects and curriculum versions",
    "competencies.manage": "Create and verify learning competencies",
    "sections.manage": "Manage sections",
    "classes.manage": "Manage classes and enrollments",
    "students.manage": "Register and manage learners",
    "questions.manage": "Manage the question bank",
    "tos.manage": "Create tables of specifications",
    "assessments.manage": "Create, publish and assign assessments",
    "grading.manage": "Grade examination attempts",
    "analytics.view": "View analytics for own classes",
    "analytics.school": "View school-wide analytics",
    "reports.generate": "Generate reports for own classes",
    "reports.school": "Generate consolidated school reports",
    "interventions.manage": "Review intervention recommendations",
    "ai.use": "Use AI generation and the AI teaching assistant",
    "exams.take": "Take assigned examinations",
    "results.view_own": "View own released results",
}

_TEACHING = [
    "competencies.manage",
    "classes.manage",
    "students.manage",
    "questions.manage",
    "tos.manage",
    "assessments.manage",
    "grading.manage",
    "analytics.view",
    "reports.generate",
    "interventions.manage",
    "ai.use",
]

DEFAULT_ROLE_PERMISSIONS: dict[str, list[str]] = {
    SYSTEM_ADMIN: [p for p in PERMISSIONS if p not in ("exams.take", "results.view_own")],
    SCHOOL_ADMIN: [
        "users.manage_school",
        "sections.manage",
        "classes.manage",
        "students.manage",
        "competencies.manage",
        "analytics.view",
        "analytics.school",
        "reports.generate",
        "reports.school",
        "audit.view",
        "interventions.manage",
        "ai.use",
    ],
    TEACHER: _TEACHING,
    STUDENT: ["exams.take", "results.view_own"],
}

# Permissions that can never be removed from the system administrator role (prevents lock-out).
PROTECTED_ADMIN_PERMISSIONS = {"users.manage", "roles.manage", "settings.manage"}
