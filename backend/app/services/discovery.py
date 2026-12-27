"""Discovery Engine.

Only documented, public Quran audio endpoints are used:
- AlQuran Cloud API (text + by-ayah audio editions on cdn.islamic.network)
- EveryAyah.com public by-ayah files for reciters not present in AlQuran Cloud

TikTok has no public search API for all videos. The `tiktok_public_search`
connector is intentionally disabled and never scrapes or fakes results.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from ..config import get_config
from ..models import ContentSource, DiscoveredVideo, Reciter, utcnow
from ..quran_meta import AYAH_COUNTS, surah_label
from .app_settings import get_agent_settings
from .logs import log_action, log_error

ALQURAN_API = "https://api.alquran.cloud/v1"
EVERYAYAH_BASE = "https://everyayah.com/data"
QURAN_CDN = "https://cdn.islamic.network/quran/audio/128"
SUPPORTED_SOURCES = {"alquran_cloud", "everyayah"}
SUPPORTED_BITRATES = {"alquran_cloud": 128, "everyayah": 64}
REQUIRED_AYAH_RANGE = 15.0
MAX_CLIP_RANGE = 30.0


class DiscoveryError(RuntimeError):
    pass


@dataclass
class ClipGroup:
    ayah_from: int
    ayah_to: int
    duration: float


def normalize_arabic_text(text: str) -> str:
    text = re.sub(r"[\u061c\u200e\u200f\u202a-\u202e\ufeff]", "", text or "")
    return re.sub(r"\s+", " ", text).strip()


def content_fingerprint(reciter_slug: str, surah_number: int, ayah_text: str) -> str:
    raw = f"{reciter_slug}|{surah_number}|{normalize_arabic_text(ayah_text)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def audio_quality_score(provider: str) -> float:
    bitrate = SUPPORTED_BITRATES.get(provider, 64)
    if bitrate >= 192:
        return 96.0
    if bitrate >= 128:
        return 88.0
    return 68.0


def find_clip_groups(durations: list[float], min_duration: float, max_duration: float) -> list[ClipGroup]:
    """Group whole consecutive ayahs. No ayah or word is ever cut."""
    groups: list[ClipGroup] = []
    n = len(durations)
    for start in range(n):
        total = 0.0
        for end in range(start, n):
            total += float(durations[end])
            if total > max_duration:
                break
            if total >= min_duration:
                groups.append(ClipGroup(start + 1, end + 1, round(total, 3)))
                break
    # Prefer varied, shorter windows: for each start keep the first valid group.
    return groups


def ffprobe_duration(url: str, timeout: int = 20) -> float:
    cfg = get_config()
    parsed = urlparse(url)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in cfg.media_hosts:
        raise DiscoveryError("رابط الصوت ليس من مضيف مسموح به")
    cmd = [
        cfg.ffprobe_bin,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        "-rw_timeout",
        str(timeout * 1_000_000),
        url,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 5, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DiscoveryError(f"تعذر قياس مدة الصوت: {exc}") from exc
    value = (result.stdout or "").strip().splitlines()
    if result.returncode != 0 or not value:
        raise DiscoveryError("تعذر قراءة مدة المقطع الصوتي من المصدر")
    try:
        duration = float(value[0])
    except ValueError as exc:
        raise DiscoveryError("مدة الصوت غير صالحة") from exc
    if duration <= 0 or duration > 1800:
        raise DiscoveryError("مدة الصوت خارج النطاق المعقول")
    return round(duration, 3)


def _probe_many(urls: list[str], timeout: int, probe: Callable[[str, int], float]) -> list[float]:
    durations: list[float | None] = [None] * len(urls)
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(probe, url, timeout): idx for idx, url in enumerate(urls)}
        for future in as_completed(futures):
            idx = futures[future]
            try:
                durations[idx] = future.result()
            except Exception as exc:  # noqa: BLE001
                errors.append(str(exc)[:160])
    if errors or any(d is None for d in durations):
        raise DiscoveryError("تعذر قياس مدة بعض الآيات: " + "; ".join(errors[:2] or ["خطأ غير معروف"]))
    return [float(d) for d in durations if d is not None]


def fetch_surah_audio_meta(
    reciter: Reciter, surah_number: int, client: httpx.Client
) -> tuple[list[dict[str, Any]], str]:
    """Return ayah entries {ayah, global_number, url} and source API URL."""
    if reciter.audio_source not in SUPPORTED_SOURCES or not reciter.source_edition:
        raise DiscoveryError("القارئ غير مرتبط بمصدر صوتي مدعوم")
    if surah_number not in AYAH_COUNTS:
        raise DiscoveryError("رقم السورة غير صالح")
    if reciter.audio_source == "alquran_cloud":
        api_url = f"{ALQURAN_API}/surah/{surah_number}/{reciter.source_edition}"
        response = client.get(api_url)
        if response.status_code != 200:
            raise DiscoveryError(f"AlQuran Cloud أعاد الحالة {response.status_code}")
        data = response.json().get("data") or {}
        if data.get("number") != surah_number:
            raise DiscoveryError("بيانات السورة من المصدر لا تطابق السورة المطلوبة")
        ayahs = data.get("ayahs") or []
        if len(ayahs) != AYAH_COUNTS[surah_number]:
            raise DiscoveryError("عدد آيات السورة من المصدر غير مطابق")
        entries = []
        for ayah in ayahs:
            number_in_surah = int(ayah.get("numberInSurah", 0))
            global_number = int(ayah.get("number", 0))
            url = ayah.get("audio") or f"{QURAN_CDN}/{reciter.source_edition}/{global_number}.mp3"
            entries.append({"ayah": number_in_surah, "global_number": global_number, "url": url})
        return entries, api_url

    # EveryAyah public files: {surah:03d}{ayah:03d}.mp3
    edition = reciter.source_edition.strip("/")
    entries = []
    offset = sum(AYAH_COUNTS[n] for n in range(1, surah_number))
    for ayah in range(1, AYAH_COUNTS[surah_number] + 1):
        entries.append(
            {
                "ayah": ayah,
                "global_number": offset + ayah,
                "url": f"{EVERYAYAH_BASE}/{edition}/{surah_number:03d}{ayah:03d}.mp3",
            }
        )
    api_url = f"https://everyayah.com/recitations_ayat.html"
    return entries, api_url


def fetch_surah_text(surah_number: int, client: httpx.Client) -> tuple[str, dict[int, str], str]:
    api_url = f"{ALQURAN_API}/surah/{surah_number}/quran-uthmani"
    response = client.get(api_url)
    if response.status_code != 200:
        raise DiscoveryError(f"تعذر جلب النص القرآني (الحالة {response.status_code})")
    data = response.json().get("data") or {}
    if data.get("number") != surah_number:
        raise DiscoveryError("نص السورة لا يطابق رقم السورة")
    ayahs = data.get("ayahs") or []
    if len(ayahs) != AYAH_COUNTS[surah_number]:
        raise DiscoveryError("عدد آيات النص غير مطابق")
    texts = {int(a["numberInSurah"]): normalize_arabic_text(a.get("text", "")) for a in ayahs}
    if any(not t for t in texts.values()):
        raise DiscoveryError("نص بعض الآيات فارغ")
    edition = (data.get("edition") or {}).get("identifier") or "quran-uthmani"
    return edition, texts, api_url


def _source_enabled(db: Session, provider: str) -> bool:
    row = db.query(ContentSource).filter(ContentSource.provider == provider).first()
    return bool(row and row.is_enabled)


def discover_reciter_surah(
    db: Session,
    reciter: Reciter,
    surah_number: int,
    settings: Any,
    client: httpx.Client,
    *,
    probe: Callable[[str, int], float] | None = None,
) -> dict[str, Any]:
    """Discover, validate, deduplicate and store candidates for one reciter/surah."""
    if probe is None:
        probe = ffprobe_duration
    cfg = get_config()
    if not reciter.audio_source or not reciter.source_edition:
        return {
            "status": "unavailable",
            "reason": "لا يوجد مصدر صوتي رسمي مرتبط بهذا القارئ",
            "created": 0,
            "duplicates": 0,
            "groups": 0,
        }
    if not _source_enabled(db, reciter.audio_source):
        return {
            "status": "unavailable",
            "reason": f"مصدر {reciter.audio_source} معطّل في إعدادات المصادر",
            "created": 0,
            "duplicates": 0,
            "groups": 0,
        }

    edition, texts, text_api_url = fetch_surah_text(surah_number, client)
    entries, source_api_url = fetch_surah_audio_meta(reciter, surah_number, client)
    durations = _probe_many([e["url"] for e in entries], cfg.discovery_timeout_seconds, probe)
    groups = find_clip_groups(durations, float(settings.min_duration), float(settings.max_duration))
    created = 0
    duplicates = 0
    candidates: list[DiscoveredVideo] = []
    surah_name = surah_label(surah_number)
    quality = audio_quality_score(reciter.audio_source)

    for group in groups:
        ayah_from, ayah_to = group.ayah_from, group.ayah_to
        if not (1 <= ayah_from <= ayah_to <= AYAH_COUNTS[surah_number]):
            continue
        group_entries = entries[ayah_from - 1 : ayah_to]
        text = " ".join(texts[i] for i in range(ayah_from, ayah_to + 1))
        fingerprint = content_fingerprint(reciter.slug, surah_number, text)
        existing = db.query(DiscoveredVideo).filter(DiscoveredVideo.fingerprint == fingerprint).first()
        if existing:
            duplicates += 1
            continue
        urls = [e["url"] for e in group_entries]
        provider_video_id = f"{reciter.source_edition}:{surah_number}:{ayah_from}-{ayah_to}"
        video = DiscoveredVideo(
            reciter_id=reciter.id,
            reciter_name=reciter.name_ar,
            provider=reciter.audio_source,
            provider_video_id=provider_video_id,
            fingerprint=fingerprint,
            source_url=urls[0],
            source_api_url=text_api_url or source_api_url,
            source_account_name="AlQuran Cloud" if reciter.audio_source == "alquran_cloud" else "EveryAyah.com",
            source_account_handle=None,  # Provider account is not a personal TikTok handle.
            source_account_verified=True,
            surah_number=surah_number,
            surah_name=surah_name,
            ayah_from=ayah_from,
            ayah_to=ayah_to,
            ayah_text=text,
            text_edition=edition,
            audio_urls=urls,
            ayah_durations=durations[ayah_from - 1 : ayah_to],
            duration_seconds=group.duration,
            audio_quality_score=quality,
            video_quality_score=None,
            source_quality_note=(
                f"تسجيل صوتي أصلي بجودة {SUPPORTED_BITRATES[reciter.audio_source]}kbps؛ "
                "الفيديو العمودي يُنتَج لاحقًا بواسطة محرك المعالجة."
            ),
            source_status="available",
            rights_status="needs_permission",
            status="discovered",
        )
        db.add(video)
        candidates.append(video)
        created += 1
    db.flush()

    group_sizes = [g.ayah_to - g.ayah_from + 1 for g in groups]
    return {
        "status": "ok",
        "created": created,
        "duplicates": duplicates,
        "groups": len(groups),
        "candidate_ids": [str(v.id) for v in candidates],
        "reason": "" if groups else "لا توجد مجموعة آيات كاملة مدتها بين الحد الأدنى والأعلى",
        "longest_ayah": max(durations),
        "ayah_group_sizes": group_sizes,
    }


def run_discovery(
    db: Session,
    surah_numbers: list[int],
    reciter_ids: list[uuid.UUID] | None = None,
    trigger: str = "manual",
) -> dict[str, Any]:
    """Run discovery for the requested surahs across enabled/eligible reciters."""
    cfg = get_config()
    settings = get_agent_settings(db)
    start = utcnow()
    query = db.query(Reciter).order_by(Reciter.priority.desc(), Reciter.name_ar)
    if reciter_ids:
        reciters = [r for r in query.filter(Reciter.id.in_(reciter_ids)).all() if r.is_active]
    else:
        reciters = query.filter(Reciter.is_active.is_(True)).all()
    if reciter_ids is not None and len(reciter_ids) > 0 and not reciters:
        log_action(db, "discovery", "search", "لم يُنفّذ البحث: لا يوجد قراء مفعّلون ضمن الاختيار", level="warning")
        db.commit()
        return {"created": 0, "duplicates": 0, "searched": 0, "unavailable": [], "failed": [], "surahs": surah_numbers}

    created = duplicates = searched = 0
    unavailable: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    per_pair: list[dict[str, Any]] = []
    log_action(
        db,
        "discovery",
        "search_started",
        f"بدء البحث عن مقاطع لـ {len(surah_numbers)} سورة و{len(reciters)} قارئ",
        details={"trigger": trigger, "surahs": surah_numbers, "reciters": [r.name_ar for r in reciters]},
    )
    with httpx.Client(
        timeout=cfg.discovery_timeout_seconds,
        headers={"User-Agent": "QuranTikTokAgent/1.0 (official public Quran APIs)"},
        follow_redirects=False,
    ) as client:
        for reciter in reciters:
            if reciter.audio_source not in SUPPORTED_SOURCES or not reciter.source_edition:
                message = "مصدر البحث الرسمي غير متاح لهذا القارئ"
                unavailable.append({"reciter": reciter.name_ar, "reciter_id": str(reciter.id), "reason": message})
                log_action(
                    db,
                    "discovery",
                    "source_unavailable",
                    f"{reciter.name_ar}: {message}",
                    level="warning",
                    entity_type="reciter",
                    entity_id=reciter.id,
                    details={"reciter": reciter.name_ar},
                )
                continue
            for surah in surah_numbers:
                searched += 1
                try:
                    result = discover_reciter_surah(db, reciter, surah, settings, client)
                    db.commit()
                    if result["status"] == "unavailable":
                        unavailable.append(
                            {"reciter": reciter.name_ar, "surah": surah, "reason": result["reason"]}
                        )
                        log_action(
                            db,
                            "discovery",
                            "source_unavailable",
                            f"{reciter.name_ar} - سورة {surah_label(surah)}: {result['reason']}",
                            level="warning",
                            entity_type="reciter",
                            entity_id=reciter.id,
                        )
                    else:
                        created += result["created"]
                        duplicates += result["duplicates"]
                        per_pair.append(
                            {
                                "reciter": reciter.name_ar,
                                "surah": surah,
                                "created": result["created"],
                                "duplicates": result["duplicates"],
                                "groups": result["groups"],
                            }
                        )
                        log_action(
                            db,
                            "discovery",
                            "pair_completed",
                            (
                                f"{reciter.name_ar} - سورة {surah_label(surah)}: "
                                f"{result['created']} مقطع جديد، {result['duplicates']} مكرر"
                                + (f"، {result['reason']}" if result["reason"] else "")
                            ),
                            entity_type="reciter",
                            entity_id=reciter.id,
                            details=result,
                        )
                    db.commit()
                except (DiscoveryError, httpx.HTTPError, ValueError, KeyError) as exc:
                    db.rollback()
                    message = str(exc)[:500]
                    failed.append({"reciter": reciter.name_ar, "surah": surah, "reason": message})
                    log_error(
                        db,
                        "discovery",
                        "discovery_pair_failed",
                        f"{reciter.name_ar} - سورة {surah_label(surah)}: {message}",
                        entity_type="reciter",
                        entity_id=reciter.id,
                        details={"surah": surah, "reciter": reciter.name_ar},
                        commit=True,
                    )
                else:
                    pass

    # Update content source check times.
    now = utcnow()
    for source in db.query(ContentSource).filter(ContentSource.provider.in_(list(SUPPORTED_SOURCES))).all():
        source.last_checked_at = now

    summary = {
        "created": created,
        "duplicates": duplicates,
        "searched": searched,
        "unavailable": unavailable,
        "failed": failed,
        "surahs": surah_numbers,
        "pairs": per_pair,
        "duration_seconds": round((utcnow() - start).total_seconds(), 2),
        "trigger": trigger,
    }
    log_action(
        db,
        "discovery",
        "search_completed",
        f"اكتمل البحث: {created} مقطع جديد، {duplicates} مكرر، {len(failed)} فشل، {len(unavailable)} مصدر غير متاح",
        level="info" if not failed else "warning",
        details=summary,
        commit=True,
    )
    return summary
