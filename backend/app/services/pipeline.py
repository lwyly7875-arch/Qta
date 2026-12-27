"""Daily content pipeline: select -> process -> validate -> schedule."""
from __future__ import annotations

import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..config import get_config
from ..models import (
    DiscoveredVideo,
    ProcessedVideo,
    ScheduledPost,
    SelectedClip,
    User,
    utcnow,
)
from ..schemas import AgentSettings
from ..time_utils import ensure_utc, next_available_slot, to_riyadh
from .ai_agent import AIAgent, CandidateEvaluation
from .app_settings import get_agent_settings
from .logs import log_action, log_error, resolve_errors
from .selection import (
    SelectionDecision,
    candidate_exclusion_reasons,
    create_selected_clip,
    select_next_candidate,
)
from .storage import StorageError, get_storage
from .video_engine import (
    MediaValidationError,
    ProcessingError,
    assemble_clip,
    download_audio,
)

ACTIVE_POST_STATUSES = ("awaiting_approval", "approved", "publishing", "published")


def _existing_counts(db: Session) -> dict:
    counts: dict = {}
    posts = (
        db.query(ScheduledPost)
        .filter(ScheduledPost.status.in_(("awaiting_approval", "approved", "publishing", "published")))
        .all()
    )
    for post in posts:
        day = to_riyadh(post.scheduled_for).date()
        counts[day] = counts.get(day, 0) + 1
    return counts


def _process_attempts(
    db: Session,
    clip: SelectedClip,
    video: DiscoveredVideo,
    processed: ProcessedVideo,
    settings: AgentSettings,
) -> bool:
    """Try to process a clip within the configured retry policy. Never schedules corrupt files."""
    cfg = get_config()
    storage = get_storage()
    ai = AIAgent()
    workroot = Path(cfg.storage_root).resolve() / "tmp"
    workroot.mkdir(parents=True, exist_ok=True)

    for attempt in range(1, processed.max_attempts + 1):
        workdir = workroot / f"{processed.id}-{uuid.uuid4().hex[:8]}"
        processed.status = "processing"
        processed.attempt_count = attempt
        processed.started_at = utcnow()
        processed.error_message = None
        db.commit()
        try:
            audio_paths = download_audio(list(video.audio_urls or []), workdir)
            out_path, thumb_path, meta = assemble_clip(
                audio_paths,
                surah_name=video.surah_name,
                reciter_name=video.reciter_name,
                ayah_text=video.ayah_text,
                ayah_from=video.ayah_from,
                ayah_to=video.ayah_to,
                surah_number=video.surah_number,
                settings=settings,
                workdir=workdir,
            )
            key_base = f"processed/{processed.id}"
            video_key = f"{key_base}/video.mp4"
            thumb_key = f"{key_base}/thumb.jpg"
            storage.save_file(out_path, video_key, "video/mp4")
            storage.save_file(thumb_path, thumb_key, "image/jpeg")
            processed.status = "ready"
            processed.output_key = video_key
            processed.thumbnail_key = thumb_key
            processed.storage_provider = storage.provider
            processed.file_size_bytes = meta["file_size_bytes"]
            processed.duration_seconds = meta["duration_seconds"]
            processed.width = meta["width"]
            processed.height = meta["height"]
            processed.video_codec = meta["video_codec"]
            processed.audio_codec = meta["audio_codec"]
            processed.video_bitrate = meta.get("video_bitrate")
            processed.audio_bitrate = meta.get("audio_bitrate")
            processed.quality_score = meta.get("quality_score")
            processed.processing_meta = {**meta, "attempt": attempt, "storage_provider": storage.provider}
            processed.finished_at = utcnow()
            processed.error_message = None
            video.video_quality_score = float(meta.get("quality_score") or 0)
            clip.status = "processed"
            video.status = "processed"
            resolve_errors(db, "processing", entity_id=processed.id)
            log_action(
                db,
                "processing",
                "video_ready",
                (
                    f"تم تجهيز فيديو «{video.surah_name}» بصوت {video.reciter_name}: "
                    f"{meta['duration_seconds']:.1f} ثانية، 1080×1920، H.264/AAC"
                ),
                entity_type="processed_video",
                entity_id=processed.id,
                details={
                    "attempt": attempt,
                    "duration_seconds": meta["duration_seconds"],
                    "width": meta["width"],
                    "height": meta["height"],
                    "video_codec": meta["video_codec"],
                    "audio_codec": meta["audio_codec"],
                    "file_size_bytes": meta["file_size_bytes"],
                    "quality_score": meta.get("quality_score"),
                    "storage_provider": storage.provider,
                },
            )
            db.commit()
            return True
        except (ProcessingError, MediaValidationError, StorageError, OSError, ValueError) as exc:
            message = str(exc)[:700] or type(exc).__name__
            processed.status = "failed"
            processed.error_message = message
            processed.finished_at = utcnow()
            log_error(
                db,
                "processing",
                "video_processing_failed",
                f"فشل تجهيز الفيديو (محاولة {attempt}/{processed.max_attempts}): {message}",
                entity_type="processed_video",
                entity_id=processed.id,
                details={"attempt": attempt, "max_attempts": processed.max_attempts, "error": message},
                commit=True,
            )
            if attempt < processed.max_attempts:
                time.sleep(min(2.0 * attempt, 5.0))
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    # Retry budget exhausted: keep the failed record and never create a scheduled post.
    processed.status = "failed"
    clip.status = "failed"
    video.status = "failed"
    video.rejection_reason = f"فشل تجهيز الفيديو بعد {processed.max_attempts} محاولات"
    db.commit()
    return False


def prepare_evaluation(
    db: Session,
    evaluation: CandidateEvaluation,
    *,
    user_id: UUID | None = None,
    now: datetime | None = None,
    trigger: str = "manual",
) -> dict[str, Any]:
    settings = get_agent_settings(db)
    video = evaluation.video
    if db.query(SelectedClip).filter(SelectedClip.discovered_video_id == video.id).first():
        raise HTTPException(status_code=409, detail="هذا المقطع سبق اختياره أوتجهيزه")
    clip = create_selected_clip(db, evaluation, user_id)
    processed = ProcessedVideo(
        selected_clip_id=clip.id,
        status="processing",
        max_attempts=settings.processing_max_attempts,
        processing_meta={},
    )
    video.status = "processing"
    db.add(processed)
    db.commit()
    db.refresh(processed)
    log_action(
        db,
        "processing",
        "processing_started",
        f"بدء تجهيز «{video.surah_name}» بصوت {video.reciter_name} (نتيجة التقييم {evaluation.final_score:.1f})",
        entity_type="processed_video",
        entity_id=processed.id,
        details={"candidate_id": str(video.id), "score": evaluation.final_score, "trigger": trigger},
        commit=True,
    )

    ok = _process_attempts(db, clip, video, processed, settings)
    if not ok:
        return {
            "status": "failed",
            "stage": "processing",
            "message": "فشل تجهيز الفيديو. حُفظ الخطأ ولم تتم جدولة أي منشور.",
            "processed_video_id": str(processed.id),
            "attempts": processed.attempt_count,
        }

    caption, caption_method = AIAgent().suggest_description(video)
    slot_now = ensure_utc(now or utcnow())
    scheduled_for = next_available_slot(
        slot_now,
        settings.publish_time,
        settings.daily_count,
        _existing_counts(db),
        settings.timezone,
    )
    post = ScheduledPost(
        processed_video_id=processed.id,
        scheduled_for=scheduled_for,
        timezone=settings.timezone,
        status="awaiting_approval",
        caption=caption,
        privacy_level=settings.tiktok_privacy_level,
        approval_required=True,
        idempotency_key=f"post-{processed.id}-{uuid.uuid4().hex[:8]}",
    )
    db.add(post)
    log_action(
        db,
        "scheduling",
        "post_scheduled",
        (
            f"أضيف منشور «{video.surah_name}» بصوت {video.reciter_name} إلى قائمة النشر المجدولة، "
            "بانتظار الموافقة الصريحة قبل الإرسال."
        ),
        entity_type="scheduled_post",
        entity_id=post.id,
        details={
            "scheduled_for": scheduled_for.isoformat(),
            "scheduled_for_local": to_riyadh(scheduled_for).strftime("%Y-%m-%dT%H:%M"),
            "caption_method": caption_method,
            "trigger": trigger,
            "rights_status": video.rights_status,
            "is_demo": video.is_demo,
        },
        commit=True,
    )
    db.refresh(post)
    return {
        "status": "scheduled",
        "processed_video_id": str(processed.id),
        "scheduled_post_id": str(post.id),
        "scheduled_for": post.scheduled_for.isoformat(),
        "scheduled_for_local": to_riyadh(post.scheduled_for).strftime("%Y-%m-%dT%H:%M"),
        "awaiting_approval": True,
        "video_url": f"/api/v1/media/{processed.output_key}",
        "thumbnail_url": f"/api/v1/media/{processed.thumbnail_key}",
        "caption": caption,
        "caption_method": caption_method,
        "attempts": processed.attempt_count,
    }


def prepare_next_candidate(
    db: Session,
    *,
    trigger: str = "worker",
    now: datetime | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    settings = get_agent_settings(db)
    decision: SelectionDecision = select_next_candidate(db, settings)
    if not decision.selected:
        reason = "لا يوجد مقطع مستوفٍ للحقوق والشروط؛ تم تخطي الدورة دون نشر."
        log_action(
            db,
            "selection",
            "no_eligible_clip",
            reason,
            level="warning",
            details={"excluded": decision.excluded[:25], "trigger": trigger},
            commit=True,
        )
        return {"status": "skipped", "reason": reason, "excluded_count": len(decision.excluded)}
    video = decision.selected.video
    log_action(
        db,
        "selection",
        "clip_selected",
        f"اختير مقطع «{video.surah_name}» بصوت {video.reciter_name} بمدة {video.duration_seconds:.1f} ثانية",
        entity_type="discovered_video",
        entity_id=video.id,
        details={
            "score": decision.selected.final_score,
            "summary": decision.selected.summary,
            "ayah_from": video.ayah_from,
            "ayah_to": video.ayah_to,
            "trigger": trigger,
        },
        commit=True,
    )
    return prepare_evaluation(db, decision.selected, user_id=user_id, now=now, trigger=trigger)


def prepare_specific_candidate(
    db: Session,
    candidate_id: UUID,
    *,
    user_id: UUID | None = None,
    now: datetime | None = None,
    trigger: str = "manual_candidate",
) -> dict[str, Any]:
    settings = get_agent_settings(db)
    video = db.get(DiscoveredVideo, candidate_id)
    if not video:
        raise HTTPException(status_code=404, detail="المقطع غير موجود")
    reasons = candidate_exclusion_reasons(db, video, settings)
    if reasons:
        raise HTTPException(status_code=409, detail="لا يمكن تجهيز هذا المقطع: " + "؛ ".join(reasons))
    evaluations = AIAgent().evaluate_candidates(db, [video], settings)
    evaluation = evaluations[0]
    if evaluation.issues:
        db.commit()
        raise HTTPException(status_code=409, detail="بيانات المقطع غير صالحة: " + "؛ ".join(evaluation.issues))
    return prepare_evaluation(db, evaluation, user_id=user_id, now=now, trigger=trigger)
