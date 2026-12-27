from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse, parse_qs

from app.api import routes as routes_module
from app.models import ContentSource, ProcessedVideo, ScheduledPost, SelectedClip, TikTokConnection
from app.security import create_oauth_state

from conftest import auth_headers, make_reciter, make_user, make_video


def test_login_me_and_role_checks(client, db):
    make_user(db, email="admin@test.com", password="Password123!", role="admin")
    make_user(db, email="viewer@test.com", password="Password123!", role="viewer")
    bad = client.post("/api/v1/auth/login", json={"email": "admin@test.com", "password": "wrong-password"})
    assert bad.status_code == 401
    assert client.get("/api/v1/dashboard").status_code == 401
    assert client.get("/api/v1/dashboard", headers={"Authorization": "Bearer invalid"}).status_code == 401

    headers = auth_headers(client)
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["email"] == "admin@test.com"
    assert client.get("/api/v1/dashboard", headers=headers).status_code == 200

    viewer_headers = auth_headers(client, "viewer@test.com", "Password123!")
    forbidden = client.post("/api/v1/reciters", headers=viewer_headers, json={"name_ar": "قارئ جديد"})
    assert forbidden.status_code == 403


def test_reciter_crud_and_unsupported_source_state(client, db):
    make_user(db)
    headers = auth_headers(client)
    created = client.post(
        "/api/v1/reciters",
        headers=headers,
        json={"name_ar": "أحمد بن علي العجمي", "name_en": "Ahmed Al-Ajmi", "priority": 11, "is_active": True},
    )
    assert created.status_code == 201, created.text
    reciter = created.json()
    assert reciter["discovery_supported"] is False
    assert reciter["slug"].startswith("ahmed-al-ajmi")

    toggled = client.patch(f"/api/v1/reciters/{reciter['id']}", headers=headers, json={"is_active": False})
    assert toggled.status_code == 200 and toggled.json()["is_active"] is False

    bad_source = client.patch(f"/api/v1/reciters/{reciter['id']}", headers=headers, json={"audio_source": "everyayah"})
    assert bad_source.status_code == 422

    deleted = client.delete(f"/api/v1/reciters/{reciter['id']}", headers=headers)
    assert deleted.status_code == 200
    assert all(item["id"] != reciter["id"] for item in client.get("/api/v1/reciters", headers=headers).json()["items"])


def test_rights_endpoint_blocks_unverified_and_allows_documented(client, db):
    make_user(db)
    headers = auth_headers(client)
    video = make_video(db)
    url = f"/api/v1/library/{video.id}/rights"

    incomplete = client.patch(url, headers=headers, json={"status": "allowed", "rights_holder_name": "فلان"})
    assert incomplete.status_code == 422
    still = client.get(f"/api/v1/library/{video.id}", headers=headers).json()
    assert still["rights_status"] == "needs_permission"
    assert still["rights_documented"] is False

    mention_only = client.patch(
        url,
        headers=headers,
        json={
            "status": "allowed",
            "rights_holder_name": "فلان",
            "obtained_at": "2026-01-01",
            "license_type": "ذكر الاسم في الوصف",
            "evidence_url": "",
        },
    )
    assert mention_only.status_code == 422

    documented = client.patch(
        url,
        headers=headers,
        json={
            "status": "allowed",
            "rights_holder_name": "مالك التسجيل",
            "obtained_at": "2026-01-01",
            "license_type": "إذن كتابي مباشر",
            "evidence_url": "https://example.com/permission/123",
            "notes": "موثق عبر البريد",
        },
    )
    assert documented.status_code == 200, documented.text
    data = documented.json()
    assert data["rights_status"] == "allowed"
    assert data["rights_documented"] is True
    assert data["status"] == "eligible"
    assert data["permission"]["evidence_url"] == "https://example.com/permission/123"

    # A clip that is not documented cannot be prepared.
    other = make_video(db)
    blocked = client.post(f"/api/v1/library/{other.id}/prepare", headers=headers)
    assert blocked.status_code == 409


def test_settings_direct_mode_and_tiktok_search_are_gated(client, db, monkeypatch):
    make_user(db)
    headers = auth_headers(client)
    blocked_mode = client.patch("/api/v1/settings", headers=headers, json={"publishing_mode": "direct"})
    assert blocked_mode.status_code == 409
    assert "TikTok" in blocked_mode.json()["detail"]

    bad_settings = client.patch("/api/v1/settings", headers=headers, json={"min_duration": 25, "max_duration": 20})
    assert bad_settings.status_code == 422

    ok = client.patch("/api/v1/settings", headers=headers, json={"daily_count": 1, "publish_time": "20:00", "background_style": "midnight"})
    assert ok.status_code == 200
    assert ok.json()["values"]["background_style"] == "midnight"

    db.add(ContentSource(name="بحث TikTok العام", provider="tiktok_public_search", base_url="https://developers.tiktok.com", is_enabled=False))
    db.commit()
    source = client.get("/api/v1/sources", headers=headers).json()
    assert any(s["provider"] == "tiktok_public_search" and s["is_enabled"] is False for s in source["items"])
    enable = client.patch("/api/v1/sources/tiktok_public_search", headers=headers, json={"is_enabled": True})
    assert enable.status_code == 409


def _make_post(db, user):
    reciter = make_reciter(db)
    video = make_video(db, reciter, allowed=True)
    clip = SelectedClip(discovered_video_id=video.id, status="processed", ayah_from=1, ayah_to=2, duration_seconds=20, score=88, rationale="test")
    db.add(clip)
    db.flush()
    processed = ProcessedVideo(selected_clip_id=clip.id, status="ready", output_key="processed/x/video.mp4", duration_seconds=20)
    db.add(processed)
    db.flush()
    post = ScheduledPost(
        processed_video_id=processed.id,
        scheduled_for=datetime.now(timezone.utc) + timedelta(hours=20),
        status="awaiting_approval",
        caption="تلاوة خاشعة\n\n#القرآن_الكريم #تلاوة_خاشعة #قرآن #تدبر",
        approval_required=True,
        idempotency_key=f"key-{video.id}",
    )
    db.add(post)
    db.commit()
    db.refresh(post)
    db.refresh(video)
    return post, video


def test_approval_requires_confirmation_and_manual_mode_does_not_publish(client, db):
    make_user(db)
    headers = auth_headers(client)
    post, _ = _make_post(db, None)
    no_confirm = client.post(f"/api/v1/schedule/{post.id}/approve", headers=headers, json={"confirmed": False})
    assert no_confirm.status_code == 422
    assert "الموافقة" in no_confirm.json()["detail"]

    past = client.patch(f"/api/v1/schedule/{post.id}", headers=headers, json={"scheduled_for_local": "2020-01-01T20:00"})
    assert past.status_code == 422

    approved = client.post(f"/api/v1/schedule/{post.id}/approve", headers=headers, json={"confirmed": True})
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "approved"
    assert body["approved_at"] is not None
    assert body["published"] is None  # manual mode: approval never claims publishing

    # Carry the post into the future and save a new time as Riyadh local time.
    new_time = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%dT20:00")
    rescheduled = client.patch(f"/api/v1/schedule/{post.id}", headers=headers, json={"scheduled_for_local": new_time})
    assert rescheduled.status_code == 200
    assert rescheduled.json()["local"] == new_time


def test_library_schedule_and_export_serialize_processed_post(client, db, monkeypatch):
    make_user(db)
    headers = auth_headers(client)
    post, video = _make_post(db, None)

    class _FakeStorage:
        def read_bytes(self, key):
            assert key == "processed/x/video.mp4"
            return b"fake-mp4-bytes"

    monkeypatch.setattr(routes_module, "get_storage", lambda: _FakeStorage())

    # The library must serialize a processed video and its scheduled post without errors.
    library = client.get("/api/v1/library", headers=headers)
    assert library.status_code == 200, library.text
    item = next(row for row in library.json()["items"] if row["id"] == str(video.id))
    assert item["processed"]["id"] is not None
    assert item["scheduled_post"]["id"] == str(post.id)
    local = item["scheduled_post"]["scheduled_for_local"]
    assert "T" in local

    schedule = client.get("/api/v1/schedule", headers=headers)
    assert schedule.status_code == 200, schedule.text
    row = next(row for row in schedule.json()["items"] if row["id"] == str(post.id))
    assert row["scheduled_for_local"] == row["local"] == local

    dashboard = client.get("/api/v1/dashboard", headers=headers)
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["next_publish"]["scheduled_for_local"] == local

    # Explicit approval + manual export remain independent from TikTok direct publishing.
    approved = client.post(f"/api/v1/schedule/{post.id}/approve", headers=headers, json={"confirmed": True})
    assert approved.status_code == 200
    exported = client.get(f"/api/v1/schedule/{post.id}/export", headers=headers)
    assert exported.status_code == 200
    assert exported.headers["content-type"] == "application/zip"
    assert exported.content[:2] == b"PK"


def test_oauth_callback_rejects_bad_state_and_handles_success(client, db, monkeypatch):
    user = make_user(db)
    make_user(db, email="viewer@test.com", password="Password123!", role="viewer")

    bad = client.get("/api/v1/tiktok/oauth/callback?code=abc&state=bad-state", follow_redirects=False)
    assert bad.status_code == 302
    assert "tiktok=error" in bad.headers["location"]
    assert db.query(TikTokConnection).count() == 0

    stored = []
    monkeypatch.setattr(routes_module, "exchange_code_for_tokens", lambda code: {"access_token": "a", "refresh_token": "r", "open_id": "o", "expires_in": 7200})
    monkeypatch.setattr(routes_module, "store_connection", lambda db_, user_, data_: stored.append((user_.id, data_)))
    state = create_oauth_state(str(user.id))
    good = client.get(f"/api/v1/tiktok/oauth/callback?code=abc&state={state}", follow_redirects=False)
    assert good.status_code == 302
    assert good.headers["location"].endswith("/settings?tiktok=connected")
    assert stored and stored[0][0] == user.id

    # OAuth start requires configuration and a logged-in admin.
    headers = auth_headers(client)
    no_config = client.get("/api/v1/tiktok/connect-url", headers=headers)
    assert no_config.status_code == 409
    assert "TIKTOK_CLIENT_KEY" in no_config.json()["detail"]
