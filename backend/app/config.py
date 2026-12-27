from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR.parent / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Quran TikTok Agent"
    app_env: str = "development"
    api_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./quran_agent.db"
    frontend_url: str = "http://localhost:3000"
    backend_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:3000"

    jwt_secret: str = "dev-only-change-this-jwt-secret"
    jwt_expire_minutes: int = 720
    admin_email: str = "admin@quran-agent.local"
    admin_password: str = "ChangeMe123!"
    admin_name: str = "مدير الوكيل"
    seed_demo: bool = False
    embedded_scheduler: bool = True

    storage_root: str = str(BACKEND_DIR / "storage")
    storage_backend: str = "auto"  # auto | local | supabase
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "quran-videos"

    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    allowed_media_hosts: str = "cdn.islamic.network,everyayah.com,www.everyayah.com"
    discovery_timeout_seconds: int = 20
    download_timeout_seconds: int = 60
    max_audio_file_mb: int = 20

    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""
    tiktok_redirect_uri: str = "http://localhost:8000/api/v1/tiktok/oauth/callback"
    tiktok_scopes: str = "user.info.basic,video.publish"
    tiktok_enabled: bool = False
    tiktok_audit_approved: bool = False
    tiktok_default_privacy: str = "SELF_ONLY"

    token_encryption_key: str = ""
    ark_api_key: str = ""
    ark_model: str = ""
    ark_base_url: str = "https://ark.volcengine.com/api/v3/chat/completions"

    worker_discovery_interval_minutes: int = 360
    worker_publish_interval_seconds: int = 20

    @property
    def cors_origin_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]

    @property
    def media_hosts(self) -> set[str]:
        return {x.strip().lower() for x in self.allowed_media_hosts.split(",") if x.strip()}


@lru_cache
def get_config() -> Settings:
    return Settings()
