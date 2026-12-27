from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urlparse

import jwt
import pytest

from app.models import ScheduledPost, Setting
from app.schemas import AgentSettings, SettingsPatch
from app.security import (
    create_oauth_state,
    decode_oauth_state,
    decrypt_token,
    encrypt_token,
    hash_password,
)
from app.services import scheduler as scheduler_module
from app.services import tiktok as tiktok_module
from app.services.app_settings import save_agent_settings
from app.services.scheduler import ensure_daily_preparation, run_publish_due
from app.services.tiktok import (
    build_authorization_url,
    compute_chunks,
    direct_eligibility,
    exchange_code_for_tokens,
    store_connection,
)
from app.time_utils import next_available_slot, parse_riyadh_local
from app.config import get_config

from conftest import make_user


def test_next_available_slot_respects_riyadh_time_and_daily_capacity():
    # 19:00 in Riyadh (16:00 UTC): today's 20:00 slot is still ahead.
    now = datetime(2026, 12, 26, 16, 0, tzinfo=timezone.utc)
    slot = next_available_slot(now, "20:00", 1, {})
    assert slot == datetime(2026, 12, 26, 17, 0, tzinfo=timezone.utc)

    # 21:00 in Riyadh: today's slot passed -> tomorrow 20:00 Riyadh.
    late = datetime(2026, 12, 26, 18, 0, tzinfo=timezone.utc)
    assert next_available_slot(late, "20:00", 1, {}) == datetime(2026, 12, 27, 17, 0, tzinfo=timezone.utc)

    # Day already has one post; single daily quota -> next day.
    assert next_available_slot(now, "20:00", 1, {date(2026, 12, 26): 1}) == datetime(2026, 12, 27, 17, 0, tzinfo=timezone.utc)
    # Daily quota of two with one existing -> still today.
    assert next_available_slot(now, "20:00", 2, {date(2026, 12, 26): 1}) == datetime(2026, 12, 26, 17, 0, tzinfo=timezone.utc)
    # Less than 5 minutes before publish time -> does not schedule in the past/too close.
    almost = datetime(2026, 12, 26, 16, 57, tzinfo=timezone.utc)
    assert next_available_slot(almost, "20:00", 1, {}) == datetime(2026, 12, 27, 17, 0, tzinfo=timezone.utc)


def test_parse_riyadh_local_converts_to_utc():
    assert parse_riyadh_local("2026-12-27T20:00") == datetime(2026, 12, 27, 17, 0, tzinfo=timezone.utc)


def test_prepare_window_and_empty_day_skipped(db, monkeypatch):
    # 19:00 Riyadh, lead 45 => preparation starts 19:15.
    early = datetime(2026, 12, 26, 16, 0, tzinfo=timezone.utc)
    result = ensure_daily_preparation(db, early)
    assert result["status"] == "not_due"

    # 19:20 Riyadh, inside window, no eligible clips -> skip cleanly.
    in_window = datetime(2026, 12, 26, 16, 20, tzinfo=timezone.utc)
    result = ensure_daily_preparation(db, in_window)
    assert result["status"] == "skipped"
    assert result["prepared"] == []

    # 20:10 Riyadh: window closed. No late publication is started.
    closed = datetime(2026, 12, 26, 17, 10, tzinfo=timezone.utc)
    assert ensure_daily_preparation(db, closed)["status"] == "window_closed"

    # Auto-prepare disabled.
    save_agent_settings(db, SettingsPatch(auto_prepare=False))
    assert ensure_daily_preparation(db, in_window)["status"] == "disabled"


def test_prepare_window_calls_pipeline_for_each_remaining_slot(db, monkeypatch):
    calls = []

    def fake_prepare(db_, trigger="worker", now=None, user_id=None):
        calls.append(trigger)
        return {"status": "scheduled"}

    monkeypatch.setattr(scheduler_module, "prepare_next_candidate", fake_prepare)
    save_agent_settings(db, SettingsPatch(daily_count=2, auto_prepare=True))
    in_window = datetime(2026, 12, 26, 16, 20, tzinfo=timezone.utc)
    result = ensure_daily_preparation(db, in_window)
    assert result["status"] == "prepared"
    assert len(result["prepared"]) == 2
    assert calls == ["scheduler", "scheduler"]


def test_manual_publish_tick_never_calls_tiktok(db, monkeypatch):
    # No approved posts exist; function must not attempt any network publish in manual mode.
    called = []
    monkeypatch.setattr(scheduler_module, "publish_approved_post", lambda *a, **k: called.append(1))
    result = run_publish_due(db, datetime(2026, 12, 26, 17, 1, tzinfo=timezone.utc))
    assert result["published"] == []
    assert called == []


# ---------------------------------------------------------------- OAuth


def test_oauth_state_is_signed_and_expires():
    user = make_user(db=None) if False else None  # no DB needed
    state = create_oauth_state("00000000-0000-0000-0000-000000000001")
    payload = decode_oauth_state(state)
    assert payload["sub"] == "00000000-0000-0000-0000-000000000001"
    assert payload["type"] == "tiktok_oauth"
    with pytest.raises(Exception):
        decode_oauth_state(state + "tampered")
    with pytest.raises(jwt.InvalidTokenError):
        decode_oauth_state(jwt.encode({"sub": "x", "type": "access", "exp": 9999999999}, get_config().jwt_secret, algorithm="HS256"))


def test_tokens_are_encrypted_at_rest_and_connection_enables_eligibility(db, monkeypatch):
    cfg = get_config()
    monkeypatch.setattr(cfg, "tiktok_enabled", True)
    monkeypatch.setattr(cfg, "tiktok_audit_approved", True)
    monkeypatch.setattr(cfg, "tiktok_client_key", "client-key-test")
    monkeypatch.setattr(cfg, "tiktok_client_secret", "client-secret-test")
    monkeypatch.setattr(cfg, "tiktok_redirect_uri", "http://localhost:8000/api/v1/tiktok/oauth/callback")
    assert cfg.token_encryption_key

    user = make_user(db)
    assert direct_eligibility(db)["eligible"] is False
    connection = store_connection(
        db,
        user,
        {
            "open_id": "open-123456789",
            "access_token": "act.secret-access-token",
            "refresh_token": "rft.secret-refresh-token",
            "expires_in": 7200,
            "refresh_expires_in": 15552000,
            "scope": "user.info.basic,video.publish",
            "display_name": "Test Creator",
        },
    )
    assert "secret-access-token" not in connection.access_token_encrypted
    assert "secret-refresh-token" not in connection.refresh_token_encrypted
    assert decrypt_token(connection.access_token_encrypted) == "act.secret-access-token"
    assert decrypt_token(connection.refresh_token_encrypted) == "rft.secret-refresh-token"

    eligibility = direct_eligibility(db)
    assert eligibility["eligible"] is True
    assert eligibility["reasons"] == []
    assert eligibility["connection"]["display_name"] == "Test Creator"
    assert "video.publish" in eligibility["connection"]["scope"]


def test_encrypt_roundtrip_rejects_bad_key(monkeypatch):
    token = encrypt_token("hello")
    assert token != "hello"
    assert decrypt_token(token) == "hello"
    monkeypatch.setattr(get_config(), "token_encryption_key", "not-a-valid-fernet-key")
    with pytest.raises(RuntimeError):
        encrypt_token("x")


def test_authorization_url_uses_official_endpoint_and_web_oauth_params(monkeypatch):
    cfg = get_config()
    monkeypatch.setattr(cfg, "tiktok_client_key", "my-client-key")
    monkeypatch.setattr(cfg, "tiktok_scopes", "user.info.basic,video.publish")
    monkeypatch.setattr(cfg, "tiktok_redirect_uri", "https://backend.example.com/api/v1/tiktok/oauth/callback")
    url = build_authorization_url("state-123")
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == "https://www.tiktok.com/v2/auth/authorize/"
    assert query["client_key"] == ["my-client-key"]
    assert query["response_type"] == ["code"]
    assert query["scope"] == ["user.info.basic,video.publish"]
    assert query["redirect_uri"] == ["https://backend.example.com/api/v1/tiktok/oauth/callback"]
    assert query["state"] == ["state-123"]
    assert "code_challenge" not in query  # PKCE is for desktop/mobile, not web


class _FakeResponse:
    def __init__(self, status_code=200, data=None):
        self.status_code = status_code
        self._data = data or {}

    def json(self):
        return self._data


class _FakeClient:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, data=None, headers=None, json=None):
        self.calls.append({"url": url, "data": data, "headers": headers, "json": json})
        return self.response


def test_exchange_code_posts_to_official_token_endpoint(monkeypatch):
    cfg = get_config()
    monkeypatch.setattr(cfg, "tiktok_client_key", "ck")
    monkeypatch.setattr(cfg, "tiktok_client_secret", "cs")
    monkeypatch.setattr(cfg, "tiktok_redirect_uri", "https://example.com/callback")
    fake = _FakeClient(
        _FakeResponse(
            200,
            {
                "access_token": "act-1",
                "refresh_token": "rft-1",
                "open_id": "open-1",
                "expires_in": 7200,
                "refresh_expires_in": 15552000,
                "scope": "user.info.basic,video.publish",
            },
        )
    )
    monkeypatch.setattr(tiktok_module, "http_client", lambda: fake)
    data = exchange_code_for_tokens("auth-code")
    assert data["access_token"] == "act-1"
    assert fake.calls[0]["url"] == "https://open.tiktokapis.com/v2/oauth/token/"
    assert fake.calls[0]["data"]["grant_type"] == "authorization_code"
    assert fake.calls[0]["data"]["code"] == "auth-code"
    assert fake.calls[0]["data"]["client_secret"] == "cs"

    bad = _FakeClient(_FakeResponse(400, {"error": "invalid_grant", "error_description": "bad code"}))
    monkeypatch.setattr(tiktok_module, "http_client", lambda: bad)
    with pytest.raises(tiktok_module.TikTokError):
        exchange_code_for_tokens("bad")


def test_chunk_plan_follows_tiktok_file_upload_rules():
    assert compute_chunks(4_194_304) == (4_194_304, 1)  # under 5MB => one request
    assert compute_chunks(10_000_000) == (10_000_000, 1)
    # TikTok's documented example: 50,000,123 bytes => 5 chunks of 10MB with trailing 123 folded in.
    assert compute_chunks(50_000_123) == (10_000_000, 5)
    assert compute_chunks(50_000_000) == (10_000_000, 5)
    chunk, count = compute_chunks(120_000_000)
    assert count == 12
    assert chunk * (count - 1) < 120_000_000 <= chunk * count
    with pytest.raises(tiktok_module.TikTokError):
        compute_chunks(0)
