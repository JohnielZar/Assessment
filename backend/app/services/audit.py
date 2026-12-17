"""Audit trail and in-app notifications."""
from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.logging import logger
from app.core.rate_limit import client_ip
from app.models import AuditLog, Notification, User


def audit(
    db: Session,
    user: User | None,
    action: str,
    entity_type: str | None = None,
    entity_id: Any = None,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    entry = AuditLog(
        user_id=user.id if user else None,
        school_id=user.school_id if user else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=details or {},
        ip_address=client_ip(request) if request else None,
    )
    db.add(entry)
    logger.info("audit", extra={"action": action, "entity": entity_type, "entity_id": entry.entity_id,
                                "user_id": entry.user_id})


def notify(db: Session, user_id: int | None, title: str, message: str = "", link: str | None = None) -> None:
    if user_id is None:
        return
    db.add(Notification(user_id=user_id, title=title, message=message, link=link))
