from datetime import datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from ..models import Setting, utcnow
from ..schemas import AgentSettings, SettingsPatch

AGENT_SETTINGS_KEY = "agent_settings"
HEARTBEAT_KEY = "worker_heartbeat"


def get_agent_settings(db: Session) -> AgentSettings:
    row = db.query(Setting).filter(Setting.key == AGENT_SETTINGS_KEY).first()
    if not row:
        return AgentSettings()
    try:
        return AgentSettings.model_validate(row.value or {})
    except ValidationError:
        return AgentSettings()


def save_agent_settings(db: Session, patch: SettingsPatch | dict[str, Any]) -> AgentSettings:
    current = get_agent_settings(db)
    data = patch.model_dump(exclude_unset=True) if isinstance(patch, SettingsPatch) else dict(patch)
    merged = {**current.model_dump(), **data}
    validated = AgentSettings.model_validate(merged)
    row = db.query(Setting).filter(Setting.key == AGENT_SETTINGS_KEY).first()
    stored = validated.model_dump(mode="json")
    if row:
        row.value = stored
    else:
        db.add(Setting(key=AGENT_SETTINGS_KEY, value=stored))
    db.commit()
    return validated


def set_setting_value(db: Session, key: str, value: dict[str, Any], commit: bool = True) -> None:
    row = db.query(Setting).filter(Setting.key == key).first()
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))
    if commit:
        db.commit()


def get_setting_value(db: Session, key: str, default: dict[str, Any] | None = None) -> dict[str, Any]:
    row = db.query(Setting).filter(Setting.key == key).first()
    return row.value if row else (default or {})


def touch_worker_heartbeat(db: Session, job: str) -> None:
    set_setting_value(db, HEARTBEAT_KEY, {"at": utcnow().isoformat(), "job": job}, commit=True)


def worker_heartbeat(db: Session) -> datetime | None:
    data = get_setting_value(db, HEARTBEAT_KEY)
    raw = data.get("at")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None
