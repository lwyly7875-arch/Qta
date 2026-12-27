"""Dedicated always-on worker entrypoint: python -m app.worker"""
from __future__ import annotations

import logging
import signal
import threading

from .database import init_db
from .seed import bootstrap
from .services.app_settings import touch_worker_heartbeat
from .services.scheduler import create_scheduler, run_discovery_cycle, run_publish_due

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("quran_agent.worker")


def main() -> None:
    init_db()
    from .database import SessionLocal

    db = SessionLocal()
    try:
        bootstrap(db)
        touch_worker_heartbeat(db, "worker_started")
    finally:
        db.close()

    scheduler = create_scheduler()
    stop_event = threading.Event()

    def _handle_stop(signum, _frame):
        logger.info("Received signal %s, stopping worker", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)
    scheduler.start()
    logger.info("Quran TikTok Agent worker started (Asia/Riyadh scheduler)")

    # Startup catch-up for missed preparation or publishing windows.
    for job in (run_publish_due,):
        try:
            db = SessionLocal()
            try:
                job(db)
            finally:
                db.close()
        except Exception:  # noqa: BLE001
            logger.exception("Startup catch-up failed")

    while not stop_event.wait(1.0):
        pass
    scheduler.shutdown(wait=False)
    logger.info("Worker stopped")


if __name__ == "__main__":
    main()
