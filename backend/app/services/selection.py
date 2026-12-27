from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import or_, and_
from sqlalchemy.orm import Session

from ..models import DiscoveredVideo, Reciter, SelectedClip, utcnow
from ..schemas import AgentSettings
from .ai_agent import AIAgent, CandidateEvaluation
from .rights import rights_is_documented


@dataclass
class SelectionDecision:
    selected: CandidateEvaluation | None
    evaluations: list[CandidateEvaluation]
    excluded: list[dict[str, str]]


def _overlaps_existing_selection(db: Session, video: DiscoveredVideo) -> bool:
    if not video.reciter_id:
        return False
    query = (
        db.query(DiscoveredVideo)
        .join(SelectedClip, SelectedClip.discovered_video_id == DiscoveredVideo.id)
        .filter(
            DiscoveredVideo.id != video.id,
            DiscoveredVideo.reciter_id == video.reciter_id,
            DiscoveredVideo.surah_number == video.surah_number,
            DiscoveredVideo.ayah_from <= video.ayah_to,
            DiscoveredVideo.ayah_to >= video.ayah_from,
        )
    )
    return db.query(query.exists()).scalar() or False


def candidate_exclusion_reasons(
    db: Session, video: DiscoveredVideo, settings: AgentSettings
) -> list[str]:
    reasons: list[str] = []
    if video.rights_status != "allowed" or not rights_is_documented(video):
        reasons.append("حقوق الاستخدام غير موثقة")
    if video.status not in ("discovered", "eligible"):
        reasons.append(f"حالة المقطع لا تسمح بالاختيار ({video.status})")
    if video.source_status != "available":
        reasons.append("المصدر غير متاح")
    if not (settings.min_duration <= float(video.duration_seconds) <= settings.max_duration):
        reasons.append(f"المدة {video.duration_seconds:.1f} ثانية خارج النطاق {settings.min_duration}-{settings.max_duration}")
    if not (15.0 <= float(video.duration_seconds) <= 30.0):
        reasons.append("المدة خارج النطاق الثابت 15-30 ثانية")
    reciter = db.get(Reciter, video.reciter_id) if video.reciter_id else None
    if not reciter or not reciter.is_active:
        reasons.append("القارئ غير مفعّل")
    elif settings.preferred_reciter_ids and reciter.id not in settings.preferred_reciter_ids:
        reasons.append("القارئ ليس ضمن المفضلين في الإعدادات")
    if video.reciter_id:
        selected = db.query(SelectedClip).filter(SelectedClip.discovered_video_id == video.id).first()
        if selected:
            reasons.append("تمت معالجة هذا المقطع سابقًا")
        elif _overlaps_existing_selection(db, video):
            reasons.append("يتداخل نصه مع مقطع سبق اختياره لنفس القارئ والسورة")
    return reasons


def select_next_candidate(db: Session, settings: AgentSettings) -> SelectionDecision:
    # Load pending candidates including those without documented rights so the
    # decision log shows them with an explicit exclusion reason.
    rows = (
        db.query(DiscoveredVideo)
        .filter(DiscoveredVideo.status.in_(["discovered", "eligible", "needs_permission", "rejected"]))
        .order_by(DiscoveredVideo.created_at.desc())
        .limit(300)
        .all()
    )
    excluded: list[dict[str, str]] = []
    eligible: list[DiscoveredVideo] = []
    for video in rows:
        reasons = candidate_exclusion_reasons(db, video, settings)
        if reasons:
            excluded.append(
                {"id": str(video.id), "title": f"{video.reciter_name} - {video.surah_name}", "reason": "؛ ".join(reasons)}
            )
        else:
            eligible.append(video)

    # Also include demo fixtures (allowed + valid) for local pipeline exercises.
    # Demo clips are blocked later from direct TikTok publishing.
    agent = AIAgent()
    evaluations = agent.evaluate_candidates(db, eligible, settings) if eligible else []
    valid = [e for e in evaluations if not e.issues]
    invalid = [e for e in evaluations if e.issues]
    for e in invalid:
        excluded.append(
            {"id": str(e.video.id), "title": f"{e.video.reciter_name} - {e.video.surah_name}", "reason": "؛ ".join(e.issues)}
        )
    valid.sort(key=lambda e: (e.final_score, e.local_score), reverse=True)
    selected = valid[0] if valid else None
    return SelectionDecision(selected=selected, evaluations=valid, excluded=excluded)


def create_selected_clip(db: Session, evaluation: CandidateEvaluation, user_id: UUID | None = None) -> SelectedClip:
    video = evaluation.video
    clip = SelectedClip(
        discovered_video_id=video.id,
        status="selected",
        score=evaluation.final_score,
        rationale=evaluation.summary,
        ayah_from=video.ayah_from,
        ayah_to=video.ayah_to,
        duration_seconds=video.duration_seconds,
        ai_review={
            "local_score": evaluation.local_score,
            "llm_score": evaluation.llm_score,
            "final_score": evaluation.final_score,
            "summary": evaluation.summary,
            "issues": evaluation.issues,
        },
        created_by=user_id,
    )
    db.add(clip)
    video.status = "selected"
    db.flush()
    return clip
