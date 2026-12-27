from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from .config import get_config
from .models import (
    ContentSource,
    DiscoveredVideo,
    Reciter,
    Setting,
    UsagePermission,
    User,
)
from .schemas import AgentSettings
from .security import hash_password
from .services.app_settings import AGENT_SETTINGS_KEY, set_setting_value
from .services.discovery import content_fingerprint

DEFAULT_RECITERS = [
    # (name_ar, name_en, slug, source, edition, priority)
    ("ياسر الدوسري", "Yasser Al-Dosari", "yasser-al-dosari", "everyayah", "Yasser_Ad-Dussary_128kbps", 10),
    ("ماهر المعيقلي", "Maher Al-Muaiqly", "maher-al-muaiqly", "alquran_cloud", "ar.mahermuaiqly", 9),
    ("عبدالرحمن السديس", "Abdulrahman Al-Sudais", "abdulrahman-al-sudais", "alquran_cloud", "ar.abdurrahmaansudais", 8),
    ("سعود الشريم", "Saud Al-Shuraim", "saud-al-shuraim", "alquran_cloud", "ar.saoodshuraym", 7),
    ("مشاري العفاسي", "Mishary Alafasy", "mishary-alafasy", "alquran_cloud", "ar.alafasy", 8),
    ("ناصر القطامي", "Nasser Al-Qatami", "nasser-al-qatami", "everyayah", "Nasser_Alqatami_128kbps", 7),
    ("بندر بليلة", "Bandar Baleela", "bandar-baleela", None, None, 5),
    ("إدريس أبكر", "Idris Abkar", "idris-abkar", None, None, 5),
    ("فارس عباد", "Fares Abbad", "fares-abbad", "everyayah", "Fares_Abbad_64kbps", 6),
    ("عبدالباسط عبدالصمد", "Abdulbasit Abdussamad", "abdulbasit-abdussamad", "alquran_cloud", "ar.abdulsamad", 7),
]

SOURCES = [
    {
        "provider": "alquran_cloud",
        "name": "AlQuran Cloud",
        "base_url": "https://api.alquran.cloud/v1",
        "is_enabled": True,
        "description": "واجهة API عامة وموثقة للنص القرآني (quran-uthmani) وتسجيلات صوتية آية بآية عبر cdn.islamic.network. الإذن بإعادة استخدام التسجيلات لأغراض النشر لا يُفترض تلقائيًا ويجب توثيقه في وحدة الحقوق.",
        "details": {"text_edition": "quran-uthmani", "audio_host": "cdn.islamic.network", "bitrate": 128, "docs": "https://alquran.cloud/api"},
    },
    {
        "provider": "everyayah",
        "name": "EveryAyah",
        "base_url": "https://everyayah.com/data",
        "is_enabled": True,
        "description": "ملفات صوتية عامة آية بآية لقراء غير متوفرين في نسخ AlQuran Cloud الصوتية. الحقوق تبقى بحاجة إلى توثيق مستقل قبل أي نشر.",
        "details": {"reciters": ["Yasser_Ad-Dussary_128kbps", "Nasser_Alqatami_128kbps", "Fares_Abbad_64kbps"], "listing": "https://everyayah.com/recitations_ayat.html"},
    },
    {
        "provider": "tiktok_public_search",
        "name": "بحث TikTok العام (غير متاح)",
        "base_url": "https://developers.tiktok.com",
        "is_enabled": False,
        "description": "TikTok لا يوفر واجهة API عامة للبحث في جميع الفيديوهات. هذا الموصل معطّل دائمًا؛ لا كشط، ولا تنزيل دون إذن، ولا استخدام لملفات تعريف الارتباط أو جلسات الدخول.",
        "details": {"available": False, "documented_reason": "No public TikTok search API; scraping and session-based bypass are prohibited."},
    },
]


def _seed_admin(db: Session) -> None:
    cfg = get_config()
    if db.query(User).count() > 0:
        return
    email = (cfg.admin_email or "").strip().lower()
    password = cfg.admin_password
    if not email or not password:
        return
    user = User(email=email, password_hash=hash_password(password), full_name=cfg.admin_name, role="admin", is_active=True)
    db.add(user)
    db.commit()


def _seed_settings(db: Session) -> None:
    if not db.query(Setting).filter(Setting.key == AGENT_SETTINGS_KEY).first():
        set_setting_value(db, AGENT_SETTINGS_KEY, AgentSettings().model_dump(mode="json"), commit=True)


def _seed_reciters(db: Session) -> None:
    existing = {r.slug for r in db.query(Reciter).all()}
    for name_ar, name_en, slug, source, edition, priority in DEFAULT_RECITERS:
        if slug in existing:
            continue
        db.add(
            Reciter(
                name_ar=name_ar,
                name_en=name_en,
                slug=slug,
                audio_source=source,
                source_edition=edition,
                priority=priority,
                is_active=True,
            )
        )
    db.commit()


def _seed_sources(db: Session) -> None:
    existing = {s.provider for s in db.query(ContentSource).all()}
    for item in SOURCES:
        if item["provider"] in existing:
            continue
        db.add(ContentSource(**item))
    db.commit()


def _seed_demo_candidate(db: Session) -> None:
    cfg = get_config()
    if not cfg.seed_demo:
        return
    if db.query(DiscoveredVideo).filter(DiscoveredVideo.is_demo.is_(True)).first():
        return
    reciter = db.query(Reciter).filter(Reciter.slug == "mishary-alafasy").first()
    if not reciter:
        return
    text = " ".join(
        [
            "بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ",
            "ٱلْحَمْدُ لِلَّهِ رَبِّ ٱلْعَٰلَمِينَ",
            "ٱلرَّحْمَٰنِ ٱلرَّحِيمِ",
            "مَٰلِكِ يَوْمِ ٱلدِّينِ",
        ]
    )
    urls = [f"https://cdn.islamic.network/quran/audio/128/ar.alafasy/{n}.mp3" for n in range(1, 5)]
    durations = [6.086, 5.590, 4.623, 4.649]
    video = DiscoveredVideo(
        reciter_id=reciter.id,
        reciter_name=reciter.name_ar,
        provider="alquran_cloud",
        provider_video_id="demo:ar.alafasy:1:1-4",
        fingerprint=content_fingerprint("demo-" + reciter.slug, 1, text),
        source_url=urls[0],
        source_api_url="https://api.alquran.cloud/v1/surah/1/quran-uthmani",
        source_account_name="AlQuran Cloud (بيانات تجريبية)",
        source_account_handle=None,
        source_account_verified=False,
        surah_number=1,
        surah_name="الفاتحة",
        ayah_from=1,
        ayah_to=4,
        ayah_text=text,
        text_edition="quran-uthmani",
        audio_urls=urls,
        ayah_durations=durations,
        duration_seconds=round(sum(durations), 3),
        audio_quality_score=88.0,
        video_quality_score=None,
        source_quality_note="بيانات تجريبية محلية للاختبار؛ ليست إذن نشر حقيقيًا.",
        source_status="available",
        rights_status="allowed",
        status="eligible",
        is_demo=True,
        ai_score=84.0,
        ai_summary="مقطع تجريبي محلي: تسجيل واضح، 4 آيات كاملة، مدة 21 ثانية. لا يُسمح بنشره على TikTok.",
        ai_metadata={"demo": True},
    )
    video.permission = UsagePermission(
        status="allowed",
        rights_holder_name="بيانات تجريبية — ليست إذنًا حقيقيًا",
        obtained_at=date.today(),
        license_type="DEMO_FIXTURE_INTERNAL_TEST_ONLY",
        evidence_url="https://example.invalid/demo-evidence",
        notes="بيانات تجريبية للاختبار المحلي فقط. ليست إذنًا حقيقيًا، والنشر المباشر محجوب للمحتوى التجريبي.",
    )
    db.add(video)
    db.commit()


def bootstrap(db: Session) -> None:
    _seed_admin(db)
    _seed_settings(db)
    _seed_reciters(db)
    _seed_sources(db)
    _seed_demo_candidate(db)
