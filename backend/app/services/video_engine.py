"""Video Processing Engine: validated downloads, Arabic overlays, FFmpeg H.264 output."""
from __future__ import annotations

import json
import math
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from PIL import Image, ImageDraw, ImageFont, features

from ..config import BACKEND_DIR, get_config
from ..schemas import AgentSettings
from .backgrounds import ensure_background

try:  # optional fallback when Pillow was built without Raqm (HarfBuzz)
    import arabic_reshaper
    from bidi.algorithm import get_display
except Exception:  # pragma: no cover
    arabic_reshaper = None
    get_display = None

W, H = 1080, 1920
FPS = 30
FONT_REGULAR = BACKEND_DIR / "assets" / "fonts" / "Amiri-Regular.ttf"
FONT_BOLD = BACKEND_DIR / "assets" / "fonts" / "Amiri-Bold.ttf"
HAS_RAQM = bool(features.check("raqm"))


class MediaValidationError(RuntimeError):
    pass


class ProcessingError(RuntimeError):
    pass


def _shape(text: str) -> str:
    if HAS_RAQM or arabic_reshaper is None or get_display is None:
        return text
    return get_display(arabic_reshaper.reshape(text))


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), size=size)


def _text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> float:
    if HAS_RAQM:
        return draw.textlength(text, font=font, direction="rtl", language="ar")
    return draw.textlength(_shape(text), font=font)


def _draw_centered(
    draw: ImageDraw.ImageDraw,
    cx: float,
    y: float,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
) -> None:
    if HAS_RAQM:
        draw.text((cx, y), text, font=font, fill=fill, anchor="ma", direction="rtl", language="ar")
    else:
        draw.text((cx, y), _shape(text), font=font, fill=fill, anchor="ma")


def _wrap_arabic(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current: list[str] = []
    for word in words:
        trial = " ".join(current + [word])
        if _text_width(draw, trial, font) <= max_width or not current:
            current.append(word)
        else:
            lines.append(" ".join(current))
            current = [word]
    if current:
        lines.append(" ".join(current))
    return lines


def render_overlay(
    surah_name: str,
    reciter_name: str,
    ayah_text: str,
    ayah_from: int,
    ayah_to: int,
    surah_number: int,
    *,
    show_ayah_text: bool = True,
) -> Image.Image:
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    gold = (230, 199, 139, 255)
    ivory = (255, 250, 238, 255)
    soft = (225, 219, 204, 245)

    title = f"سورة {surah_name.lstrip('سورة ').strip()}"
    title_font = _font(70, bold=True)
    # Title panel
    draw.rounded_rectangle((250, 126, W - 250, 236), radius=54, fill=(7, 22, 20, 175), outline=(*gold[:3], 150), width=2)
    _draw_centered(draw, W / 2, 139, title, title_font, gold)
    _draw_centered(draw, W / 2, 284, f"بصوت القارئ {reciter_name}", _font(46), ivory)
    range_label = f"الآيات {ayah_from}–{ayah_to}" if ayah_to != ayah_from else f"الآية {ayah_from}"
    _draw_centered(draw, W / 2, 350, f"{range_label} • {surah_number}", _font(27, bold=True), soft)

    if show_ayah_text and ayah_text.strip():
        box = (96, 472, W - 96, 1448)
        draw.rounded_rectangle(box, radius=40, fill=(3, 15, 15, 154), outline=(230, 199, 139, 92), width=2)
        max_width = box[2] - box[0] - 130
        max_height = box[3] - box[1] - 100
        chosen_font = None
        chosen_lines: list[str] = []
        for size in (66, 62, 58, 54, 50, 46, 42, 38, 34):
            font = _font(size, bold=False)
            lines = _wrap_arabic(draw, ayah_text, font, max_width)
            line_height = int(size * 1.72)
            if len(lines) * line_height <= max_height:
                chosen_font, chosen_lines = font, lines
                break
        if chosen_font is None:
            chosen_font = _font(34)
            chosen_lines = _wrap_arabic(draw, ayah_text, chosen_font, max_width)[:12]
        line_height = int(chosen_font.size * 1.72)
        total_height = len(chosen_lines) * line_height
        y = box[1] + (box[3] - box[1] - total_height) // 2 + 8
        for line in chosen_lines:
            _draw_centered(draw, W / 2, y, line, chosen_font, ivory)
            y += line_height

    _draw_centered(draw, W / 2, 1550, "تلاوة خاشعة • تدبّر", _font(34, bold=True), gold)
    return overlay


def download_audio(urls: list[str], workdir: Path) -> list[Path]:
    cfg = get_config()
    host_ok = cfg.media_hosts
    max_bytes = cfg.max_audio_file_mb * 1024 * 1024
    workdir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for idx, url in enumerate(urls):
        parsed = urlparse(url)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() not in host_ok:
            raise ProcessingError("رابط الصوت ليس من مصدر مسموح به")
        path = workdir / f"ayah-{idx:03d}-{uuid.uuid4().hex[:8]}.mp3"
        try:
            with httpx.stream(
                "GET", url, timeout=cfg.download_timeout_seconds, follow_redirects=False,
                headers={"User-Agent": "QuranTikTokAgent/1.0"},
            ) as response:
                if response.status_code != 200:
                    raise ProcessingError(f"فشل تنزيل الآية {idx + 1}: الحالة {response.status_code}")
                ctype = (response.headers.get("content-type") or "").lower()
                if ctype and not (ctype.startswith("audio/") or "octet-stream" in ctype):
                    raise ProcessingError("نوع ملف الصوت القادم من المصدر غير مدعوم")
                total = 0
                with path.open("wb") as handle:
                    for chunk in response.iter_bytes(65536):
                        total += len(chunk)
                        if total > max_bytes:
                            raise ProcessingError("حجم ملف الصوت يتجاوز الحد المسموح")
                        handle.write(chunk)
        except httpx.HTTPError as exc:
            raise ProcessingError(f"تعذر تنزيل الآية {idx + 1}: {type(exc).__name__}") from exc
        if not path.exists() or path.stat().st_size < 1024:
            raise ProcessingError("ملف الصوت الذي تم تنزيله فارغ أو تالف")
        paths.append(path)
    return paths


def _run(cmd: list[str], timeout: int = 180) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProcessingError(f"فشل تشغيل أداة الوسائط: {type(exc).__name__}") from exc


def probe_media(path: Path) -> dict[str, Any]:
    cfg = get_config()
    result = _run(
        [cfg.ffprobe_bin, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        timeout=60,
    )
    if result.returncode != 0:
        raise MediaValidationError("تعذر قراءة بيانات الملف الناتج")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise MediaValidationError("بيانات الملف الناتج غير صالحة") from exc
    return data


def validate_video_file(
    path: Path,
    *,
    min_duration: float = 15.0,
    max_duration: float = 30.0,
    width: int = 1080,
    height: int = 1920,
    require_codecs: bool = True,
) -> dict[str, Any]:
    if not path.exists() or path.stat().st_size < 10_000:
        raise MediaValidationError("الملف الناتج مفقود أو صغير جدًا")
    data = probe_media(path)
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video:
        raise MediaValidationError("الملف الناتج لا يحتوي على مسار فيديو")
    if not audio:
        raise MediaValidationError("الملف الناتج لا يحتوي على مسار صوت")
    try:
        duration = float(fmt.get("duration") or video.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration < min_duration - 0.05 or duration > max_duration + 0.05:
        raise MediaValidationError(f"مدة الفيديو {duration:.2f} ثانية خارج النطاق {min_duration:g}-{max_duration:g} ثانية")
    if int(video.get("width") or 0) != width or int(video.get("height") or 0) != height:
        raise MediaValidationError("أبعاد الفيديو لا تطابق 1080×1920")
    if require_codecs:
        if video.get("codec_name") != "h264":
            raise MediaValidationError("ترميز الفيديو ليس H.264")
        if audio.get("codec_name") != "aac":
            raise MediaValidationError("ترميز الصوت ليس AAC")
        if video.get("pix_fmt") not in ("yuv420p", "yuvj420p"):
            raise MediaValidationError("صيغة ألوان الفيديو غير متوافقة")
        if "mp4" not in str(fmt.get("format_name", "")):
            raise MediaValidationError("صيغة الحاوية ليست MP4")
    decode = _run([get_config().ffmpeg_bin, "-v", "error", "-i", str(path), "-f", "null", "-"], timeout=120)
    if decode.returncode != 0 or (decode.stderr or "").strip():
        raise MediaValidationError("فشل فك ترميز الفيديو الناتج؛ الملف تالف")
    video_bitrate = _to_int(video.get("bit_rate"))
    audio_bitrate = _to_int(audio.get("bit_rate"))
    quality = 100.0
    if audio_bitrate and audio_bitrate < 160_000:
        quality -= 10.0
    if duration < 15 or duration > 30:
        quality -= 30.0
    return {
        "duration_seconds": round(duration, 3),
        "width": int(video.get("width")),
        "height": int(video.get("height")),
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name"),
        "pix_fmt": video.get("pix_fmt"),
        "fps": video.get("r_frame_rate"),
        "video_bitrate": video_bitrate or _to_int(fmt.get("bit_rate")),
        "audio_bitrate": audio_bitrate,
        "sample_rate": _to_int(audio.get("sample_rate")),
        "channels": audio.get("channels"),
        "file_size_bytes": path.stat().st_size,
        "format_name": fmt.get("format_name"),
        "quality_score": max(0.0, quality),
    }


def _to_int(value: Any) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _validate_background(path: Path) -> None:
    try:
        with Image.open(path) as img:
            img.verify()
    except Exception as exc:  # noqa: BLE001
        raise ProcessingError("ملف الخلفية ليس صورة صالحة") from exc


def _render_video(
    bg_path: Path,
    overlay_path: Path,
    audio_wav: Path,
    output_path: Path,
    duration: float,
    crf: int,
) -> None:
    cfg = get_config()
    frames = max(1, int(math.ceil(duration * FPS)))
    fade_out_start = max(0.0, duration - 0.35)
    filter_complex = (
        "[0:v]scale=1188:2112:flags=lanczos,"
        f"zoompan=z='min(zoom+0.00035,1.045)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={frames}:s={W}x{H}:fps={FPS},setsar=1[bg];"
        "[bg][1:v]overlay=0:0:format=auto,"
        f"fade=t=in:st=0:d=0.45,fade=t=out:st={fade_out_start:.3f}:d=0.35,format=yuv420p[v]"
    )
    cmd = [
        cfg.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(bg_path),
        "-i", str(overlay_path),
        "-i", str(audio_wav),
        "-filter_complex", filter_complex,
        "-map", "[v]", "-map", "2:a:0",
        "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
        "-profile:v", "high", "-level:v", "4.1", "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", "-shortest", str(output_path),
    ]
    result = _run(cmd, timeout=240)
    if result.returncode != 0:
        raise ProcessingError("فشل ترميز الفيديو: " + (result.stderr or "")[-350:])


def assemble_clip(
    audio_paths: list[Path],
    *,
    surah_name: str,
    reciter_name: str,
    ayah_text: str,
    ayah_from: int,
    ayah_to: int,
    surah_number: int,
    settings: AgentSettings,
    workdir: Path,
    background_file: Path | None = None,
) -> tuple[Path, Path, dict[str, Any]]:
    """Assemble a vertical MP4 from complete ayah audio files. Returns (video, thumb, metadata)."""
    cfg = get_config()
    if not audio_paths:
        raise ProcessingError("لا توجد ملفات صوتية للمعالجة")
    workdir.mkdir(parents=True, exist_ok=True)
    concat_list = workdir / "concat.txt"
    concat_list.write_text(
        "\n".join("file '" + str(Path(p).resolve()).replace("'", "'\\''") + "'" for p in audio_paths),
        encoding="utf-8",
    )
    audio_wav = workdir / "audio.wav"
    concat = _run(
        [
            cfg.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", str(audio_wav),
        ],
        timeout=120,
    )
    if concat.returncode != 0 or not audio_wav.exists():
        raise ProcessingError("فشل دمج ملفات الآيات الصوتية")
    wav_meta = probe_media(audio_wav)
    duration = float((wav_meta.get("format") or {}).get("duration") or 0)
    if duration < 15.0 or duration > 30.0:
        raise MediaValidationError(f"مدة الصوت الناتج {duration:.2f} ثانية خارج النطاق 15-30 ثانية")
    if duration < settings.min_duration - 0.05 or duration > settings.max_duration + 0.05:
        raise MediaValidationError("مدة الصوت الناتج خارج إعدادات الوكيل")

    if background_file is not None:
        _validate_background(background_file)
        bg_path = background_file
    else:
        bg_path = ensure_background(settings.background_style)
    overlay = render_overlay(
        surah_name, reciter_name, ayah_text, ayah_from, ayah_to, surah_number,
        show_ayah_text=settings.show_ayah_text,
    )
    overlay_path = workdir / "overlay.png"
    overlay.save(overlay_path, "PNG")

    output_path = workdir / f"video-{uuid.uuid4().hex[:10]}.mp4"
    crf = {"high": 18, "medium": 21, "low": 24}[settings.video_quality]
    _render_video(bg_path, overlay_path, audio_wav, output_path, duration, crf)
    meta = validate_video_file(
        output_path, min_duration=15.0, max_duration=30.0, width=1080, height=1920
    )
    if meta["duration_seconds"] < settings.min_duration - 0.05 or meta["duration_seconds"] > settings.max_duration + 0.05:
        raise MediaValidationError("مدة الفيديو النهائي خارج إعدادات الوكيل")

    thumb_path = workdir / f"thumb-{uuid.uuid4().hex[:10]}.jpg"
    thumb = _run(
        [cfg.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-ss", "1", "-i", str(output_path),
         "-frames:v", "1", "-vf", "scale=540:960", "-q:v", "3", str(thumb_path)],
        timeout=60,
    )
    if thumb.returncode != 0 or not thumb_path.exists():
        raise ProcessingError("فشل إنشاء الصورة المصغرة")
    meta["source_audio_duration"] = round(duration, 3)
    return output_path, thumb_path, meta
