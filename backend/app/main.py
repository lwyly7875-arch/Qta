from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import Response

from .api.routes import router
from .config import get_config
from .database import SessionLocal, init_db
from .seed import bootstrap
from .services.scheduler import create_scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("quran_agent")

# TikTok developer portal domain/URL-prefix verification signature files.
# Served for any GET path whose basename looks like tiktok<token>.txt so the
# verification succeeds regardless of the URL prefix / token the user registers.
import re as _re
_TIKTOK_VERIFY_RE = _re.compile(r"tiktok([A-Za-z0-9]+)\.txt")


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

    @app.middleware("http")
    async def tiktok_site_verification(request, call_next):
        if request.method in ("GET", "HEAD"):
            m = _TIKTOK_VERIFY_RE.search(request.url.path)
            if m:
                token = m.group(1)
                body = f"tiktok-developers-site-verification={token}" if request.method == "GET" else ""
                resp = Response(content=body, media_type="text/plain")
                resp.headers["Content-Length"] = str(len(f"tiktok-developers-site-verification={token}"))
                return resp
        return await call_next(request)

    app.include_router(router, prefix=cfg.api_prefix)

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "quran-tiktok-agent", "environment": cfg.app_env}

    return app


app = create_app()
