from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import router
from .config import get_config
from .database import SessionLocal, init_db
from .seed import bootstrap
from .services.scheduler import create_scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("quran_agent")


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = get_config()
    init_db()
    db = SessionLocal()
    try:
        bootstrap(db)
    finally:
        db.close()
    scheduler = None
    if cfg.embedded_scheduler:
        scheduler = create_scheduler()
        scheduler.start()
        logger.info("Embedded scheduler started (local/dev mode)")
    app.state.scheduler = scheduler
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


def create_app() -> FastAPI:
    cfg = get_config()
    app = FastAPI(
        title="Quran TikTok Agent API",
        version="1.0.0",
        description="نظام إدارة محتوى تلاوات القرآن الكريم: الاكتشاف، الحقوق، المعالجة، الجدولة، والنشر الرسمي.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.include_router(router, prefix=cfg.api_prefix)

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "quran-tiktok-agent", "environment": cfg.app_env}

    return app


app = create_app()
