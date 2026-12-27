"""Official TikTok Login Kit + Content Posting API integration.

No password login, no browser automation, no unofficial endpoints.
Direct publishing is enabled only when:
  TIKTOK_ENABLED=true, TIKTOK_AUDIT_APPROVED=true, a connected OAuth account exists,
  publishing mode is direct, and each post has explicit approval.

Documented endpoints:
  https://www.tiktok.com/v2/auth/authorize/
  https://open.tiktokapis.com/v2/oauth/token/
  https://open.tiktokapis.com/v2/post/publish/creator_info/query/
  https://open.tiktokapis.com/v2/post/publish/video/init/
  https://open.tiktokapis.com/v2/post/publish/status/fetch/
"""

from __future__ import annotations

import math
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from sqlalchemy.orm import Session

from ..config import get_config
from ..models import (
    DiscoveredVideo,
    ProcessedVideo,
    PublishedPost,
    ScheduledPost,
    SelectedClip,
    TikTokConnection,
    User,
    utcnow,
)
from ..time_utils import ensure_utc
from .app_settings import get_agent_settings
from .logs import log_action, log_error, resolve_errors
from .rights import rights_is_documented
from .storage import StorageError, get_storage
from .video_engine import MediaValidationError, validate_video_file

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
CREATOR_INFO_URL = "https://open.tiktokapis.com/v2/post/publish/creator_info/query/"
VIDEO_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/video/init/"
STATUS_URL = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"
MIN_CHUNK = 5_000_000
MAX_CHUNK = 64_000_000
DEFAULT_CHUNK = 10_000_000
TERMINAL_INIT_FAILURES = {"auth_removed", "spam_risk", "spam_risk_text"}


class TikTokError(RuntimeError):
    def __init__(self, message: str, code: str = "tiktok_error", temporary: bool = False):
        super().__init__(message)
        self.code = code
        self.temporary = temporary


def http_client() -> httpx.Client:
    return httpx.Client(timeout=90, follow_redirects=False)


def _error_from_response(data: dict[str, Any], fallback: str) -> TikTokError:
    err = data.get("error")
    if isinstance(err, dict):
        code = str(err.get("code") or "unknown")
        message = str(err.get("message") or fallback)
    elif isinstance(err, str) and err:
        code = err
        message = str(data.get("error_description") or fallback)
    else:
        code = "unknown"
        message = fallback
    temporary = code in {"rate_limit_exceeded", "internal_error", "access_token_expired"}
    return TikTokError(f"{fallback}: {code} - {message}", code=code, temporary=temporary)


def build_authorization_url(state: str) -> str:
    cfg = get_config()
    params = {
        "client_key": cfg.tiktok_client_key,
        "scope": cfg.tiktok_scopes,
        "redirect_uri": cfg.tiktok_redirect_uri,
        "state": state,
        "response_type": "code",
        "disable_auto_auth": "1",
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def exchange_code_for_tokens(code: str) -> dict[str, Any]:
    cfg = get_config()
    if not cfg.tiktok_client_key or not cfg.tiktok_client_secret:
        raise TikTokError("إعدادات TikTok Client Key وClient Secret غير مكتملة", code="config_missing")
    form = {
        "client_key": cfg.tiktok_client_key,
        "client_secret": cfg.tiktok_client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": cfg.tiktok_redirect_uri,
    }
    try:
        with http_client() as client:
            response = client.post(TOKEN_URL, data=form, headers={"Content-Type": "application/x-www-form-urlencoded"})
    except httpx.HTTPError as exc:
        raise TikTokError("تعذر الاتصال بخدمة TikTok OAuth", code="network_error", temporary=True) from exc
    try:
        data = response.json()
    except ValueError as exc:
        raise TikTokError("استجابة TikTok OAuth غير صالحة", code="invalid_response") from exc
    if response.status_code != 200 or data.get("error"):
        raise _error_from_response(data, f"فشل تبادل رمز التفويض (HTTP {response.status_code})")
    for field in ("access_token", "refresh_token", "open_id"):
        if not data.get(field):
            raise TikTokError("استجابة TikTok OAuth ناقصة", code="invalid_response")
    return data


def refresh_tokens(refresh_token: str) -> dict[str, Any]:
    cfg = get_config()
    if not cfg.tiktok_client_key or not cfg.tiktok_client_secret:
        raise TikTokError("إعدادات TikTok غير مكتملة", code="config_missing")
    form = {
        "client_key": cfg.tiktok_client_key,
        "client_secret": cfg.tiktok_client_secret,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }
    try:
        with http_client() as client:
            response = client.post(TOKEN_URL, data=form, headers={"Content-Type": "application/x-www-form-urlencoded"})
    except httpx.HTTPError as exc:
        raise TikTokError("تعذر تحديث رمز TikTok", code="network_error", temporary=True) from exc
    try:
        data = response.json()
    except ValueError as exc:
        raise TikTokError("استجابة تحديث الرمز غير صالحة", code="invalid_response") from exc
    if response.status_code != 200 or data.get("error") or not data.get("access_token"):
        raise _error_from_response(data, f"فشل تحديث رمز TikTok (HTTP {response.status_code})")
    return data


def connection_is_usable(connection: TikTokConnection | None) -> bool:
    if not connection:
        return False
    return ensure_utc(connection.refresh_expires_at) > utcnow() + timedelta(minutes=1)


def direct_eligibility(db: Session) -> dict[str, Any]:
    cfg = get_config()
    reasons: list[str] = []
    if not cfg.tiktok_enabled:
        reasons.append("TIKTOK_ENABLED غير مفعّل")
    if not cfg.tiktok_audit_approved:
        reasons.append("موافقة تدقيق TikTok للتطبيق غير مؤكدة (TIKTOK_AUDIT_APPROVED)")
    if not cfg.tiktok_client_key or not cfg.tiktok_client_secret:
        reasons.append("بيانات تطبيق TikTok غير مكتملة")
    if not cfg.tiktok_redirect_uri.startswith("https://") and cfg.app_env == "production":
        reasons.append("رابط إعادة التوجيه يجب أن يكون HTTPS في الإنتاج")
    if not cfg.token_encryption_key:
        reasons.append("مفتاح تشفير الرموز TOKEN_ENCRYPTION_KEY غير مهيأ")
    connection = db.query(TikTokConnection).order_by(TikTokConnection.connected_at.desc()).first()
    if not connection:
        reasons.append("لا يوجد حساب TikTok مرتبط عبر OAuth")
    elif not connection_is_usable(connection):
        reasons.append("رمز تحديث TikTok منتهي؛ أعد ربط الحساب")
    return {
        "eligible": not reasons,
        "reasons": reasons,
        "connected": connection is not None,
        "connection": {
            "display_name": connection.display_name,
            "open_id_masked": connection.open_id[:4] + "…" + connection.open_id[-4:] if connection.open_id else "",
            "scope": connection.scope.split(",") if connection.scope else [],
            "connected_at": connection.connected_at.isoformat(),
            "access_expires_at": connection.access_expires_at.isoformat(),
        }
        if connection
        else None,
    }


def _get_connection(db: Session, user_id: uuid.UUID | None = None) -> TikTokConnection | None:
    query = db.query(TikTokConnection)
    if user_id:
        return query.filter(TikTokConnection.user_id == user_id).first()
    return query.order_by(TikTokConnection.connected_at.desc()).first()


def access_token_for(db: Session, connection: TikTokConnection) -> str:
    from ..security import decrypt_token, encrypt_token

    now = utcnow()
    access_expires = ensure_utc(connection.access_expires_at)
    refresh_expires = ensure_utc(connection.refresh_expires_at)
    if access_expires > now + timedelta(minutes=5):
        return decrypt_token(connection.access_token_encrypted)
    if refresh_expires <= now + timedelta(minutes=1):
        raise TikTokError("انتهت صلاحية ربط TikTok؛ أعد الربط من الإعدادات", code="auth_removed")
    data = refresh_tokens(decrypt_token(connection.refresh_token_encrypted))
    access_token = str(data["access_token"])
    refresh_token = str(data.get("refresh_token") or decrypt_token(connection.refresh_token_encrypted))
    connection.access_token_encrypted = encrypt_token(access_token)
    connection.refresh_token_encrypted = encrypt_token(refresh_token)
    connection.access_expires_at = now + timedelta(seconds=int(data.get("expires_in") or 7200))
    connection.refresh_expires_at = now + timedelta(
        seconds=int(data.get("refresh_expires_in") or (refresh_expires - now).total_seconds())
    )
    if data.get("scope"):
        connection.scope = str(data["scope"])
    db.commit()
    log_action(db, "tiktok", "token_refreshed", "تم تحديث رمز وصول TikTok تلقائيًا", entity_type="tiktok_connection", entity_id=connection.id, commit=True)
    return access_token


def store_connection(db: Session, user: User, token_data: dict[str, Any]) -> TikTokConnection:
    from ..security import encrypt_token

    if not get_config().token_encryption_key:
        raise TikTokError("مفتاح تشفير الرموز غير مهيأ", code="config_missing")
    now = utcnow()
    connection = db.query(TikTokConnection).filter(TikTokConnection.user_id == user.id).first()
    if not connection:
        connection = TikTokConnection(user_id=user.id, open_id=str(token_data["open_id"]))
        db.add(connection)
    connection.open_id = str(token_data["open_id"])
    connection.display_name = str(token_data.get("display_name") or "")
    connection.avatar_url = str(token_data.get("avatar_url") or "")
    connection.scope = str(token_data.get("scope") or "")
    connection.access_token_encrypted = encrypt_token(str(token_data["access_token"]))
    connection.refresh_token_encrypted = encrypt_token(str(token_data["refresh_token"]))
    connection.access_expires_at = now + timedelta(seconds=int(token_data.get("expires_in") or 7200))
    connection.refresh_expires_at = now + timedelta(seconds=int(token_data.get("refresh_expires_in") or 15552000))
    connection.connected_at = now
    db.commit()
    db.refresh(connection)
    log_action(db, "tiktok", "oauth_connected", "تم ربط حساب TikTok عبر OAuth الرسمي", entity_type="tiktok_connection", entity_id=connection.id, details={"scope": connection.scope}, commit=True)
    return connection


def query_creator_info(access_token: str) -> dict[str, Any]:
    try:
        with http_client() as client:
            response = client.post(CREATOR_INFO_URL, headers={"Authorization": f"Bearer {access_token}"})
    except httpx.HTTPError as exc:
        raise TikTokError("تعذر الاتصال بـ TikTok", code="network_error", temporary=True) from exc
    try:
        data = response.json()
    except ValueError as exc:
        raise TikTokError("استجابة TikTok غير صالحة", code="invalid_response") from exc
    if response.status_code != 200 or (data.get("error") or {}).get("code") not in (None, "ok"):
        raise _error_from_response(data, "تعذر جلب بيانات حساب TikTok")
    return data.get("data") or {}


def compute_chunks(video_size: int) -> tuple[int, int]:
    """Return (chunk_size, total_chunk_count) following TikTok's documented rules."""
    if video_size <= 0:
        raise TikTokError("حجم الفيديو غير صالح", code="invalid_video")
    if video_size < MIN_CHUNK:
        return video_size, 1
    chunk_size = DEFAULT_CHUNK
    count = math.ceil(video_size / chunk_size)
    if count > 1 and (video_size - chunk_size * (count - 1)) < MIN_CHUNK:
        count -= 1
    if count > 1 and (video_size - chunk_size * (count - 1)) > MAX_CHUNK:
        raise TikTokError("تعذر تقسيم ملف الفيديو وفق قيود TikTok", code="invalid_video")
    return chunk_size, count


def init_video_post(
    access_token: str,
    *,
    caption: str,
    privacy_level: str,
    video_size: int,
) -> dict[str, Any]:
    chunk_size, chunk_count = compute_chunks(video_size)
    payload = {
        "post_info": {
            "title": caption[:2200],
            "privacy_level": privacy_level,
            "disable_duet": False,
            "disable_stitch": False,
            "disable_comment": False,
            "video_cover_timestamp_ms": 1000,
            "brand_content_toggle": False,
            "brand_organic_toggle": False,
            "is_aigc": False,
        },
        "source_info": {
            "source": "FILE_UPLOAD",
            "video_size": video_size,
            "chunk_size": chunk_size,
            "total_chunk_count": chunk_count,
        },
    }
    try:
        with http_client() as client:
            response = client.post(
                VIDEO_INIT_URL,
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json; charset=UTF-8"},
                json=payload,
            )
    except httpx.HTTPError as exc:
        raise TikTokError("تعذر بدء النشر على TikTok", code="network_error", temporary=True) from exc
    try:
        data = response.json()
    except ValueError as exc:
        raise TikTokError("استجابة TikTok غير صالحة", code="invalid_response") from exc
    if response.status_code != 200 or (data.get("error") or {}).get("code") not in (None, "ok"):
        raise _error_from_response(data, "رفض TikTok بدء النشر")
    init = data.get("data") or {}
    if not init.get("publish_id") or not init.get("upload_url"):
        raise TikTokError("استجابة TikTok لا تحتوي على publish_id أو upload_url", code="invalid_response")
    return {
        "publish_id": str(init["publish_id"]),
        "upload_url": str(init["upload_url"]),
        "chunk_size": chunk_size,
        "chunk_count": chunk_count,
        "request": payload,
    }


def upload_video_chunks(
    upload_url: str, video_path: Path, chunk_size: int, chunk_count: int
) -> int:
    total_size = video_path.stat().st_size
    sent = 0
    with video_path.open("rb") as handle, http_client() as client:
        for index in range(chunk_count):
            start = sent
            # Bytes per init payload; only the last request may carry the folded remainder.
            length = chunk_size if index < chunk_count - 1 else total_size - start
            if length <= 0:
                raise TikTokError("تقسيم الملف إلى أجزاء غير صالح", code="invalid_video")
            data = handle.read(length)
            if len(data) != length:
                raise TikTokError("ملف الفيديو تغيّر أثناء الرفع", code="invalid_video")
            end = start + length - 1
            try:
                response = client.put(
                    upload_url,
                    content=data,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Length": str(length),
                        "Content-Range": f"bytes {start}-{end}/{total_size}",
                    },
                )
            except httpx.HTTPError as exc:
                raise TikTokError("انقطع رفع الفيديو إلى TikTok", code="network_error", temporary=True) from exc
            expected = 201 if index == chunk_count - 1 else 206
            if response.status_code != expected:
                raise TikTokError(
                    f"رفض TikTok الجزء {index + 1}/{chunk_count} (HTTP {response.status_code})",
                    code="upload_failed",
                    temporary=response.status_code >= 500,
                )
            sent = end + 1
    if sent != total_size:
        raise TikTokError("لم يُرفع كامل ملف الفيديو", code="upload_failed")
    return sent


def fetch_publish_status(access_token: str, publish_id: str) -> dict[str, Any]:
    try:
        with http_client() as client:
            response = client.post(
                STATUS_URL,
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json; charset=UTF-8"},
                json={"publish_id": publish_id},
            )
    except httpx.HTTPError as exc:
        raise TikTokError("تعذر الاستعلام عن حالة النشر", code="network_error", temporary=True) from exc
    try:
        data = response.json()
    except ValueError as exc:
        raise TikTokError("استجابة حالة النشر غير صالحة", code="invalid_response") from exc
    if response.status_code != 200 or (data.get("error") or {}).get("code") not in (None, "ok"):
        raise _error_from_response(data, "تعذر جلب حالة النشر من TikTok")
    return data.get("data") or {}


def _load_post_context(db: Session, post: ScheduledPost) -> tuple[ProcessedVideo, SelectedClip, DiscoveredVideo]:
    processed = db.get(ProcessedVideo, post.processed_video_id)
    if not processed:
        raise TikTokError("الفيديو المعالج غير موجود", code="missing_video")
    clip = db.get(SelectedClip, processed.selected_clip_id)
    if not clip:
        raise TikTokError("المقطع المختار غير موجود", code="missing_clip")
    video = db.get(DiscoveredVideo, clip.discovered_video_id)
    if not video:
        raise TikTokError("المقطع الأصلي غير موجود", code="missing_clip")
    return processed, clip, video


def publish_preflight(db: Session, post: ScheduledPost) -> list[str]:
    """All checks required before any network call to TikTok."""
    settings = get_agent_settings(db)
    reasons: list[str] = []
    if not post.approved_at or not post.approval_required:
        reasons.append("المنشور غير موافق عليه")
    if settings.publishing_mode != "direct":
        reasons.append("وضع النشر اليدوي مفعّل")
    eligibility = direct_eligibility(db)
    if not eligibility["eligible"]:
        reasons.extend(eligibility["reasons"])
    try:
        processed, clip, video = _load_post_context(db, post)
    except TikTokError as exc:
        return reasons + [str(exc)]
    if processed.status != "ready" or not processed.output_key:
        reasons.append("الفيديو غير جاهز")
    if video.is_demo:
        reasons.append("المحتوى التجريبي لا يُنشر على TikTok")
    if video.rights_status != "allowed" or not rights_is_documented(video):
        reasons.append("حقوق الاستخدام غير موثقة")
    if not post.caption.strip():
        reasons.append("وصف المنشور فارغ")
    return reasons


def _update_published_from_status(
    db: Session, post: ScheduledPost, published: PublishedPost, status_data: dict[str, Any]
) -> None:
    status = str(status_data.get("status") or "")
    published.response = {**(published.response or {}), "status": status_data}
    if status == "PUBLISH_COMPLETE":
        post_ids = status_data.get("publicaly_available_post_id") or []
        published.status = "published"
        published.external_post_id = str(post_ids[0]) if post_ids else published.external_post_id
        published.published_at = utcnow()
        post.status = "published"
        post.last_error = None
        log_action(
            db,
            "publish",
            "publish_confirmed",
            f"أكد TikTok نشر المنشور «{post.caption.splitlines()[0][:80]}» بنجاح",
            entity_type="scheduled_post",
            entity_id=post.id,
            details={"publish_id": published.external_publish_id, "post_id": published.external_post_id},
        )
    elif status == "FAILED":
        reason = str(status_data.get("fail_reason") or "unknown")
        published.status = "failed"
        post.status = "failed"
        post.last_error = f"فشل النشر في TikTok: {reason}"
        log_error(
            db,
            "publish",
            "publish_failed",
            f"فشل نشر المنشور على TikTok: {reason}",
            entity_type="scheduled_post",
            entity_id=post.id,
            details={"fail_reason": reason, "publish_id": published.external_publish_id},
        )
    else:  # PROCESSING_UPLOAD / PROCESSING_DOWNLOAD
        published.status = "processing"
        post.status = "publishing"
    db.commit()


def publish_approved_post(db: Session, post: ScheduledPost) -> dict[str, Any]:
    """Upload an approved, due post. Success is recorded only after TikTok confirms."""
    reasons = publish_preflight(db, post)
    if reasons:
        message = "؛ ".join(reasons)
        post.status = "failed"
        post.last_error = message
        log_error(db, "publish", "preflight_failed", f"لم يُرسل المنشور إلى TikTok: {message}", entity_type="scheduled_post", entity_id=post.id, commit=True)
        return {"status": "failed", "reason": message}

    cfg = get_config()
    storage = get_storage()
    processed, clip, video = _load_post_context(db, post)
    connection = _get_connection(db)
    assert connection is not None
    tempdir = Path(cfg.storage_root).resolve() / "tmp" / f"publish-{post.id}-{uuid.uuid4().hex[:8]}"
    tempdir.mkdir(parents=True, exist_ok=True)
    try:
        raw = storage.read_bytes(processed.output_key or "")
        video_path = tempdir / "video.mp4"
        video_path.write_bytes(raw)
        try:
            validate_video_file(video_path, min_duration=15.0, max_duration=30.0)
        except MediaValidationError as exc:
            raise TikTokError(f"الفيديو لم يجتز التحقق قبل النشر: {exc}", code="invalid_video") from exc

        token = access_token_for(db, connection)
        creator = query_creator_info(token)
        allowed = creator.get("privacy_level_options") or []
        if post.privacy_level not in allowed:
            raise TikTokError(
                f"مستوى الخصوصية {post.privacy_level} غير متاح لهذا الحساب؛ الخيارات المتاحة: {', '.join(allowed)}",
                code="privacy_not_allowed",
            )
        max_duration = creator.get("max_video_post_duration_sec")
        if max_duration and processed.duration_seconds and processed.duration_seconds > float(max_duration):
            raise TikTokError("مدة الفيديو تتجاوز الحد الذي يسمح به حساب TikTok", code="duration_check_failed")

        post.publish_attempts += 1
        init = init_video_post(
            token, caption=post.caption, privacy_level=post.privacy_level, video_size=video_path.stat().st_size
        )
        published = PublishedPost(
            scheduled_post_id=post.id,
            platform="tiktok",
            external_publish_id=init["publish_id"],
            status="initiated",
            response={"init": {k: v for k, v in init.items() if k not in ("upload_url",)}},
        )
        db.add(published)
        post.status = "publishing"
        db.commit()
        db.refresh(published)
        log_action(
            db,
            "publish",
            "publish_initiated",
            "بدأ رفع الفيديو إلى TikTok؛ بانتظار تأكيد المعالجة النهائية",
            entity_type="scheduled_post",
            entity_id=post.id,
            details={"publish_id": init["publish_id"], "chunks": init["chunk_count"]},
            commit=True,
        )
        upload_video_chunks(init["upload_url"], video_path, init["chunk_size"], init["chunk_count"])
        status_data = fetch_publish_status(token, init["publish_id"])
        _update_published_from_status(db, post, published, status_data)
        resolve_errors(db, "publish", entity_id=post.id)
        db.commit()
        return {"status": post.status, "publish_id": init["publish_id"], "tiktok_status": status_data.get("status")}
    except TikTokError as exc:
        post.status = "failed"
        post.last_error = str(exc)[:700]
        log_error(
            db,
            "publish",
            exc.code,
            str(exc)[:700],
            entity_type="scheduled_post",
            entity_id=post.id,
            details={"temporary": exc.temporary},
            commit=True,
        )
        return {"status": "failed", "reason": str(exc), "code": exc.code}
    except (StorageError, OSError, ValueError) as exc:
        post.status = "failed"
        post.last_error = f"تعذر تجهيز ملف النشر: {type(exc).__name__}"
        log_error(db, "publish", "publish_io_error", post.last_error, entity_type="scheduled_post", entity_id=post.id, commit=True)
        return {"status": "failed", "reason": post.last_error}
    finally:
        shutil.rmtree(tempdir, ignore_errors=True)


def poll_inflight_post(db: Session, post: ScheduledPost) -> dict[str, Any]:
    published = db.query(PublishedPost).filter(PublishedPost.scheduled_post_id == post.id).order_by(PublishedPost.created_at.desc()).first()
    if not published or not published.external_publish_id:
        return {"status": "skipped"}
    connection = _get_connection(db)
    if not connection:
        return {"status": "skipped"}
    try:
        token = access_token_for(db, connection)
        status_data = fetch_publish_status(token, published.external_publish_id)
        _update_published_from_status(db, post, published, status_data)
        return {"status": post.status, "tiktok_status": status_data.get("status")}
    except TikTokError as exc:
        # Keep polling on temporary errors; mark failed only on permanent authorization loss.
        if not exc.temporary:
            post.status = "failed"
            post.last_error = str(exc)[:700]
            log_error(db, "publish", exc.code, str(exc)[:700], entity_type="scheduled_post", entity_id=post.id, commit=True)
        return {"status": post.status, "error": str(exc)}
