from __future__ import annotations

from datetime import date
from urllib.parse import urlparse
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import DiscoveredVideo, UsagePermission, User, utcnow
from ..schemas import RightsUpdate
from .logs import log_action, resolve_errors

VALID_RIGHTS = {"allowed", "needs_permission", "not_allowed", "unknown"}


def validate_rights(payload: RightsUpdate, today: date | None = None) -> list[str]:
    errors: list[str] = []
    if payload.status not in VALID_RIGHTS:
        errors.append("حالة الحقوق غير صالحة")
    if payload.status != "allowed":
        return errors
    if not payload.rights_holder_name.strip():
        errors.append("اسم صاحب التسجيل مطلوب عند توثيق الإذن")
    if not payload.obtained_at:
        errors.append("تاريخ الحصول على الإذن مطلوب")
    elif payload.obtained_at > (today or date.today()):
        errors.append("تاريخ الإذن لا يمكن أن يكون في المستقبل")
    if not payload.license_type.strip():
        errors.append("نوع الترخيص مطلوب")
    evidence = payload.evidence_url.strip()
    if not evidence:
        errors.append("دليل الإذن أو رابطه مطلوب")
    else:
        parsed = urlparse(evidence)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            errors.append("دليل الإذن يجب أن يكون رابطًا صحيحًا يبدأ بـ http أو https")
    return errors


def rights_is_documented(video: DiscoveredVideo) -> bool:
    """Any allowed clip must have a complete, valid permission record."""
    perm = video.permission
    if video.rights_status != "allowed" or perm is None or perm.status != "allowed":
        return False
    if not perm.rights_holder_name.strip() or not perm.license_type.strip() or not perm.obtained_at:
        return False
    parsed = urlparse(perm.evidence_url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def apply_rights_update(
    db: Session, video: DiscoveredVideo, payload: RightsUpdate, user: User
) -> UsagePermission:
    errors = validate_rights(payload)
    if errors:
        raise HTTPException(status_code=422, detail="؛ ".join(errors))
    permission = video.permission or UsagePermission(discovered_video_id=video.id)
    permission.status = payload.status
    permission.rights_holder_name = payload.rights_holder_name.strip()
    permission.obtained_at = payload.obtained_at
    permission.license_type = payload.license_type.strip()
    permission.evidence_url = payload.evidence_url.strip()
    permission.notes = payload.notes.strip()
    permission.verified_by = user.id
    if permission not in db:
        db.add(permission)
    video.permission = permission
    video.rights_status = payload.status
    if payload.status == "allowed":
        # Re-open a rejected/needs-rights candidate once rights are documented.
        if video.status in ("rejected", "needs_permission", "discovered"):
            video.status = "eligible"
        video.rejection_reason = None
        resolve_errors(db, "rights", entity_id=video.id)
    else:
        if video.status in ("eligible", "needs_permission"):
            video.status = "needs_permission" if payload.status == "needs_permission" else "rejected"
            video.rejection_reason = "الحقوق غير موثقة للاستخدام"
    db.add(permission)
    log_action(
        db,
        "rights",
        "permission_updated",
        f"تم تحديث حالة الحقوق للمقطع «{video.surah_name}» بصوت {video.reciter_name} إلى {payload.status}",
        entity_type="discovered_video",
        entity_id=video.id,
        details={
            "status": payload.status,
            "rights_holder_name": payload.rights_holder_name,
            "license_type": payload.license_type,
            "obtained_at": payload.obtained_at.isoformat() if payload.obtained_at else None,
            "evidence_url": payload.evidence_url,
            "updated_by": str(user.id),
        },
    )
    db.commit()
    db.refresh(video)
    return permission
