"""Runtime-configurable system settings stored in the database, with safe defaults."""
from __future__ import annotations

import copy
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SystemSetting

DEFAULT_SETTINGS: dict[str, dict[str, Any]] = {
    "general": {
        "description": "Platform-wide general settings",
        "value": {
            "platform_name": "ASSESSIFY",
            "current_school_year": "2026-2027",
            "default_passing_percentage": 75,
            "data_privacy_notice": (
                "Learner information is processed only for instruction and assessment purposes in "
                "accordance with the Data Privacy Act of 2012 (RA 10173)."
            ),
        },
    },
    "item_analysis": {
        "description": "Item analysis thresholds and grouping method",
        "value": {
            "group_fraction": 0.27,
            "difficulty_easy_min": 0.71,
            "difficulty_difficult_max": 0.29,
            "discrimination_very_good_min": 0.40,
            "discrimination_good_min": 0.30,
            "discrimination_fair_min": 0.20,
            "min_examinees_reliable": 30,
            "min_examinees_any": 10,
            "nonfunctional_distractor_pct": 5.0,
            "count_omitted_as_incorrect": True,
        },
    },
    "analytics": {
        "description": "Competency mastery and intervention criteria",
        "value": {
            "mastery_threshold": 75.0,
            "developing_threshold": 50.0,
            "enrichment_threshold": 90.0,
            "min_items_per_competency": 2,
            "class_reinforcement_threshold": 60.0,
        },
    },
    "ai": {
        "description": "AI provider selection and data-processing permissions",
        "value": {
            "provider": "template",
            "openai_model": "gpt-4o-mini",
            "anthropic_model": "claude-opus-5-5",
            "gemini_model": "gemini-2.0-flash",
            "allow_ai_essay_assist": False,
            "temperature": 0.4,
        },
    },
    "ai_keys": {
        "description": "Encrypted AI provider API keys (never returned by the API)",
        "value": {},
        "is_secret": True,
    },
    "security": {
        "description": "Authentication hardening",
        "value": {"max_failed_logins": 5, "lockout_minutes": 15, "session_ttl_hours": 12},
    },
}


def ensure_default_settings(db: Session) -> None:
    existing = {s.key: s for s in db.scalars(select(SystemSetting))}
    for key, meta in DEFAULT_SETTINGS.items():
        row = existing.get(key)
        if row is None:
            db.add(
                SystemSetting(
                    key=key,
                    value=copy.deepcopy(meta["value"]),
                    description=meta["description"],
                    is_secret=meta.get("is_secret", False),
                )
            )
        elif isinstance(row.value, dict) and isinstance(meta["value"], dict):
            # add newly introduced keys without overwriting admin changes
            missing = {k: v for k, v in meta["value"].items() if k not in row.value}
            if missing:
                row.value = {**row.value, **missing}
    db.flush()


def get_setting(db: Session, key: str) -> dict[str, Any]:
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    default = copy.deepcopy(DEFAULT_SETTINGS.get(key, {}).get("value", {}))
    if row is None or not isinstance(row.value, dict):
        return default
    return {**default, **row.value}


def set_setting(db: Session, key: str, value: dict[str, Any], user_id: int | None) -> SystemSetting:
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    if row is None:
        meta = DEFAULT_SETTINGS.get(key, {"description": key})
        row = SystemSetting(key=key, description=meta.get("description", key), is_secret=meta.get("is_secret", False))
        db.add(row)
    row.value = value
    row.updated_by_id = user_id
    db.flush()
    return row
