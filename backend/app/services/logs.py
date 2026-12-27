import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models import AgentLog, ErrorLog


def log_action(
    db: Session,
    category: str,
    action: str,
    message: str,
    *,
    level: str = "info",
    entity_type: str | None = None,
    entity_id: uuid.UUID | str | None = None,
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> AgentLog:
    entry = AgentLog(
        level=level,
        category=category,
        action=action,
        message=message,
        entity_type=entity_type,
        entity_id=uuid.UUID(str(entity_id)) if entity_id else None,
        details=details or {},
    )
    db.add(entry)
    if commit:
        db.commit()
    return entry


def log_error(
    db: Session,
    stage: str,
    code: str,
    message: str,
    *,
    entity_type: str | None = None,
    entity_id: uuid.UUID | str | None = None,
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> ErrorLog:
    entry = ErrorLog(
        stage=stage,
        code=code,
        message=message,
        entity_type=entity_type,
        entity_id=uuid.UUID(str(entity_id)) if entity_id else None,
        details=details or {},
    )
    db.add(entry)
    log_action(
        db,
        "error",
        f"{stage}:{code}",
        message,
        level="error",
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
    )
    if commit:
        db.commit()
    return entry


def resolve_errors(
    db: Session, stage: str, code: str | None = None, entity_id: uuid.UUID | str | None = None
) -> int:
    query = db.query(ErrorLog).filter(ErrorLog.stage == stage, ErrorLog.resolved_at.is_(None))
    if code:
        query = query.filter(ErrorLog.code == code)
    if entity_id:
        query = query.filter(ErrorLog.entity_id == uuid.UUID(str(entity_id)))
    now = datetime.now(timezone.utc)
    count = 0
    for item in query.all():
        item.resolved_at = now
        count += 1
    return count
