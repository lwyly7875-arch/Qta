"""AI Agent.

The agent evaluates only clips whose rights are already documented. It cannot
change rights, invent evidence, or mark a clip as allowed. A configured
OpenAI-compatible model (BytePlus ModelArk by default) is optional; a
deterministic local evaluator always runs and is the fallback.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import get_config
from ..models import (
    AgentLog,
    DiscoveredVideo,
    ErrorLog,
    ProcessedVideo,
    Reciter,
    ScheduledPost,
    SelectedClip,
    utcnow,
)
from ..quran_meta import AYAH_COUNTS, surah_label
from ..schemas import AgentSettings
from ..time_utils import ensure_utc, riyadh_local_string, to_riyadh
from .captions import build_caption, caption_for_video
from .logs import log_action


@dataclass
class CandidateEvaluation:
    video: DiscoveredVideo
    local_score: float
    llm_score: float | None
    final_score: float
    summary: str
    issues: list[str] = field(default_factory=list)


def validate_candidate_data(video: DiscoveredVideo) -> list[str]:
    issues: list[str] = []
    if video.surah_number not in AYAH_COUNTS:
        issues.append("رقم السورة غير صالح")
        return issues
    max_ayah = AYAH_COUNTS[video.surah_number]
    if not (1 <= video.ayah_from <= video.ayah_to <= max_ayah):
        issues.append(f"نطاق الآيات خارج حدود السورة (1-{max_ayah})")
    if not video.ayah_text or len(video.ayah_text.strip()) < 3:
        issues.append("نص الآيات مفقود")
    expected_surah = surah_label(video.surah_number)
    if expected_surah and expected_surah not in video.surah_name and video.surah_name.lstrip("سورة ") != expected_surah:
        issues.append("اسم السورة لا يطابق رقمها")
    if video.text_edition != "quran-uthmani":
        issues.append("نص الآيات ليس من النسخة العثمانية الموثوقة")
    if not (15.0 <= float(video.duration_seconds) <= 30.0):
        issues.append("مدة المقطع خارج النطاق 15-30 ثانية")
    if len(video.audio_urls or []) != (video.ayah_to - video.ayah_from + 1):
        issues.append("عدد الروابط الصوتية لا يطابق عدد الآيات")
    if len(video.ayah_durations or []) != (video.ayah_to - video.ayah_from + 1):
        issues.append("عدد مدد الآيات لا يطابق عدد الآيات")
    elif abs(sum(float(x) for x in video.ayah_durations) - float(video.duration_seconds)) > 1.5:
        issues.append("مجموع مدد الآيات لا يطابق مدة المقطع")
    if video.source_account_handle and not video.source_account_verified:
        issues.append("اسم حساب المصدر غير مؤكد")
    return issues


def local_evaluation(video: DiscoveredVideo, reciter: Reciter | None, settings: AgentSettings) -> CandidateEvaluation:
    issues = validate_candidate_data(video)
    quality = float(video.audio_quality_score or 0)
    duration = float(video.duration_seconds or 0)
    duration_closeness = max(0.0, 100.0 - abs(duration - 22.0) * 2.2)
    preferred = not settings.preferred_reciter_ids or (video.reciter_id in settings.preferred_reciter_ids)
    preference_score = 100.0 if preferred else 55.0
    ayah_count = video.ayah_to - video.ayah_from + 1
    continuity = 100.0 if ayah_count <= 5 else 82.0
    priority = min(100.0, 60.0 + float(reciter.priority * 4 if reciter else 0))
    local = round(
        quality * 0.40 + duration_closeness * 0.25 + preference_score * 0.15 + continuity * 0.10 + priority * 0.10,
        2,
    )
    summary = (
        f"جودة الصوت {quality:.0f}/100، المدة {duration:.1f} ثانية، "
        f"{ayah_count} آيات كاملة دون قطع، والقارئ {'ضمن المفضلين' if preferred else 'غير مفضل'}."
    )
    if issues:
        local = max(0.0, local - 35.0 * len(issues))
        summary = "المقطع يحتاج مراجعة: " + "؛ ".join(issues)
    return CandidateEvaluation(video=video, local_score=local, llm_score=None, final_score=local, summary=summary, issues=issues)


def _extract_json(text: str) -> Any:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}|\[.*\]", text, flags=re.S)
        if not match:
            raise
        return json.loads(match.group(0))


class AIAgent:
    def __init__(self) -> None:
        self.cfg = get_config()

    @property
    def llm_configured(self) -> bool:
        return bool(self.cfg.ark_api_key and self.cfg.ark_model and self.cfg.ark_base_url)

    @property
    def provider_label(self) -> str:
        return "BytePlus ModelArk" if self.llm_configured else "محرك تقييم محلي (قواعد)"

    def _llm_chat(self, system: str, user: str, timeout: int = 20) -> str:
        if not self.llm_configured:
            raise RuntimeError("LLM is not configured")
        response = httpx.post(
            self.cfg.ark_base_url,
            headers={
                "Authorization": f"Bearer {self.cfg.ark_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.cfg.ark_model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": 0.2,
                "max_tokens": 1000,
            },
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
        return str(data["choices"][0]["message"]["content"])

    def _llm_rerank(self, candidates: list[DiscoveredVideo]) -> dict[str, tuple[float, str]]:
        if not self.llm_configured or not candidates:
            return {}
        facts = [
            {
                "id": str(v.fingerprint),
                "surah": v.surah_name,
                "ayahs": f"{v.ayah_from}-{v.ayah_to}",
                "reciter": v.reciter_name,
                "duration": round(v.duration_seconds, 2),
                "ayah_count": v.ayah_to - v.ayah_from + 1,
                "audio_quality": v.audio_quality_score,
            }
            for v in candidates[:12]
        ]
        system = (
            "أنت وكيل تقييم لمحتوى قرآني. قيّم جودة الإمكانات التحريرية لكل مقطع من 0 إلى 100 "
            "اعتمادًا على وضوح التسجيل، والمدة المناسبة بين 15 و30 ثانية، واكتمال الآيات. "
            "لا تغيّر حالة الحقوق ولا تخترع بيانات. أعد JSON فقط بالشكل: "
            '{"reviews":[{"id":"<id>","score":0-100,"summary":"سبب قصير"}]}'
        )
        raw = self._llm_chat(system, json.dumps({"candidates": facts}, ensure_ascii=False))
        parsed = _extract_json(raw)
        output: dict[str, tuple[float, str]] = {}
        for item in (parsed.get("reviews") if isinstance(parsed, dict) else []) or []:
            fid = str(item.get("id", ""))
            try:
                score = float(item.get("score"))
            except (TypeError, ValueError):
                continue
            if fid in {v.fingerprint for v in candidates}:
                output[fid] = (max(0.0, min(100.0, score)), str(item.get("summary", ""))[:500])
        return output

    def evaluate_candidates(
        self, db: Session, candidates: list[DiscoveredVideo], settings: AgentSettings
    ) -> list[CandidateEvaluation]:
        reciters = {r.id: r for r in db.query(Reciter).all()}
        evals = [local_evaluation(v, reciters.get(v.reciter_id), settings) for v in candidates]
        llm_results: dict[str, tuple[float, str]] = {}
        if self.llm_configured:
            try:
                llm_results = self._llm_rerank(candidates)
            except Exception as exc:  # noqa: BLE001
                log_action(
                    db,
                    "ai",
                    "llm_fallback",
                    f"تعذر استخدام مزوّد الذكاء الاصطناعي؛ تم الرجوع للمقيّم المحلي: {str(exc)[:200]}",
                    level="warning",
                )
        for evaluation in evals:
            video = evaluation.video
            llm = llm_results.get(video.fingerprint)
            if llm and not evaluation.issues:
                evaluation.llm_score = llm[0]
                evaluation.final_score = round(evaluation.local_score * 0.7 + llm[0] * 0.3, 2)
                if llm[1]:
                    evaluation.summary = f"{evaluation.summary} — تقييم النموذج: {llm[1]}"
            video.ai_score = evaluation.final_score
            video.ai_summary = evaluation.summary
            video.ai_metadata = {
                **(video.ai_metadata or {}),
                "local_score": evaluation.local_score,
                "llm_score": evaluation.llm_score,
                "final_score": evaluation.final_score,
                "issues": evaluation.issues,
                "provider": self.provider_label,
                "evaluated_at": utcnow().isoformat(),
            }
        return evals

    def suggest_description(self, video: DiscoveredVideo) -> tuple[str, str]:
        """Return (caption, method). Captions are validated against strict facts."""
        handle = video.source_account_handle if video.source_account_verified else None
        deterministic = build_caption(video.reciter_name, video.surah_name, handle)
        if not self.llm_configured:
            return deterministic, "deterministic"
        system = (
            "اكتب وصفًا عربيًا قصيرًا ومؤثرًا لمقطع تلاوة قرآنية. لا تخترع أي معلومة، "
            "ولا تضف أي حساب @ غير الحساب المؤكد المذكور. يجب أن يذكر اسم السورة واسم القارئ، "
            "وأن يحتوي حرفيًا على الوسوم: #القرآن_الكريم #تلاوة_خاشعة #قرآن #تدبر. "
            'أعد JSON فقط: {"caption":"..."}'
        )
        facts = {
            "surah": video.surah_name,
            "reciter": video.reciter_name,
            "confirmed_source_handle": handle,
        }
        try:
            raw = self._llm_chat(system, json.dumps(facts, ensure_ascii=False), timeout=15)
            parsed = _extract_json(raw)
            candidate = str(parsed.get("caption", "")) if isinstance(parsed, dict) else ""
            final_caption = caption_for_video(video, candidate)
            if final_caption.strip() != deterministic.strip() and final_caption.strip() == candidate.strip():
                return final_caption.strip(), "llm_validated"
        except Exception:  # noqa: BLE001
            pass
        return deterministic, "deterministic"

    def daily_report(self, db: Session, settings: AgentSettings) -> dict[str, Any]:
        now = utcnow()
        found = db.query(func.count(DiscoveredVideo.id)).scalar() or 0
        eligible = (
            db.query(func.count(DiscoveredVideo.id))
            .filter(
                DiscoveredVideo.rights_status == "allowed",
                DiscoveredVideo.status.in_(["discovered", "eligible"]),
            )
            .scalar()
            or 0
        )
        ready = db.query(func.count(ProcessedVideo.id)).filter(ProcessedVideo.status == "ready").scalar() or 0
        published = (
            db.query(func.count(ScheduledPost.id)).filter(ScheduledPost.status == "published").scalar() or 0
        )
        awaiting = (
            db.query(func.count(ScheduledPost.id))
            .filter(ScheduledPost.status.in_(["awaiting_approval", "approved"]))
            .scalar()
            or 0
        )
        next_post = (
            db.query(ScheduledPost)
            .filter(
                ScheduledPost.status.in_(["awaiting_approval", "approved"]),
                ScheduledPost.scheduled_for >= now,
            )
            .order_by(ScheduledPost.scheduled_for.asc())
            .first()
        )
        errors_today = (
            db.query(func.count(ErrorLog.id))
            .filter(ErrorLog.resolved_at.is_(None), ErrorLog.created_at >= now.replace(hour=0, minute=0, second=0, microsecond=0))
            .scalar()
            or 0
        )
        last_error = db.query(ErrorLog).order_by(ErrorLog.created_at.desc()).first()
        summary_parts = [
            f"تم رصد {found} مقطعًا، منها {eligible} مؤهل للحقوق.",
            f"يوجد {ready} فيديو جاهز و{awaiting} منشور مجدول.",
            f"تم نشر {published} منشورًا عبر TikTok.",
        ]
        if next_post:
            summary_parts.append(f"الموعد القادم: {riyadh_local_string(next_post.scheduled_for)} بتوقيت الرياض.")
        if errors_today:
            summary_parts.append(f"يوجد {errors_today} خطأ غير محلول.")
        else:
            summary_parts.append("لا توجد أخطاء غير محلولة.")
        return {
            "generated_at": now.isoformat(),
            "provider": self.provider_label,
            "summary": " ".join(summary_parts),
            "counts": {
                "found": found,
                "eligible": eligible,
                "processed_ready": ready,
                "scheduled_active": awaiting,
                "published": published,
            },
            "errors_open": errors_today,
            "last_error": {
                "message": last_error.message,
                "stage": last_error.stage,
                "code": last_error.code,
                "created_at": last_error.created_at.isoformat(),
            }
            if last_error
            else None,
            "next_publish": {
                "id": str(next_post.id),
                "scheduled_for": next_post.scheduled_for.isoformat(),
                "scheduled_for_local": riyadh_local_string(next_post.scheduled_for),
                "status": next_post.status,
            }
            if next_post
            else None,
            "publishing_mode": settings.publishing_mode,
            "recommendation": (
                "راجع الحقوق ووثّق الإذن قبل الموعد." if awaiting == 0 else "راجع المنشورات المنتظرة للموافقة قبل موعد النشر."
            ),
        }
