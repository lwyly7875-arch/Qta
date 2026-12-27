"""Object storage: local filesystem for development, Supabase Storage in production."""
from __future__ import annotations

from pathlib import Path
from typing import Iterator

import httpx

from ..config import get_config


class StorageError(RuntimeError):
    pass


class Storage:
    def __init__(self) -> None:
        cfg = get_config()
        self.cfg = cfg
        use_supabase = cfg.storage_backend == "supabase" or (
            cfg.storage_backend == "auto" and bool(cfg.supabase_url and cfg.supabase_service_role_key)
        )
        self.provider = "supabase" if use_supabase else "local"
        self.root = Path(cfg.storage_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    @property
    def bucket(self) -> str:
        return self.cfg.supabase_storage_bucket

    def _object_url(self, key: str) -> str:
        return f"{self.cfg.supabase_url.rstrip('/')}/storage/v1/object/{self.bucket}/{key.lstrip('/')}"

    def _headers(self) -> dict[str, str]:
        if not self.cfg.supabase_service_role_key:
            raise StorageError("مفتاح خدمة Supabase Storage غير مهيأ")
        return {
            "Authorization": f"Bearer {self.cfg.supabase_service_role_key}",
            "apikey": self.cfg.supabase_service_role_key,
        }

    def _local_path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents and path != self.root:
            raise StorageError("مسار تخزين غير صالح")
        return path

    def save_file(self, local_path: Path, key: str, content_type: str) -> None:
        if self.provider == "local":
            target = self._local_path(key)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(local_path.read_bytes())
            return
        try:
            with local_path.open("rb") as handle:
                response = httpx.post(
                    self._object_url(key),
                    headers={**self._headers(), "Content-Type": content_type, "x-upsert": "true"},
                    content=handle.read(),
                    timeout=180,
                )
        except httpx.HTTPError as exc:
            raise StorageError("فشل رفع الملف إلى Supabase Storage") from exc
        if response.status_code not in (200, 201):
            raise StorageError(f"Supabase Storage أعاد الحالة {response.status_code}")

    def read_bytes(self, key: str) -> bytes:
        if self.provider == "local":
            path = self._local_path(key)
            if not path.exists():
                raise StorageError("الملف غير موجود")
            return path.read_bytes()
        try:
            response = httpx.get(self._object_url(key), headers=self._headers(), timeout=120)
        except httpx.HTTPError as exc:
            raise StorageError("تعذر قراءة الملف من Supabase Storage") from exc
        if response.status_code != 200:
            raise StorageError(f"Supabase Storage أعاد الحالة {response.status_code}")
        return response.content

    def stream(self, key: str, chunk_size: int = 131072) -> Iterator[bytes]:
        if self.provider == "local":
            path = self._local_path(key)
            if not path.exists():
                raise StorageError("الملف غير موجود")
            with path.open("rb") as handle:
                while chunk := handle.read(chunk_size):
                    yield chunk
            return
        try:
            response = httpx.get(self._object_url(key), headers=self._headers(), timeout=120)
        except httpx.HTTPError as exc:
            raise StorageError("تعذر قراءة الملف من Supabase Storage") from exc
        if response.status_code != 200:
            raise StorageError(f"Supabase Storage أعاد الحالة {response.status_code}")
        yield response.content

    def local_path(self, key: str) -> Path | None:
        if self.provider != "local":
            return None
        path = self._local_path(key)
        return path if path.exists() else None


def get_storage() -> Storage:
    return Storage()
