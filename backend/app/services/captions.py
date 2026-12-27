from __future__ import annotations

from typing import Any

REQUIRED_HASHTAGS = ["#القرآن_الكريم", "#تلاوة_خاشعة", "#قرآن", "#تدبر"]


def build_caption(reciter_name: str, surah_name: str, source_handle: str | None = None) -> str:
    """Build the Arabic caption template.

    The original uploader is mentioned ONLY when a verified handle exists.
    """
    reciter_name = (reciter_name or "").strip()
    surah_name = (surah_name or "").strip().lstrip("سورة ").strip()
    lines = [
        f"تلاوة خاشعة من سورة {surah_name} بصوت القارئ {reciter_name}.",
        "",
        f"القارئ: {reciter_name}",
    ]
    handle = (source_handle or "").strip().lstrip("@")
    if handle and all(c.isalnum() or c in "._-" for c in handle):
        lines.append(f"مصدر التسجيل: @{handle}")
    lines.extend(["", " ".join(REQUIRED_HASHTAGS)])
    return "\n".join(lines)


def validate_caption(caption: str, reciter_name: str, surah_name: str, confirmed_handle: str | None) -> bool:
    if not caption or len(caption) > 2200:
        return False
    if reciter_name not in caption or surah_name.lstrip("سورة ") not in caption:
        return False
    if any(tag not in caption for tag in REQUIRED_HASHTAGS):
        return False
    if "@" in caption:
        handle = (confirmed_handle or "").strip().lstrip("@")
        if not handle:
            return False
        # Every @mention must be the confirmed source handle.
        for token in caption.split():
            if token.startswith("@") and token.lstrip("@").strip(".,:;") != handle:
                return False
    return True


def caption_for_video(video: Any, preferred: str | None = None) -> str:
    handle = video.source_account_handle if video.source_account_verified else None
    base = build_caption(video.reciter_name, video.surah_name, handle)
    if preferred and validate_caption(preferred, video.reciter_name, video.surah_name, handle):
        return preferred.strip()
    return base
