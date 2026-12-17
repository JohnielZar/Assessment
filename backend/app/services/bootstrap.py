"""Idempotent installation of reference data (roles, permissions, grade levels, settings)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import DEFAULT_ROLE_PERMISSIONS, PERMISSIONS, ROLE_LABELS
from app.models import GradeLevel, Permission, Role
from app.services.settings_service import ensure_default_settings

GRADE_LEVELS = [
    ("K", "Kindergarten", "Key Stage 1", 0),
    *[(f"G{n}", f"Grade {n}", "Key Stage 1" if n <= 3 else "Key Stage 2", n) for n in range(1, 7)],
    *[(f"G{n}", f"Grade {n}", "Key Stage 3 (Junior High School)", n) for n in range(7, 11)],
    *[(f"G{n}", f"Grade {n}", "Key Stage 4 (Senior High School)", n) for n in range(11, 13)],
]


def bootstrap_reference_data(db: Session) -> None:
    perms = {p.code: p for p in db.scalars(select(Permission))}
    for code, description in PERMISSIONS.items():
        if code not in perms:
            perms[code] = Permission(code=code, description=description)
            db.add(perms[code])
    db.flush()

    roles = {r.code: r for r in db.scalars(select(Role))}
    for code, label in ROLE_LABELS.items():
        if code not in roles:
            role = Role(code=code, name=label, description=label)
            role.permissions = [perms[c] for c in DEFAULT_ROLE_PERMISSIONS[code]]
            db.add(role)
    db.flush()

    existing_levels = {g.code for g in db.scalars(select(GradeLevel))}
    for code, name, stage, order in GRADE_LEVELS:
        if code not in existing_levels:
            db.add(GradeLevel(code=code, name=name, key_stage=stage, sort_order=order))
    ensure_default_settings(db)
    db.flush()
