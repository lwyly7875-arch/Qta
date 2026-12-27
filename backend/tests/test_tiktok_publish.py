from datetime import datetime, timezone

import pytest

from app.config import get_config
from app.models import (
    ProcessedVideo,
    PublishedPost,
    ScheduledPost,
    SelectedClip,
)
from app.schemas import SettingsPatch
from app.services import tiktok as tiktok_module
from app.services.app_settings import save_agent_settings
from app.services.tiktok import (
    TikTokError,
    poll_inflight_post,
    publish_approved_post,
    publish_preflight,
    store_connection,
)

from conftest import make_reciter, make_user, make_video


def _scenario(db, monkeypatch, *, approved=True, is_demo=False, privacy="SELF_ONLY"):
    cfg = get_config()
    monkeypatch.setattr(cfg, "tiktok_enabled", True)
    monkeypatch.setattr(cfg, "tiktok_audit_approved", True)
    monkeypatch.setattr(cfg, "tiktok_client_key", "ck-test")
    monkeypatch.setattr(cfg, "tiktok_client_secret", "cs-test")
    monkeypatch.setattr(cfg, "tiktok_redirect_uri", "http://localhost:8000/api/v1/tiktok/oauth/callback")
    user = make_user(db)
    store_connection(
        db,
        user,
        {
            "open_id": "open-abcdef123456",
            "access_token": "act-token",
            "refresh_token": "rft-token",
            "expires_in": 7200,
            "refresh_expires_in": 15552000,
            "scope": "user.info.basic,video.publish",
            "display_name": "Quran Channel",
        },
    )
    save_agent_settings(db, SettingsPatch(publishing_mode="direct"))
    reciter = make_reciter(db)
    video = make_video(db, reciter, allowed=True, surah_number=49, surah_name="الحجرات", ayah_from=1, ayah_to=4, duration=20, is_demo=is_demo)
    clip = SelectedClip(
        discovered_video_id=video.id,
        status="processed",
        ayah_from=1,
        ayah_to=4,
        duration_seconds=20,
        score=90,
        rationale="test",
    )
    db.add(clip)
    db.flush()
    processed = ProcessedVideo(
        selected_clip_id=clip.id,
        status="ready",
        attempt_count=1,
        max_attempts=2,
        output_key="processed/test/video.mp4",
        thumbnail_key="processed/test/thumb.jpg",
        storage_provider="local",
        file_size_bytes=7_000_000,
        duration_seconds=20.0,
        width=1080,
        height=1920,
        video_codec="h264",
        audio_codec="aac",
        quality_score=100,
    )
    db.add(processed)
    db.flush()
    video.status = "processed"
    post = ScheduledPost(
        processed_video_id=processed.id,
        scheduled_for=datetime(2026, 12, 27, 17, 0, tzinfo=timezone.utc),
        timezone="Asia/Riyadh",
        status="approved" if approved else "awaiting_approval",
        caption="تلاوة خاشعة من سورة الحجرات بصوت القارئ مشاري العفاسي.\n\n#القرآن_الكريم #تلاوة_خاشعة #قرآن #تدبر",
        privacy_level=privacy,
        approval_required=True,
        approved_at=datetime.now(timezone.utc) if approved else None,
        approved_by=user.id if approved else None,
        idempotency_key=f"test-{video.id}",
    )
    db.add(post)
    db.commit()
    db.refresh(post)
    return post, video, processed, user


class _FakeStorage:
    def read_bytes(self, key):
        return b"x" * 7_000_000


def _mock_publish_io(db, monkeypatch, status_result):
    calls = {"init": [], "upload": [], "status": []}
    monkeypatch.setattr(tiktok_module, "get_storage", lambda: _FakeStorage())
    monkeypatch.setattr(tiktok_module, "validate_video_file", lambda *a, **k: {"quality_score": 100})
    monkeypatch.setattr(tiktok_module, "access_token_for", lambda db_, conn: "act-token")
    monkeypatch.setattr(
        tiktok_module,
        "query_creator_info",
        lambda token: {
            "creator_username": "quran_channel",
            "privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY", "FOLLOWER_OF_CREATOR"],
            "max_video_post_duration_sec": 300,
        },
    )

    def fake_init(token, *, caption, privacy_level, video_size):
        calls["init"].append({"token": token, "caption": caption, "privacy_level": privacy_level, "video_size": video_size})
        return {"publish_id": "v_pub_test_1", "upload_url": "https://open-upload.tiktokapis.com/video/?x=1", "chunk_size": 7_000_000, "chunk_count": 1}

    def fake_upload(url, path, chunk_size, chunk_count):
        calls["upload"].append({"url": url, "chunk_size": chunk_size, "chunk_count": chunk_count})
        return 7_000_000

    def fake_status(token, publish_id):
        calls["status"].append(publish_id)
        return status_result[0] if isinstance(status_result, list) and len(status_result) == 1 else status_result

    monkeypatch.setattr(tiktok_module, "init_video_post", fake_init)
    monkeypatch.setattr(tiktok_module, "upload_video_chunks", fake_upload)
    monkeypatch.setattr(tiktok_module, "fetch_publish_status", fake_status)
    return calls


def test_publish_is_not_marked_success_until_tiktok_confirms_complete(db, monkeypatch):
    post, video, processed, user = _scenario(db, monkeypatch)
    calls = _mock_publish_io(db, monkeypatch, {"status": "PROCESSING_UPLOAD", "uploaded_bytes": 7_000_000})

    first = publish_approved_post(db, post)
    db.refresh(post)
    assert first["status"] == "publishing"
    assert post.status == "publishing"
    published = db.query(PublishedPost).one()
    assert published.status == "processing"
    assert published.published_at is None
    assert published.external_publish_id == "v_pub_test_1"
    assert len(calls["init"]) == 1
    assert len(calls["upload"]) == 1
    assert calls["init"][0]["privacy_level"] == "SELF_ONLY"
    assert calls["init"][0]["video_size"] == 7_000_000
    assert calls["upload"][0]["chunk_count"] == 1
    assert published.response["init"]["publish_id"] == "v_pub_test_1"

    monkeypatch.setattr(
        tiktok_module,
        "fetch_publish_status",
        lambda token, pid: {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [9876543210]},
    )
    second = poll_inflight_post(db, post)
    db.refresh(post)
    db.refresh(published)
    assert second["status"] == "published"
    assert post.status == "published"
    assert published.status == "published"
    assert published.external_post_id == "9876543210"
    assert published.published_at is not None
    # Polling must not upload or initialize the video a second time.
    assert len(calls["init"]) == 1 and len(calls["upload"]) == 1


def test_tiktok_failed_status_never_marks_post_published(db, monkeypatch):
    post, _, _, _ = _scenario(db, monkeypatch)
    _mock_publish_io(db, monkeypatch, {"status": "FAILED", "fail_reason": "spam_risk"})
    result = publish_approved_post(db, post)
    db.refresh(post)
    published = db.query(PublishedPost).one()
    assert result["status"] == "failed"
    assert post.status == "failed"
    assert "spam_risk" in (post.last_error or "")
    assert published.status == "failed"
    assert published.published_at is None


def test_publish_requires_explicit_approval(db, monkeypatch):
    post, _, _, _ = _scenario(db, monkeypatch, approved=False)
    calls = _mock_publish_io(db, monkeypatch, {"status": "PUBLISH_COMPLETE"})
    reasons = publish_preflight(db, post)
    assert any("غير موافق" in r for r in reasons)
    result = publish_approved_post(db, post)
    db.refresh(post)
    assert result["status"] == "failed"
    assert post.status == "failed"
    assert calls["init"] == [] and calls["upload"] == []


def test_demo_content_is_blocked_from_direct_publish(db, monkeypatch):
    post, video, _, _ = _scenario(db, monkeypatch, is_demo=True)
    calls = _mock_publish_io(db, monkeypatch, {"status": "PUBLISH_COMPLETE"})
    reasons = publish_preflight(db, post)
    assert any("تجريبي" in r for r in reasons)
    result = publish_approved_post(db, post)
    assert result["status"] == "failed"
    assert calls["init"] == [] and calls["upload"] == []


def test_privacy_level_must_be_allowed_by_creator_info(db, monkeypatch):
    post, _, _, _ = _scenario(db, monkeypatch, privacy="PUBLIC_TO_EVERYONE")
    calls = _mock_publish_io(db, monkeypatch, {"status": "PUBLISH_COMPLETE"})
    monkeypatch.setattr(tiktok_module, "query_creator_info", lambda token: {"privacy_level_options": ["SELF_ONLY"], "max_video_post_duration_sec": 300})
    result = publish_approved_post(db, post)
    db.refresh(post)
    assert result["status"] == "failed"
    assert "privacy_not_allowed" == result["code"]
    assert calls["init"] == []
    assert db.query(PublishedPost).count() == 0


def test_upload_checks_content_range_and_status_codes(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    content = b"a" * 12_000_000
    video.write_bytes(content)
    responses = [_FakeResp(206), _FakeResp(201)]
    seen = []
    fake = _UploadClient(responses, seen)
    monkeypatch.setattr(tiktok_module, "http_client", lambda: fake)
    sent = tiktok_module.upload_video_chunks("https://upload.example/x", video, 10_000_000, 2)
    assert sent == 12_000_000
    assert seen[0]["headers"]["Content-Range"] == "bytes 0-9999999/12000000"
    assert seen[1]["headers"]["Content-Range"] == "bytes 10000000-11999999/12000000"
    assert len(seen[1]["content"]) == 2_000_000

    bad_fake = _UploadClient([_FakeResp(206), _FakeResp(206)], [])
    monkeypatch.setattr(tiktok_module, "http_client", lambda: bad_fake)
    with pytest.raises(TikTokError):
        tiktok_module.upload_video_chunks("https://upload.example/x", video, 10_000_000, 2)


class _FakeResp:
    def __init__(self, status_code):
        self.status_code = status_code


class _UploadClient:
    def __init__(self, responses, seen):
        self.responses = list(responses)
        self.seen = seen

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def put(self, url, content=None, headers=None):
        self.seen.append({"url": url, "content": content, "headers": headers or {}})
        return self.responses.pop(0)


def test_status_fetch_requires_ok_error_code(monkeypatch):
    fake = _UploadClient([], [])
    fake.post = lambda url, headers=None, json=None: _JsonResp(200, {"error": {"code": "access_token_invalid", "message": "bad"}, "data": {}})
    monkeypatch.setattr(tiktok_module, "http_client", lambda: fake)
    with pytest.raises(TikTokError) as exc:
        tiktok_module.fetch_publish_status("bad-token", "v_pub_1")
    assert exc.value.code == "access_token_invalid"


class _JsonResp:
    def __init__(self, status_code, data):
        self.status_code = status_code
        self.data = data

    def json(self):
        return self.data
