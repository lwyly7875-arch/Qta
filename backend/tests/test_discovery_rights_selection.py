import uuid

import pytest

from app.models import ContentSource, DiscoveredVideo, SelectedClip
from app.schemas import AgentSettings, RightsUpdate
from app.services import discovery as discovery_module
from app.services.ai_agent import local_evaluation, validate_candidate_data
from app.services.captions import build_caption, validate_caption
from app.services.discovery import (
    DiscoveryError,
    content_fingerprint,
    discover_reciter_surah,
    fetch_surah_audio_meta,
    find_clip_groups,
    run_discovery,
)
from app.services.rights import apply_rights_update, rights_is_documented, validate_rights
from app.services.selection import candidate_exclusion_reasons, select_next_candidate

from conftest import make_reciter, make_user, make_video


def _settings():
    return AgentSettings(min_duration=15, max_duration=30, preferred_reciter_ids=[], discovery_surahs=[1])


def test_find_clip_groups_keeps_whole_ayahs_and_duration_bounds():
    groups = find_clip_groups([4, 4, 4, 4, 4], 15, 30)
    assert [(g.ayah_from, g.ayah_to) for g in groups] == [(1, 4), (2, 5)]
    assert all(15 <= g.duration <= 30 for g in groups)
    # A single ayah longer than the maximum can never be cut to fit; only later whole ayahs may form a clip.
    after_long = find_clip_groups([31, 5, 5, 5], 15, 30)
    assert [(g.ayah_from, g.ayah_to) for g in after_long] == [(2, 4)]
    assert all(g.ayah_from > 1 for g in after_long)
    # Total duration shorter than the minimum => no candidate.
    assert find_clip_groups([4, 4, 4], 15, 30) == []
    # Do not exceed maximum.
    long_groups = find_clip_groups([10, 10, 10], 15, 30)
    assert [(g.ayah_from, g.ayah_to) for g in long_groups] == [(1, 2), (2, 3)]


def test_fingerprint_is_stable_and_whitespace_insensitive():
    a = content_fingerprint("reciter-a", 55, "بِسْمِ   ٱللَّهِ")
    b = content_fingerprint("reciter-a", 55, "بِسْمِ ٱللَّهِ")
    c = content_fingerprint("reciter-b", 55, "بِسْمِ ٱللَّهِ")
    assert a == b
    assert a != c
    assert len(a) == 64


def test_everyayah_urls_are_built_from_public_pattern(db):
    reciter = make_reciter(db, audio_source="everyayah", source_edition="Yasser_Ad-Dussary_128kbps")
    entries, _ = fetch_surah_audio_meta(reciter, 1, client=object())
    assert len(entries) == 7
    assert entries[0]["url"] == "https://everyayah.com/data/Yasser_Ad-Dussary_128kbps/001001.mp3"
    assert entries[6]["url"] == "https://everyayah.com/data/Yasser_Ad-Dussary_128kbps/001007.mp3"
    assert entries[6]["global_number"] == 7


def test_discovery_stores_candidate_with_full_metadata_and_deduplicates(db, monkeypatch):
    db.add(ContentSource(name="AlQuran Cloud", provider="alquran_cloud", base_url="https://example.com", is_enabled=True))
    db.commit()
    reciter = make_reciter(db, audio_source="alquran_cloud", source_edition="ar.alafasy")
    texts = {1: "بِسْمِ ٱللَّهِ", 2: "ٱلْحَمْدُ لِلَّهِ", 3: "ٱلرَّحْمَٰنِ", 4: "ٱلرَّحِيمِ"}
    durations = {1: 6.0, 2: 5.5, 3: 5.0, 4: 4.0}

    monkeypatch.setattr(
        discovery_module,
        "fetch_surah_text",
        lambda surah, client: ("quran-uthmani", texts, "https://api.alquran.cloud/v1/surah/1/quran-uthmani"),
    )
    monkeypatch.setattr(
        discovery_module,
        "fetch_surah_audio_meta",
        lambda r, surah, client: (
            [
                {"ayah": i, "global_number": i, "url": f"https://cdn.islamic.network/quran/audio/128/ar.alafasy/{i}.mp3"}
                for i in range(1, 5)
            ],
            "https://api.alquran.cloud/v1/surah/1/ar.alafasy",
        ),
    )
    monkeypatch.setattr(discovery_module, "ffprobe_duration", lambda url, timeout=20: durations[int(url.rsplit("/", 1)[1].split(".")[0])])

    first = discover_reciter_surah(db, reciter, 1, _settings(), client=object())
    db.commit()
    assert first["status"] == "ok"
    assert first["created"] == 1
    assert first["duplicates"] == 0
    video = db.query(DiscoveredVideo).one()
    assert (video.ayah_from, video.ayah_to) == (1, 3)
    assert video.duration_seconds == pytest.approx(16.5)
    assert video.ayah_text == "بِسْمِ ٱللَّهِ ٱلْحَمْدُ لِلَّهِ ٱلرَّحْمَٰنِ"
    assert video.text_edition == "quran-uthmani"
    assert len(video.audio_urls) == 3
    assert video.audio_quality_score == 88.0
    assert video.rights_status == "needs_permission"  # discovery never assumes permission
    assert video.source_account_handle is None
    assert video.source_account_verified is True

    second = discover_reciter_surah(db, reciter, 1, _settings(), client=object())
    db.commit()
    assert second["created"] == 0
    assert second["duplicates"] == 1
    assert db.query(DiscoveredVideo).count() == 1


def test_discovery_does_not_fabricate_for_unsupported_reciter(db):
    reciter = make_reciter(db, name_ar="بندر بليلة", audio_source=None, source_edition=None)
    result = discover_reciter_surah(db, reciter, 1, _settings(), client=object())
    assert result["status"] == "unavailable"
    assert result["created"] == 0
    summary = run_discovery(db, [1], [reciter.id], trigger="test")
    assert summary["created"] == 0
    assert summary["searched"] == 0
    assert len(summary["unavailable"]) == 1
    assert db.query(DiscoveredVideo).count() == 0


def test_discovery_rejects_unknown_source_host():
    with pytest.raises(DiscoveryError):
        discovery_module.ffprobe_duration("https://evil.example.com/audio.mp3", 1)


# ---------------------------------------------------------------- rights


def test_rights_allowed_requires_complete_real_evidence():
    empty = RightsUpdate(status="allowed")
    errors = validate_rights(empty)
    assert len(errors) >= 4

    mention_only = RightsUpdate(
        status="allowed",
        rights_holder_name="فلان",
        obtained_at=__import__("datetime").date(2026, 1, 1),
        license_type="ذكر الاسم",
        evidence_url="",
    )
    assert any("دليل" in e for e in validate_rights(mention_only))

    future = RightsUpdate(
        status="allowed",
        rights_holder_name="مالك",
        obtained_at=__import__("datetime").date(2099, 1, 1),
        license_type="إذن كتابي",
        evidence_url="https://example.com/evidence",
    )
    assert any("المستقبل" in e for e in validate_rights(future))

    invalid_url = future.model_copy(update={"obtained_at": __import__("datetime").date(2026, 1, 1), "evidence_url": "javascript:alert(1)"})
    assert any("http" in e for e in validate_rights(invalid_url))

    valid = invalid_url.model_copy(update={"evidence_url": "https://example.com/evidence.pdf"})
    assert validate_rights(valid) == []


def test_apply_rights_controls_eligibility_and_logs_operation(db):
    user = make_user(db)
    video = make_video(db)
    assert not rights_is_documented(video)

    apply_rights_update(
        db,
        video,
        RightsUpdate(
            status="allowed",
            rights_holder_name="مالك التسجيل",
            obtained_at=__import__("datetime").date(2026, 2, 1),
            license_type="إذن كتابي مباشر",
            evidence_url="https://example.com/permission/42",
            notes="موثق",
        ),
        user,
    )
    db.refresh(video)
    assert video.rights_status == "allowed"
    assert video.status == "eligible"
    assert video.permission is not None
    assert rights_is_documented(video)
    assert video.permission.verified_by == user.id
    assert db.query(DiscoveredVideo).one().rights_status == "allowed"

    apply_rights_update(
        db,
        video,
        RightsUpdate(status="unknown", notes="الدليل لم يعد متاحًا"),
        user,
    )
    db.refresh(video)
    assert video.rights_status == "unknown"
    assert not rights_is_documented(video)
    assert video.status == "rejected"


def test_caption_mentions_uploader_only_when_verified():
    no_handle = build_caption("مشاري العفاسي", "الفاتحة", None)
    assert "مصدر التسجيل" not in no_handle
    assert "@" not in no_handle
    assert "القارئ: مشاري العفاسي" in no_handle
    for tag in ("#القرآن_الكريم", "#تلاوة_خاشعة", "#قرآن", "#تدبر"):
        assert tag in no_handle

    with_handle = build_caption("مشاري العفاسي", "الفاتحة", "quran_source")
    assert "مصدر التسجيل: @quran_source" in with_handle
    assert validate_caption(with_handle, "مشاري العفاسي", "الفاتحة", "quran_source")
    assert not validate_caption(with_handle, "مشاري العفاسي", "الفاتحة", None)
    fake_handle = build_caption("مشاري العفاسي", "الفاتحة", None) + "\n@someone"
    assert not validate_caption(fake_handle, "مشاري العفاسي", "الفاتحة", None)


# ---------------------------------------------------------------- selection & AI


def test_unverified_rights_excluded_from_selection(db):
    video = make_video(db, allowed=False)
    settings = _settings()
    reasons = candidate_exclusion_reasons(db, video, settings)
    assert any("حقوق" in r for r in reasons)
    decision = select_next_candidate(db, settings)
    assert decision.selected is None
    assert decision.excluded


def test_duplicate_and_overlap_are_excluded(db):
    reciter = make_reciter(db)
    first = make_video(db, reciter, ayah_from=1, ayah_to=4, allowed=True)
    clip = SelectedClip(
        discovered_video_id=first.id,
        status="selected",
        ayah_from=1,
        ayah_to=4,
        duration_seconds=20,
        score=80,
        rationale="test",
    )
    first.status = "selected"
    db.add(clip)
    db.commit()

    overlapping = make_video(db, reciter, ayah_from=2, ayah_to=3, allowed=True)
    exact = make_video(db, reciter, ayah_from=1, ayah_to=4, allowed=True)
    settings = _settings()
    overlap_reasons = candidate_exclusion_reasons(db, overlapping, settings)
    exact_reasons = candidate_exclusion_reasons(db, exact, settings)
    assert any("يتداخل" in r for r in overlap_reasons)
    assert any("يتداخل" in r or "سبق" in r for r in exact_reasons)
    decision = select_next_candidate(db, settings)
    assert decision.selected is None


def test_selection_prefers_documented_higher_quality_candidate(db):
    r_low = make_reciter(db, name_ar="قارئ منخفض", slug="low", audio_source="everyayah", source_edition="Fares_Abbad_64kbps")
    r_high = make_reciter(db, name_ar="قارئ مرتفع", slug="high", audio_source="alquran_cloud", source_edition="ar.alafasy")
    low = make_video(db, r_low, surah_number=49, surah_name="الحجرات", allowed=True, audio_quality=60)
    high = make_video(db, r_high, surah_number=49, surah_name="الحجرات", allowed=True, audio_quality=95)
    decision = select_next_candidate(db, _settings())
    assert decision.selected is not None
    assert decision.selected.video.id == high.id
    assert high.ai_score is not None
    assert low.ai_score is not None
    assert high.ai_score > low.ai_score


def test_ai_validation_detects_wrong_surah_and_ayah_range(db):
    video = make_video(db, make_reciter(db), surah_number=1, surah_name="الفاتحة", ayah_from=1, ayah_to=2, duration=20)
    assert validate_candidate_data(video) == []
    video.ayah_to = 8  # Al-Fatiha has only 7 ayahs
    video.surah_name = "البقرة"  # name does not match number
    issues = validate_candidate_data(video)
    assert any("نطاق الآيات" in i for i in issues)
    assert any("اسم السورة" in i for i in issues)

    video2 = make_video(db, make_reciter(db), surah_number=1, surah_name="الفاتحة", ayah_from=1, ayah_to=2, duration=10)
    evaluation = local_evaluation(video2, None, _settings())
    assert any("15-30" in i for i in evaluation.issues)
    assert evaluation.final_score <= 65
