"""System settings and AI provider configuration."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import DB, ActiveUser, require_permission
from app.core.security import encrypt_secret
from app.models import AIRequestLog, User
from app.services.ai.providers import PROVIDERS, AIProviderError, get_provider, log_request, resolve_key
from app.services.audit import audit
from app.services.settings_service import DEFAULT_SETTINGS, get_setting, set_setting

router = APIRouter(prefix="/settings", tags=["System settings"])

EDITABLE = {"general", "item_analysis", "analytics", "security", "ai"}


class SettingsOut(BaseModel):
    settings: dict[str, Any]
    descriptions: dict[str, str]


def _validate(key: str, value: dict[str, Any]) -> list[str]:
    errors = []
    try:
        if key == "item_analysis":
            if not 0.1 <= float(value["group_fraction"]) <= 0.5:
                errors.append("Upper/lower group fraction must be between 0.10 and 0.50.")
            if not 0 < float(value["difficulty_difficult_max"]) < float(value["difficulty_easy_min"]) < 1:
                errors.append("Difficulty thresholds must satisfy 0 < difficult max < easy min < 1.")
            if not (float(value["discrimination_fair_min"]) < float(value["discrimination_good_min"])
                    < float(value["discrimination_very_good_min"]) <= 1):
                errors.append("Discrimination thresholds must increase: fair < good < very good <= 1.")
            if int(value["min_examinees_any"]) < 2 or int(value["min_examinees_reliable"]) < int(value["min_examinees_any"]):
                errors.append("Minimum examinee counts must be at least 2 and reliable >= minimum.")
        elif key == "analytics":
            if not 0 < float(value["developing_threshold"]) < float(value["mastery_threshold"]) <= 100:
                errors.append("Thresholds must satisfy 0 < developing < mastery <= 100.")
            if int(value["min_items_per_competency"]) < 1:
                errors.append("Minimum items per competency must be at least 1.")
        elif key == "security":
            if not 3 <= int(value["max_failed_logins"]) <= 20:
                errors.append("Max failed sign-ins must be between 3 and 20.")
            if not 1 <= int(value["session_ttl_hours"]) <= 72:
                errors.append("Session lifetime must be between 1 and 72 hours.")
        elif key == "ai":
            if value.get("provider") not in ("template", *PROVIDERS):
                errors.append("Unknown AI provider.")
            if not 0 <= float(value.get("temperature", 0.4)) <= 1:
                errors.append("Temperature must be between 0 and 1.")
        elif key == "general":
            if not 0 <= float(value["default_passing_percentage"]) <= 100:
                errors.append("Passing percentage must be between 0 and 100.")
    except (KeyError, TypeError, ValueError) as exc:
        errors.append(f"Invalid or missing value: {exc}")
    return errors


@router.get("", response_model=SettingsOut)
def read_settings(db: DB, user: User = Depends(require_permission("settings.manage"))):
    return SettingsOut(settings={k: get_setting(db, k) for k in EDITABLE},
                       descriptions={k: v["description"] for k, v in DEFAULT_SETTINGS.items() if k in EDITABLE})


@router.get("/notice")
def privacy_notice(db: DB) -> dict[str, str]:
    """Platform name and data-privacy notice. Public: shown on the sign-in page before authentication."""
    general = get_setting(db, "general")
    return {"platform_name": str(general.get("platform_name") or "ASSESSIFY"),
            "data_privacy_notice": str(general.get("data_privacy_notice") or "")}


@router.get("/public")
def public_settings(db: DB, user: ActiveUser) -> dict[str, Any]:
    """Non-sensitive settings every signed-in user may read (thresholds shown in analytics UI)."""
    general = get_setting(db, "general")
    return {"general": general, "analytics": get_setting(db, "analytics"),
            "item_analysis": get_setting(db, "item_analysis"),
            "ai_provider": get_setting(db, "ai").get("provider", "template")}


@router.put("/{key}")
def update_setting(key: str, value: dict[str, Any], request: Request, db: DB,
                   user: User = Depends(require_permission("settings.manage"))) -> dict[str, Any]:
    if key not in EDITABLE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown setting group.")
    if key == "ai" and not user.has_permission("ai.configure"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot configure AI providers.")
    current = get_setting(db, key)
    unknown = sorted(set(value) - set(DEFAULT_SETTINGS[key]["value"]))
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown setting(s): {', '.join(unknown)}")
    merged = {**current, **value}
    errors = _validate(key, merged)
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(errors))
    before = get_setting(db, key)
    set_setting(db, key, merged, user.id)
    audit(db, user, "settings.updated", "setting", key, {"before": before, "after": merged}, request)
    db.commit()
    return merged


# ---------------------------------------------------------------- AI providers
class AIKeyIn(BaseModel):
    provider: str
    api_key: str | None = Field(default=None, max_length=500, description="Empty or null removes the stored key")


@router.get("/ai/status")
def ai_status(db: DB, user: User = Depends(require_permission("ai.configure"))) -> dict[str, Any]:
    cfg = get_setting(db, "ai")
    providers = []
    for name in PROVIDERS:
        key, source = resolve_key(db, name)
        providers.append({"name": name, "configured": bool(key), "key_source": source,
                          "key_hint": f"…{key[-4:]}" if key and len(key) > 8 else None,
                          "model": cfg.get(f"{name}_model")})
    since = datetime.now(timezone.utc) - timedelta(days=30)
    usage = db.execute(
        select(AIRequestLog.provider, AIRequestLog.status, func.count(AIRequestLog.id))
        .where(AIRequestLog.created_at >= since).group_by(AIRequestLog.provider, AIRequestLog.status)
    ).all()
    active = cfg.get("provider", "template")
    active_ready = active == "template" or any(p["name"] == active and p["configured"] for p in providers)
    return {
        "active_provider": active, "active_ready": active_ready, "providers": providers, "settings": cfg,
        "usage_30d": [{"provider": p, "status": s, "count": c} for p, s, c in usage],
        "privacy": "Only teacher-provided curriculum content is sent to external AI providers. Learner names, LRNs and "
                   "other identifiers are never included. Essay assistance must be explicitly enabled.",
    }


@router.put("/ai/keys")
def set_ai_key(payload: AIKeyIn, request: Request, db: DB,
               user: User = Depends(require_permission("ai.configure"))) -> dict[str, Any]:
    if payload.provider not in PROVIDERS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown provider.")
    keys = dict(get_setting(db, "ai_keys"))
    if payload.api_key and payload.api_key.strip():
        if len(payload.api_key.strip()) < 16:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This does not look like a valid API key.")
        keys[payload.provider] = encrypt_secret(payload.api_key.strip())
        action = "ai.key_set"
    else:
        keys.pop(payload.provider, None)
        action = "ai.key_removed"
    set_setting(db, "ai_keys", keys, user.id)
    audit(db, user, action, "setting", "ai_keys", {"provider": payload.provider}, request)  # never log the key
    db.commit()
    return {"provider": payload.provider, "stored": payload.provider in keys}


@router.post("/ai/test")
def test_ai(request: Request, db: DB, provider: str | None = None,
            user: User = Depends(require_permission("ai.configure"))) -> dict[str, Any]:
    name = provider or get_setting(db, "ai").get("provider", "template")
    if name == "template":
        return {"ok": True, "provider": "template", "message": "The built-in template engine is always available."}
    p = get_provider(db, name)
    if p is None:
        return {"ok": False, "provider": name, "message": "No API key is configured for this provider."}
    started = time.perf_counter()
    try:
        reply = p.complete("You are a connectivity test.", 'Reply with the JSON {"ok": true}.', json_mode=True,
                           max_tokens=50)
        log_request(db, user.id, name, "connection_test", "success", started)
        db.commit()
        return {"ok": True, "provider": name, "message": "Connection successful.", "sample": reply[:100]}
    except AIProviderError as exc:
        log_request(db, user.id, name, "connection_test", "error", started, str(exc))
        db.commit()
        return {"ok": False, "provider": name, "message": str(exc)[:300]}
