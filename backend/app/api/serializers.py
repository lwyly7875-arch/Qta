from __future__ import annotations

from datetime import datetime
from typing import Any

from ..models import (
    AgentLog,
    ContentSource,
    DiscoveredVideo,
    ErrorLog,
    ProcessedVideo,
    PublishedPost,
    Reciter,
    ScheduledPost,
    TikTokConnection,
    UsagePermission,
)
from ..services.rights import rights_is_documented
from ..time_utils import ensure_utc, to_riyadh


def iso(value: datetime | None) -> str | None:
    return ensure_utc(value).isoformat() if value else None


def local_parts(value: datetime) -> dict[str, str]:
    local = to_riyadh(value)
    return {
        "local": local.strftime("%Y-%m-%dT%H:%M"),
        "date": local.strftime("%Y-%m-%d"),
        "time": local.strftime("%H:%M"),
        "display": local.strftime("%Y/%m/%d %H:%M"),
    }


def serialize_user(user) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
    }


def serialize_reciter(reciter: Reciter) -> dict[str, Any]:
    supported = bool(reciter.audio_source and reciter.source_edition)
    return {
        "id": str(reciter.id),
        "name_ar": reciter.name_ar,
        "name_en": reciter.name_en,
        "slug": reciter.slug,
        "audio_source": reciter.audio_source,
        "source_edition": reciter.source_edition,
        "priority": reciter.priority,
        "is_active": reciter.is_active,
        "discovery_supported": supported,
        "source_label": (
            f"AlQuran Cloud · {reciter.source_edition}"
            if reciter.audio_source == "alquran_cloud"
            else f"EveryAyah · {reciter.source_edition}"
            if reciter.audio_source == "everyayah"
            else "غير متاح — لا يوجد مصدر رسمي مرتبط"
        ),
        "created_at": iso(reciter.created_at),
        "updated_at": iso(reciter.updated_at),
    }


def serialize_source(source: ContentSource) -> dict[str, Any]:
    return {
        "id": str(source.id),
        "name": source.name,
        "provider": source.provider,
        "base_url": source.base_url,
        "is_enabled": source.is_enabled,
        "description": source.description,
        "details": source.details,
        "last_checked_at": iso(source.last_checked_at),
    }


def serialize_permission(permission: UsagePermission | None) -> dict[str, Any] | None:
    if not permission:
        return None
    return {
        "id": str(permission.id),
        "status": permission.status,
        "rights_holder_name": permission.rights_holder_name,
        "obtained_at": permission.obtained_at.isoformat() if permission.obtained_at else None,
        "license_type": permission.license_type,
        "evidence_url": permission.evidence_url,
        "notes": permission.notes,
        "verified_by": str(permission.verified_by) if permission.verified_by else None,
        "updated_at": iso(permission.updated_at),
    }


def serialize_processed(processed: ProcessedVideo | None) -> dict[str, Any] | None:
    if not processed:
        return None
    return {
        "id": str(processed.id),
        "status": processed.status,
        "attempt_count": processed.attempt_count,
        "max_attempts": processed.max_attempts,
        "output_key": processed.output_key,
        "thumbnail_key": processed.thumbnail_key,
        "video_url": f"/api/v1/media/{processed.output_key}" if processed.output_key else None,
        "thumbnail_url": f"/api/v1/media/{processed.thumbnail_key}" if processed.thumbnail_key else None,
        "storage_provider": processed.storage_provider,
        "file_size_bytes": processed.file_size_bytes,
        "duration_seconds": processed.duration_seconds,
        "width": processed.width,
        "height": processed.height,
        "video_codec": processed.video_codec,
        "audio_codec": processed.audio_codec,
        "video_bitrate": processed.video_bitrate,
        "audio_bitrate": processed.audio_bitrate,
        "quality_score": processed.quality_score,
        "error_message": processed.error_message,
        "finished_at": iso(processed.finished_at),
    }


def _first(value):
    """Normalize a scalar-or-list relationship value to a single object."""
    if isinstance(value, list):
        return value[0] if value else None
    return value


def serialize_video(video: DiscoveredVideo, *, detailed: bool = False) -> dict[str, Any]:
    clip = _first(video.selected_clip)
    processed = _first(clip.processed_video) if clip else None
    post = _first(processed.scheduled_post) if processed else None
    data: dict[str, Any] = {
        "id": str(video.id),
        "reciter_id": str(video.reciter_id) if video.reciter_id else None,
        "reciter_name": video.reciter_name,
        "provider": video.provider,
        "source_url": video.source_url,
        "source_api_url": video.source_api_url,
        "source_account_name": video.source_account_name,
        "source_account_handle": video.source_account_handle,
        "source_account_verified": video.source_account_verified,
        "surah_number": video.surah_number,
        "surah_name": video.surah_name,
        "ayah_from": video.ayah_from,
        "ayah_to": video.ayah_to,
        "ayah_label": f"{video.ayah_from}–{video.ayah_to}" if video.ayah_from != video.ayah_to else str(video.ayah_from),
        "ayah_text": video.ayah_text,
        "text_edition": video.text_edition,
        "duration_seconds": video.duration_seconds,
        "audio_quality_score": video.audio_quality_score,
        "video_quality_score": video.video_quality_score,
        "source_quality_note": video.source_quality_note,
        "source_status": video.source_status,
        "rights_status": video.rights_status,
        "rights_documented": rights_is_documented(video),
        "status": video.status,
        "rejection_reason": video.rejection_reason,
        "is_demo": video.is_demo,
        "ai_score": video.ai_score,
        "ai_summary": video.ai_summary,
        "fingerprint": video.fingerprint,
        "permission": serialize_permission(video.permission),
        "processed": serialize_processed(processed),
        "discovered_at": iso(video.discovered_at),
        "created_at": iso(video.created_at),
    }
    if post:
        parts = local_parts(post.scheduled_for)
        data["scheduled_post"] = {
            "id": str(post.id),
            "status": post.status,
            "scheduled_for": iso(post.scheduled_for),
            "scheduled_for_local": parts["local"],
            **parts,
        }
    else:
        data["scheduled_post"] = None
    if detailed:
        data["audio_urls"] = video.audio_urls
        data["ayah_durations"] = video.ayah_durations
        data["ai_metadata"] = video.ai_metadata
        data["ai_review"] = clip.ai_review if clip else None
        data["selection_rationale"] = clip.rationale if clip else None
    return data


def serialize_published(published: PublishedPost | None) -> dict[str, Any] | None:
    if not published:
        return None
    return {
        "id": str(published.id),
        "platform": published.platform,
        "status": published.status,
        "external_publish_id": published.external_publish_id,
        "external_post_id": published.external_post_id,
        "permalink": published.permalink,
        "published_at": iso(published.published_at),
        "fail_reason": (published.response or {}).get("status", {}).get("fail_reason")
        if isinstance(published.response, dict)
        else None,
    }


def serialize_post(post: ScheduledPost) -> dict[str, Any]:
    processed = post.processed_video
    clip = processed.selected_clip if processed else None
    video = clip.discovered_video if clip else None
    published = post.published_post
    parts = local_parts(post.scheduled_for)
    return {
        "id": str(post.id),
        "status": post.status,
        "scheduled_for": iso(post.scheduled_for),
        "scheduled_for_local": parts["local"],
        **parts,
        "timezone": post.timezone,
        "caption": post.caption,
        "privacy_level": post.privacy_level,
        "approval_required": post.approval_required,
        "approved_at": iso(post.approved_at),
        "publish_attempts": post.publish_attempts,
        "last_error": post.last_error,
        "processed_video_id": str(processed.id) if processed else None,
        "video_url": f"/api/v1/media/{processed.output_key}" if processed and processed.output_key else None,
        "thumbnail_url": f"/api/v1/media/{processed.thumbnail_key}" if processed and processed.thumbnail_key else None,
        "export_url": f"/api/v1/schedule/{post.id}/export",
        "duration_seconds": processed.duration_seconds if processed else None,
        "quality_score": processed.quality_score if processed else None,
        "candidate_id": str(video.id) if video else None,
        "reciter_name": video.reciter_name if video else None,
        "surah_number": video.surah_number if video else None,
        "surah_name": video.surah_name if video else None,
        "ayah_label": (
            f"{video.ayah_from}–{video.ayah_to}" if video and video.ayah_from != video.ayah_to else str(video.ayah_from)
        )
        if video
        else None,
        "ayah_text": video.ayah_text if video else None,
        "rights_status": video.rights_status if video else None,
        "rights_documented": rights_is_documented(video) if video else False,
        "is_demo": bool(video.is_demo) if video else False,
        "source_url": video.source_url if video else None,
        "published": serialize_published(published),
        "created_at": iso(post.created_at),
    }


def serialize_log(entry: AgentLog) -> dict[str, Any]:
    return {
        "id": str(entry.id),
        "level": entry.level,
        "category": entry.category,
        "action": entry.action,
        "message": entry.message,
        "entity_type": entry.entity_type,
        "entity_id": str(entry.entity_id) if entry.entity_id else None,
        "details": entry.details or {},
        "created_at": iso(entry.created_at),
    }


def serialize_error(entry: ErrorLog) -> dict[str, Any]:
    return {
        "id": str(entry.id),
        "stage": entry.stage,
        "code": entry.code,
        "message": entry.message,
        "entity_type": entry.entity_type,
        "entity_id": str(entry.entity_id) if entry.entity_id else None,
        "details": entry.details or {},
        "resolved_at": iso(entry.resolved_at),
        "created_at": iso(entry.created_at),
    }
