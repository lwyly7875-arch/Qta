"""Scheduler jobs that run in a dedicated worker process (or embedded in local dev)."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from ..config import get_config
from ..database import SessionLocal
from ..models import ScheduledPost
from ..time_utils import RIYADH, ensure_utc, publish_slot_utc, to_riyadh, utcnow
from .ai_agent import AIAgent
from .app_settings import get_agent_settings, get_setting_value, set_setting_value, touch_worker_heartbeat
from .discovery import run_discovery
from .logs import log_action, log_error
from .pipeline import ACTIVE_POST_STATUSES, prepare_next_candidate
from .tiktok import poll_inflight_post, publish_approved_post

logger = logging.getLogger("quran_agent.scheduler")


def _active_counts_for_day(db, local_day) -> int:
    posts = db.query(ScheduledPost).filter(ScheduledPost.status.in_(ACTIVE_POST_STATUSES)).all()
    return sum(1 for p in posts if to_riyadh(p.scheduled_for).date() == local_day)


def ensure_daily_preparation(db, now: datetime | None = None) -> dict[str, Any]:
    """Prepare today's post(s) shortly before publish time. Skips the day when none qualify."""
    settings = get_agent_settings(db)
    now_utc = ensure_utc(now or utcnow())
    local_now = now_utc.astimezone(RIYADH)
    if not settings.auto_prepare:
        return {"status": "disabled", "prepared": [], "reason": "التجهيز التلقائي معطّل"}
    slot_today = publish_slot_utc(local_now.date(), settings.publish_time, settings.timezone)
    prep_start = slot_today - timedelta(minutes=settings.prep_lead_minutes)
    latest_prepare = slot_today - timedelta(minutes=5)
    if now_utc < prep_start:
        return {"status": "not_due", "prepared": [], "next_prep": prep_start.isoformat()}
    if now_utc > latest_prepare:
        return {"status": "window_closed", "prepared": [], "reason": "انتهت نافذة تجهيز منشور اليوم؛ سيُتخطى اليوم"}
    existing = _active_counts_for_day(db, local_now.date())
    remaining = max(0, settings.daily_count - existing)
    if remaining == 0:
        return {"status": "already_prepared", "prepared": []}
    prepared: list[dict[str, Any]] = []
    for _ in range(remaining):
        result = prepare_next_candidate(db, trigger="scheduler", now=now_utc)
        if result.get("status") != "scheduled":
            break
        prepared.append(result)
    return {"status": "prepared" if prepared else "skipped", "prepared": prepared}


def run_publish_due(db, now: datetime | None = None) -> dict[str, Any]:
    """Publish approved due posts in direct mode; poll inflight posts waiting for TikTok confirmation."""
    settings = get_agent_settings(db)
    now_utc = ensure_utc(now or utcnow())
    touch_worker_heartbeat(db, "publish_tick")
    due = (
        db.query(ScheduledPost)
        .filter(ScheduledPost.status == "approved", ScheduledPost.scheduled_for <= now_utc)
        .order_by(ScheduledPost.scheduled_for.asc())
        .limit(10)
        .all()
    )
    results: list[dict[str, Any]] = []
    manual_waiting = 0
    if settings.publishing_mode == "direct":
        for post in due:
            try:
                result = publish_approved_post(db, post)
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                result = {"status": "error", "reason": str(exc)[:300]}
                log_error(db, "publish", "publish_worker_error", str(exc)[:500], entity_type="scheduled_post", entity_id=post.id, commit=True)
            results.append({"post_id": str(post.id), **result})
    else:
        manual_waiting = len(due)

    inflight = db.query(ScheduledPost).filter(ScheduledPost.status == "publishing").limit(10).all()
    polls: list[dict[str, Any]] = []
    for post in inflight:
        try:
            res = poll_inflight_post(db, post)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            res = {"status": "error", "reason": str(exc)[:300]}
        polls.append({"post_id": str(post.id), **res})
    return {"published": results, "polls": polls, "manual_waiting": manual_waiting}


def _next_discovery_surahs(db, settings) -> tuple[list[int], int]:
    state = get_setting_value(db, "discovery_rotation", {"index": 0})
    surahs = settings.discovery_surahs
    index = int(state.get("index", 0)) % len(surahs)
    count = min(2, len(surahs))
    chosen = [surahs[(index + i) % len(surahs)] for i in range(count)]
    return chosen, (index + count) % len(surahs)


def run_discovery_cycle(db, now: datetime | None = None) -> dict[str, Any]:
    settings = get_agent_settings(db)
    if not settings.discovery_enabled:
        return {"status": "disabled"}
    chosen, next_index = _next_discovery_surahs(db, settings)
    result = run_discovery(db, chosen, None, trigger="scheduler")
    set_setting_value(db, "discovery_rotation", {"index": next_index, "updated_at": utcnow().isoformat()}, commit=True)
    return {"status": "completed", "surahs": chosen, **result}


def daily_report_job() -> None:
    db = SessionLocal()
    try:
        settings = get_agent_settings(db)
        report = AIAgent().daily_report(db, settings)
        log_action(db, "agent", "daily_report", report["summary"], details=report, commit=True)
    finally:
        db.close()


def _job_wrapper(name: str, fn) -> None:
    db = SessionLocal()
    try:
        fn(db)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Scheduled job %s failed", name)
        try:
            db.rollback()
            log_error(db, "scheduler", "job_failed", f"فشلت مهمة {name}: {str(exc)[:400]}", details={"job": name}, commit=True)
        except Exception:  # noqa: BLE001
            logger.exception("Could not persist scheduler error")
    finally:
        db.close()


def _prepare_job() -> None:
    _job_wrapper("prepare", lambda db: ensure_daily_preparation(db))


def _publish_job() -> None:
    _job_wrapper("publish", lambda db: run_publish_due(db))


def _discovery_job() -> None:
    _job_wrapper("discovery", lambda db: run_discovery_cycle(db))


def create_scheduler() -> BackgroundScheduler:
    cfg = get_config()
    scheduler = BackgroundScheduler(timezone=RIYADH)
    scheduler.add_job(_publish_job, IntervalTrigger(seconds=cfg.worker_publish_interval_seconds), id="publish_due", max_instances=1, coalesce=True, replace_existing=True)
    scheduler.add_job(_prepare_job, IntervalTrigger(minutes=2), id="prepare_daily", max_instances=1, coalesce=True, replace_existing=True)
    scheduler.add_job(_discovery_job, IntervalTrigger(minutes=cfg.worker_discovery_interval_minutes), id="discovery_cycle", max_instances=1, coalesce=True, replace_existing=True)
    scheduler.add_job(daily_report_job, CronTrigger(hour=23, minute=50, timezone=RIYADH), id="daily_report", max_instances=1, coalesce=True, replace_existing=True)
    return scheduler
