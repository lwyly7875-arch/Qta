from __future__ import annotations

import io
import mimetypes
import re
import uuid
import zipfile
from datetime import timedelta
from urllib.parse import urlencode

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from ..config import get_config
from ..database import get_db
from ..deps import get_current_user, require_admin
from ..models import (
    AgentLog,
    ContentSource,
    DiscoveredVideo,
    ErrorLog,
    ProcessedVideo,
    Reciter,
    ScheduledPost,
    SelectedClip,
    TikTokConnection,
    User,
    utcnow,
)
from ..quran_meta import surah_list
from ..schemas import (
    AgentSettings,
    ApproveRequest,
    DiscoveryRequest,
    LoginRequest,
    ReciterCreate,
    ReciterUpdate,
    RightsUpdate,
    ScheduleReschedule,
    SettingsPatch,
    SourceToggle,
)
from ..security import (
    create_access_token,
    create_oauth_state,
    decode_oauth_state,
    verify_password,
)
from ..services.ai_agent import AIAgent
from ..services.app_settings import get_agent_settings, save_agent_settings, worker_heartbeat
from ..services.discovery import run_discovery
from ..services.logs import log_action, log_error
from ..services.pipeline import prepare_next_candidate, prepare_specific_candidate
from ..services.rights import apply_rights_update
from ..services.storage import StorageError, get_storage
from ..services.tiktok import (
    TikTokError,
    build_authorization_url,
    direct_eligibility,
    exchange_code_for_tokens,
    store_connection,
)
from ..time_utils import ensure_utc, parse_riyadh_local
from .serializers import (
    iso,
    serialize_error,
    serialize_log,
    serialize_post,
    serialize_reciter,
    serialize_source,
    serialize_user,
    serialize_video,
)

router = APIRouter()


# ---------------------------------------------------------------- auth


@router.post("/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(func.lower(User.email) == payload.email.lower()).first()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="البريد الإلكتروني أو كلمة المرور غير صحيحة")
    token = create_access_token(str(user.id), user.role)
    log_action(db, "auth", "login", f"تسجيل دخول: {user.email}", entity_type="user", entity_id=user.id, commit=True)
    return {"access_token": token, "token_type": "bearer", "expires_in": get_config().jwt_expire_minutes * 60, "user": serialize_user(user)}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return serialize_user(user)


# ---------------------------------------------------------------- dashboard


@router.get("/dashboard")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    settings = get_agent_settings(db)
    now = utcnow()
    found = db.query(func.count(DiscoveredVideo.id)).scalar() or 0
    eligible = (
        db.query(func.count(DiscoveredVideo.id))
        .filter(
            DiscoveredVideo.rights_status == "allowed",
            DiscoveredVideo.status.in_(["discovered", "eligible"]),
        )
        .scalar()
        or 0
    )
    needs_rights = (
        db.query(func.count(DiscoveredVideo.id))
        .filter(DiscoveredVideo.rights_status == "needs_permission", DiscoveredVideo.status != "rejected")
        .scalar()
        or 0
    )
    ready = db.query(func.count(ProcessedVideo.id)).filter(ProcessedVideo.status == "ready").scalar() or 0
    processing_failed = db.query(func.count(ProcessedVideo.id)).filter(ProcessedVideo.status == "failed").scalar() or 0
    published = db.query(func.count(ScheduledPost.id)).filter(ScheduledPost.status == "published").scalar() or 0
    awaiting = db.query(func.count(ScheduledPost.id)).filter(ScheduledPost.status == "awaiting_approval").scalar() or 0
    approved_waiting = db.query(func.count(ScheduledPost.id)).filter(ScheduledPost.status == "approved").scalar() or 0
    publishing = db.query(func.count(ScheduledPost.id)).filter(ScheduledPost.status == "publishing").scalar() or 0
    next_post = (
        db.query(ScheduledPost)
        .options(
            joinedload(ScheduledPost.processed_video)
            .joinedload(ProcessedVideo.selected_clip)
            .joinedload(SelectedClip.discovered_video),
            joinedload(ScheduledPost.published_post),
        )
        .filter(ScheduledPost.status.in_(["awaiting_approval", "approved", "publishing"]), ScheduledPost.scheduled_for >= now - timedelta(hours=12))
        .order_by(ScheduledPost.scheduled_for.asc())
        .first()
    )
    latest_errors = (
        db.query(ErrorLog).order_by(ErrorLog.created_at.desc()).limit(6).all()
    )
    recent_logs = db.query(AgentLog).order_by(AgentLog.created_at.desc()).limit(10).all()
    hb = worker_heartbeat(db)
    online = bool(hb and (now - ensure_utc(hb)).total_seconds() < 90)
    eligibility = direct_eligibility(db)
    report = AIAgent().daily_report(db, settings)
    return {
        "agent": {
            "online": online,
            "heartbeat": iso(hb),
            "state": "يعمل" if online else "متوقف",
            "ai_provider": report["provider"],
            "embedded_scheduler": get_config().embedded_scheduler,
        },
        "stats": {
            "found": found,
            "eligible": eligible,
            "needs_rights": needs_rights,
            "processed_ready": ready,
            "processing_failed": processing_failed,
            "published": published,
            "awaiting_approval": awaiting,
            "approved_waiting": approved_waiting,
            "publishing": publishing,
        },
        "next_publish": serialize_post(next_post) if next_post else None,
        "latest_errors": [serialize_error(e) for e in latest_errors],
        "recent_logs": [serialize_log(e) for e in recent_logs],
        "report": report,
        "settings": {
            "daily_count": settings.daily_count,
            "publish_time": settings.publish_time,
            "timezone": settings.timezone,
            "publishing_mode": settings.publishing_mode,
            "min_duration": settings.min_duration,
            "max_duration": settings.max_duration,
        },
        "tiktok": eligibility,
    }


@router.get("/quran/surahs")
def quran_surahs(user: User = Depends(get_current_user)):
    return {"items": surah_list()}


@router.get("/agent/report")
def agent_report(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    settings = get_agent_settings(db)
    return AIAgent().daily_report(db, settings)


@router.post("/agent/prepare-next")
def agent_prepare_next(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return prepare_next_candidate(db, trigger="manual", user_id=user.id)


# ---------------------------------------------------------------- reciters & sources


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


@router.get("/reciters")
def list_reciters(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Reciter).order_by(Reciter.priority.desc(), Reciter.name_ar).all()
    return {"items": [serialize_reciter(r) for r in rows]}


@router.post("/reciters", status_code=201)
def create_reciter(payload: ReciterCreate, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    base = _slugify(payload.slug or payload.name_en or payload.name_ar)
    if not base:
        base = f"reciter-{uuid.uuid4().hex[:8]}"
    slug = base[:100]
    if db.query(Reciter).filter(Reciter.slug == slug).first():
        slug = f"{slug[:90]}-{uuid.uuid4().hex[:6]}"
    reciter = Reciter(
        name_ar=payload.name_ar.strip(),
        name_en=payload.name_en.strip(),
        slug=slug,
        audio_source=payload.audio_source,
        source_edition=payload.source_edition,
        priority=payload.priority,
        is_active=payload.is_active,
    )
    db.add(reciter)
    db.flush()
    log_action(db, "reciters", "reciter_created", f"أضيف القارئ {reciter.name_ar}", entity_type="reciter", entity_id=reciter.id, commit=True, details={"name_ar": reciter.name_ar, "source": reciter.audio_source})
    db.refresh(reciter)
    return serialize_reciter(reciter)


@router.patch("/reciters/{reciter_id}")
def update_reciter(reciter_id: uuid.UUID, payload: ReciterUpdate, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    reciter = db.get(Reciter, reciter_id)
    if not reciter:
        raise HTTPException(status_code=404, detail="القارئ غير موجود")
    data = payload.model_dump(exclude_unset=True)
    clear_source = data.pop("clear_source", False)
    if "name_ar" in data and data["name_ar"]:
        reciter.name_ar = data["name_ar"].strip()
    if "name_en" in data and data["name_en"] is not None:
        reciter.name_en = data["name_en"].strip()
    if "priority" in data and data["priority"] is not None:
        reciter.priority = data["priority"]
    if "is_active" in data and data["is_active"] is not None:
        reciter.is_active = data["is_active"]
    if clear_source:
        reciter.audio_source = None
        reciter.source_edition = None
    elif "audio_source" in data or "source_edition" in data:
        new_source = data.get("audio_source", reciter.audio_source)
        new_edition = data.get("source_edition", reciter.source_edition)
        if bool(new_source) != bool(new_edition):
            raise HTTPException(status_code=422, detail="يجب تحديد نوع المصدر ومعرّف المصدر معًا")
        reciter.audio_source = new_source
        reciter.source_edition = new_edition
    log_action(db, "reciters", "reciter_updated", f"تم تعديل بيانات القارئ {reciter.name_ar}", entity_type="reciter", entity_id=reciter.id, details={"is_active": reciter.is_active, "priority": reciter.priority}, commit=True)
    db.refresh(reciter)
    return serialize_reciter(reciter)


@router.delete("/reciters/{reciter_id}")
def delete_reciter(reciter_id: uuid.UUID, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    reciter = db.get(Reciter, reciter_id)
    if not reciter:
        raise HTTPException(status_code=404, detail="القارئ غير موجود")
    name = reciter.name_ar
    db.delete(reciter)
    log_action(db, "reciters", "reciter_deleted", f"حُذف القارئ {name} من القائمة", entity_type="reciter", entity_id=reciter_id, details={"name": name}, commit=True)
    return {"ok": True}


@router.get("/sources")
def list_sources(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(ContentSource).order_by(ContentSource.provider).all()
    return {"items": [serialize_source(s) for s in rows], "tiktok_search_note": "TikTok لا يوفر واجهة API عامة للبحث في جميع الفيديوهات. موصل البحث في TikTok غير مفعّل ولا يتم استخدام الكشط أو بيانات دخول."}


@router.patch("/sources/{provider}")
def toggle_source(provider: str, payload: SourceToggle, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    source = db.query(ContentSource).filter(ContentSource.provider == provider).first()
    if not source:
        raise HTTPException(status_code=404, detail="المصدر غير موجود")
    if source.provider == "tiktok_public_search" and payload.is_enabled:
        raise HTTPException(status_code=409, detail="بحث TikTok العام غير متاح: لا توجد واجهة API عامة، ولا يُسمح بالكشط أو استخدام جلسات الدخول.")
    source.is_enabled = payload.is_enabled
    log_action(db, "discovery", "source_toggled", f"{'تفعيل' if payload.is_enabled else 'تعطيل'} مصدر {source.name}", details={"provider": provider, "is_enabled": payload.is_enabled}, commit=True)
    return serialize_source(source)


# ---------------------------------------------------------------- settings


@router.get("/settings")
def get_settings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    settings = get_agent_settings(db)
    return {
        "values": settings.model_dump(mode="json"),
        "tiktok": direct_eligibility(db),
        "storage_provider": get_storage().provider,
        "ai": {"configured": AIAgent().llm_configured, "provider": AIAgent().provider_label},
    }


@router.patch("/settings")
def update_settings(payload: SettingsPatch, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    before = get_agent_settings(db)
    if payload.publishing_mode == "direct":
        eligibility = direct_eligibility(db)
        if not eligibility["eligible"]:
            raise HTTPException(status_code=409, detail="لا يمكن تفعيل النشر المباشر قبل اكتمال متطلبات TikTok: " + "؛ ".join(eligibility["reasons"]))
    try:
        after = save_agent_settings(db, payload)
    except Exception as exc:  # pydantic ValidationError
        raise HTTPException(status_code=422, detail=str(exc)[:500]) from exc
    log_action(
        db,
        "settings",
        "settings_updated",
        "تم تحديث إعدادات الوكيل",
        details={"before": before.model_dump(mode="json"), "after": after.model_dump(mode="json"), "updated_by": str(user.id)},
        commit=True,
    )
    return {
        "values": after.model_dump(mode="json"),
        "tiktok": direct_eligibility(db),
        "storage_provider": get_storage().provider,
        "ai": {"configured": AIAgent().llm_configured, "provider": AIAgent().provider_label},
    }


# ---------------------------------------------------------------- discovery & library


@router.post("/discovery/run")
def discovery_run(payload: DiscoveryRequest, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return run_discovery(db, payload.surah_numbers, payload.reciter_ids, trigger=payload.trigger if payload.trigger in ("manual", "manual_panel") else "manual")


@router.get("/library")
def library(
    rights: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = None,
    limit: int = Query(default=60, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(DiscoveredVideo).options(
        joinedload(DiscoveredVideo.permission),
        joinedload(DiscoveredVideo.selected_clip).joinedload(SelectedClip.processed_video),
    )
    if rights:
        query = query.filter(DiscoveredVideo.rights_status == rights)
    if status_filter:
        query = query.filter(DiscoveredVideo.status == status_filter)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(or_(DiscoveredVideo.reciter_name.ilike(pattern), DiscoveredVideo.surah_name.ilike(pattern)))
    total = query.count()
    rows = query.order_by(DiscoveredVideo.created_at.desc()).offset(offset).limit(limit).all()
    rights_counts = dict(db.query(DiscoveredVideo.rights_status, func.count(DiscoveredVideo.id)).group_by(DiscoveredVideo.rights_status).all())
    status_counts = dict(db.query(DiscoveredVideo.status, func.count(DiscoveredVideo.id)).group_by(DiscoveredVideo.status).all())
    return {
        "items": [serialize_video(v, detailed=False) for v in rows],
        "total": total,
        "rights_counts": rights_counts,
        "status_counts": status_counts,
        "settings": {
            "min_duration": get_agent_settings(db).min_duration,
            "max_duration": get_agent_settings(db).max_duration,
        },
    }


@router.get("/library/{video_id}")
def library_item(video_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    video = (
        db.query(DiscoveredVideo)
        .options(
            joinedload(DiscoveredVideo.permission),
            joinedload(DiscoveredVideo.selected_clip).joinedload(SelectedClip.processed_video),
        )
        .filter(DiscoveredVideo.id == video_id)
        .first()
    )
    if not video:
        raise HTTPException(status_code=404, detail="المقطع غير موجود")
    return serialize_video(video, detailed=True)


@router.patch("/library/{video_id}/rights")
def update_rights(video_id: uuid.UUID, payload: RightsUpdate, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    video = db.get(DiscoveredVideo, video_id)
    if not video:
        raise HTTPException(status_code=404, detail="المقطع غير موجود")
    if video.selected_clip:
        raise HTTPException(status_code=409, detail="لا يمكن تغيير حقوق مقطع سبق اختياره")
    apply_rights_update(db, video, payload, user)
    return serialize_video(video, detailed=True)


@router.post("/library/{video_id}/prepare")
def prepare_candidate_endpoint(video_id: uuid.UUID, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return prepare_specific_candidate(db, video_id, user_id=user.id, trigger="manual_candidate")


# ---------------------------------------------------------------- schedule


@router.get("/schedule")
def list_schedule(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(ScheduledPost)
        .options(
            joinedload(ScheduledPost.processed_video)
            .joinedload(ProcessedVideo.selected_clip)
            .joinedload(SelectedClip.discovered_video),
            joinedload(ScheduledPost.published_post),
        )
        .order_by(ScheduledPost.scheduled_for.asc())
        .limit(400)
        .all()
    )
    eligibility = direct_eligibility(db)
    settings = get_agent_settings(db)
    return {
        "items": [serialize_post(p) for p in rows],
        "today": utcnow().isoformat(),
        "timezone": settings.timezone,
        "publishing_mode": settings.publishing_mode,
        "direct_eligible": eligibility["eligible"],
        "direct_reasons": eligibility["reasons"],
    }


def _get_post_or_404(db: Session, post_id: uuid.UUID) -> ScheduledPost:
    post = (
        db.query(ScheduledPost)
        .options(
            joinedload(ScheduledPost.processed_video)
            .joinedload(ProcessedVideo.selected_clip)
            .joinedload(SelectedClip.discovered_video),
            joinedload(ScheduledPost.published_post),
        )
        .filter(ScheduledPost.id == post_id)
        .first()
    )
    if not post:
        raise HTTPException(status_code=404, detail="المنشور غير موجود")
    return post


@router.patch("/schedule/{post_id}")
def reschedule_post(post_id: uuid.UUID, payload: ScheduleReschedule, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    post = _get_post_or_404(db, post_id)
    if post.status not in ("awaiting_approval", "approved"):
        raise HTTPException(status_code=409, detail="لا يمكن تعديل موعد منشور في هذه الحالة")
    try:
        new_time = parse_riyadh_local(payload.scheduled_for_local)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="صيغة الموعد غير صالحة") from exc
    if new_time <= utcnow() + timedelta(minutes=1):
        raise HTTPException(status_code=422, detail="الموعد الجديد يجب أن يكون في المستقبل")
    old = post.scheduled_for
    post.scheduled_for = new_time
    log_action(db, "scheduling", "post_rescheduled", f"عُدّل موعد المنشور إلى {payload.scheduled_for_local} بتوقيت الرياض", entity_type="scheduled_post", entity_id=post.id, details={"old": old.isoformat(), "new": new_time.isoformat(), "by": str(user.id)}, commit=True)
    return serialize_post(post)


@router.post("/schedule/{post_id}/approve")
def approve_post(post_id: uuid.UUID, payload: ApproveRequest, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    post = _get_post_or_404(db, post_id)
    if not payload.confirmed:
        raise HTTPException(status_code=422, detail="الموافقة الصريحة مطلوبة قبل إرسال أي منشور إلى TikTok")
    if post.status != "awaiting_approval":
        raise HTTPException(status_code=409, detail="المنشور ليس بانتظار الموافقة")
    settings = get_agent_settings(db)
    video = post.processed_video.selected_clip.discovered_video if post.processed_video and post.processed_video.selected_clip else None
    if settings.publishing_mode == "direct":
        eligibility = direct_eligibility(db)
        if not eligibility["eligible"]:
            raise HTTPException(status_code=409, detail="النشر المباشر غير مفعّل: " + "؛ ".join(eligibility["reasons"]))
        if not video or video.is_demo:
            raise HTTPException(status_code=409, detail="المحتوى التجريبي لا يمكن إرساله إلى TikTok")
        if not video or video.rights_status != "allowed":
            raise HTTPException(status_code=409, detail="حقوق الاستخدام غير موثقة")
    post.approved_at = utcnow()
    post.approved_by = user.id
    post.status = "approved"
    if payload.privacy_level:
        post.privacy_level = payload.privacy_level
    log_action(db, "publish", "post_approved", f"وافق المستخدم {user.email} صراحةً على نشر المنشور ({post.privacy_level})", entity_type="scheduled_post", entity_id=post.id, details={"confirmed": True, "privacy_level": post.privacy_level, "mode": settings.publishing_mode, "by": str(user.id)}, commit=True)
    return serialize_post(post)


@router.post("/schedule/{post_id}/cancel")
def cancel_post(post_id: uuid.UUID, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    post = _get_post_or_404(db, post_id)
    if post.status not in ("awaiting_approval", "approved"):
        raise HTTPException(status_code=409, detail="لا يمكن إلغاء منشور في هذه الحالة")
    post.status = "skipped"
    post.last_error = "أُلغي بواسطة المستخدم"
    log_action(db, "scheduling", "post_cancelled", "أُلغي المنشور المجدول بواسطة المستخدم", entity_type="scheduled_post", entity_id=post.id, details={"by": str(user.id)}, commit=True)
    return serialize_post(post)


@router.get("/schedule/{post_id}/export")
def export_post(post_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    post = _get_post_or_404(db, post_id)
    processed = post.processed_video
    if not processed or processed.status != "ready" or not processed.output_key:
        raise HTTPException(status_code=409, detail="الفيديو غير جاهز للتصدير")
    storage = get_storage()
    try:
        video_bytes = storage.read_bytes(processed.output_key)
    except StorageError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("video.mp4", video_bytes)
        archive.writestr("description.txt", post.caption.encode("utf-8"))
        info = (
            "Quran TikTok Agent - manual export\n"
            f"Scheduled for (Asia/Riyadh): {post.scheduled_for.isoformat()}\n"
            f"Reciter: {post.processed_video.selected_clip.discovered_video.reciter_name}\n"
            f"Surah: {post.processed_video.selected_clip.discovered_video.surah_name}\n"
            "This file is for manual publishing. Direct publishing requires TikTok's official approval.\n"
        )
        archive.writestr("publish-info.txt", info.encode("utf-8"))
    headers = {"Content-Disposition": f'attachment; filename="quran-post-{post.id}.zip"'}
    log_action(db, "publish", "manual_export", "تم تصدير الفيديو والوصف للنشر اليدوي", entity_type="scheduled_post", entity_id=post.id, details={"by": str(user.id)}, commit=True)
    return StreamingResponse(io.BytesIO(buffer.getvalue()), media_type="application/zip", headers=headers)


# ---------------------------------------------------------------- media


@router.get("/media/{key:path}")
def media(key: str, download: bool = False, user: User = Depends(get_current_user)):
    if ".." in key or key.startswith("/") or not key.startswith("processed/"):
        raise HTTPException(status_code=400, detail="مسار وسائط غير صالح")
    storage = get_storage()
    mime = mimetypes.guess_type(key)[0] or "application/octet-stream"
    try:
        local = storage.local_path(key)
        if local is not None:
            if download:
                return FileResponse(local, media_type=mime, filename=local.name)
            return FileResponse(local, media_type=mime)
        data = storage.read_bytes(key)
    except StorageError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    headers = {"Content-Disposition": f'attachment; filename="{key.rsplit("/", 1)[-1]}"'} if download else {}
    return Response(content=data, media_type=mime, headers=headers)


# ---------------------------------------------------------------- logs


@router.get("/logs")
def list_logs(
    category: str | None = None,
    level: str | None = None,
    limit: int = Query(default=80, ge=1, le=300),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(AgentLog)
    if category:
        query = query.filter(AgentLog.category == category)
    if level:
        query = query.filter(AgentLog.level == level)
    total = query.count()
    rows = query.order_by(AgentLog.created_at.desc()).offset(offset).limit(limit).all()
    categories = [r[0] for r in db.query(AgentLog.category).distinct().order_by(AgentLog.category).all()]
    errors = db.query(ErrorLog).order_by(ErrorLog.created_at.desc()).limit(30).all()
    return {
        "items": [serialize_log(r) for r in rows],
        "total": total,
        "categories": categories,
        "errors": [serialize_error(e) for e in errors],
    }


# ---------------------------------------------------------------- TikTok OAuth & status


@router.get("/tiktok/connect-url")
def tiktok_connect_url(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    cfg = get_config()
    missing = []
    if not cfg.tiktok_client_key:
        missing.append("TIKTOK_CLIENT_KEY")
    if not cfg.tiktok_client_secret:
        missing.append("TIKTOK_CLIENT_SECRET")
    if not cfg.tiktok_redirect_uri:
        missing.append("TIKTOK_REDIRECT_URI")
    if not cfg.token_encryption_key:
        missing.append("TOKEN_ENCRYPTION_KEY")
    if missing:
        raise HTTPException(status_code=409, detail="إعدادات TikTok غير مكتملة: " + "، ".join(missing))
    state = create_oauth_state(str(user.id))
    url = build_authorization_url(state)
    log_action(db, "tiktok", "oauth_started", "بدأ المستخدم ربط حساب TikTok عبر OAuth الرسمي", entity_type="user", entity_id=user.id, commit=True)
    return {"authorization_url": url}


@router.get("/tiktok/oauth/callback")
def tiktok_oauth_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
    db: Session = Depends(get_db),
):
    cfg = get_config()
    base = cfg.frontend_url.rstrip("/")
    if error:
        log_action(db, "tiktok", "oauth_denied", f"رفض المستخدم أو فشل تفويض TikTok: {error}", level="warning", details={"error": error, "description": (error_description or "")[:300]}, commit=True)
        return RedirectResponse(f"{base}/settings?tiktok=error&reason=" + urlencode({"r": error}), status_code=302)
    if not code or not state:
        return RedirectResponse(f"{base}/settings?tiktok=error&reason=missing_params", status_code=302)
    try:
        state_payload = decode_oauth_state(state)
        user_id = uuid.UUID(str(state_payload.get("sub")))
    except (jwt.PyJWTError, ValueError):
        log_action(db, "tiktok", "oauth_invalid_state", "رُفض طلب OAuth بحالة غير صالحة أو منتهية", level="warning", commit=True)
        return RedirectResponse(f"{base}/settings?tiktok=error&reason=invalid_state", status_code=302)
    user = db.get(User, user_id)
    if not user or not user.is_active or user.role not in ("admin", "editor"):
        return RedirectResponse(f"{base}/settings?tiktok=error&reason=user_unavailable", status_code=302)
    try:
        token_data = exchange_code_for_tokens(code)
        store_connection(db, user, token_data)
    except TikTokError as exc:
        log_error(db, "tiktok", exc.code, f"فشل ربط TikTok عبر OAuth: {str(exc)[:400]}", entity_type="user", entity_id=user.id, commit=True)
        return RedirectResponse(f"{base}/settings?tiktok=error&reason=" + urlencode({"r": exc.code}), status_code=302)
    return RedirectResponse(f"{base}/settings?tiktok=connected", status_code=302)


@router.post("/tiktok/disconnect")
def tiktok_disconnect(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    connection = db.query(TikTokConnection).filter(TikTokConnection.user_id == user.id).first()
    if connection:
        db.delete(connection)
        log_action(db, "tiktok", "oauth_disconnected", "تم فصل حساب TikTok ومسح الرموز المشفرة", entity_type="user", entity_id=user.id, commit=True)
    return {"ok": True, "tiktok": direct_eligibility(db)}
