import os

os.environ["APP_ENV"] = "test"
os.environ["SEED_DEMO"] = "false"
os.environ["EMBEDDED_SCHEDULER"] = "false"
os.environ["TIKTOK_ENABLED"] = "false"
os.environ["TIKTOK_AUDIT_APPROVED"] = "false"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["TOKEN_ENCRYPTION_KEY"] = "Q2hBTkdFX1RISVNfS0VZX0ZPUl9MT0NBTF9PTkxZX18="
os.environ["JWT_SECRET"] = "test-jwt-secret-that-is-long-enough-for-tests"

import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import DiscoveredVideo, Reciter, UsagePermission, User
from app.security import hash_password

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
    future=True,
)


@event.listens_for(engine, "connect")
def _fk_on(dbapi_connection, _record):
    cur = dbapi_connection.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db):
    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def make_user(db, email="admin@test.com", password="Password123!", role="admin"):
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name="مستخدم اختبار",
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def auth_headers(client, email="admin@test.com", password="Password123!"):
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_reciter(db, name_ar="مشاري العفاسي", slug=None, audio_source="alquran_cloud", source_edition="ar.alafasy", active=True):
    reciter = Reciter(
        name_ar=name_ar,
        name_en="Test Reciter",
        slug=slug or f"reciter-{uuid.uuid4().hex[:8]}",
        audio_source=audio_source,
        source_edition=source_edition,
        priority=5,
        is_active=active,
    )
    db.add(reciter)
    db.commit()
    db.refresh(reciter)
    return reciter


def make_video(
    db,
    reciter=None,
    *,
    surah_number=49,
    surah_name="الحجرات",
    ayah_from=1,
    ayah_to=2,
    duration=20.0,
    rights_status="needs_permission",
    status="discovered",
    allowed=False,
    is_demo=False,
    audio_quality=88.0,
    source_status="available",
):
    reciter = reciter or make_reciter(db)
    n = ayah_to - ayah_from + 1
    if audio_quality == 88.0:
        audio_quality = audio_quality
    video = DiscoveredVideo(
        reciter_id=reciter.id,
        reciter_name=reciter.name_ar,
        provider=reciter.audio_source or "alquran_cloud",
        provider_video_id=f"test:{surah_number}:{ayah_from}-{ayah_to}:{uuid.uuid4().hex[:6]}",
        fingerprint=uuid.uuid4().hex + uuid.uuid4().hex,
        source_url="https://cdn.islamic.network/quran/audio/128/ar.alafasy/1.mp3",
        source_api_url="https://api.alquran.cloud/v1/surah/49/quran-uthmani",
        source_account_name="AlQuran Cloud",
        source_account_handle=None,
        source_account_verified=False,
        surah_number=surah_number,
        surah_name=surah_name,
        ayah_from=ayah_from,
        ayah_to=ayah_to,
        ayah_text="يَا أَيُّهَا الَّذِينَ آمَنُوا لَا تُقَدِّمُوا بَيْنَ يَدَيِ اللَّهِ وَرَسُولِهِ",
        text_edition="quran-uthmani",
        audio_urls=[f"https://cdn.islamic.network/quran/audio/128/ar.alafasy/{i}.mp3" for i in range(1, n + 1)],
        ayah_durations=[duration / n] * n,
        duration_seconds=duration,
        audio_quality_score=audio_quality,
        source_status=source_status,
        rights_status="allowed" if allowed else rights_status,
        status="eligible" if allowed and status == "discovered" else status,
        is_demo=is_demo,
    )
    db.add(video)
    db.flush()
    if allowed:
        video.permission = UsagePermission(
            discovered_video_id=video.id,
            status="allowed",
            rights_holder_name="مالك التسجيل",
            obtained_at=date(2026, 1, 1),
            license_type="إذن كتابي مباشر",
            evidence_url="https://example.com/evidence/123",
            notes="اختبار",
        )
    db.commit()
    db.refresh(video)
    return video
