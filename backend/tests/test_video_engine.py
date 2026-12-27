import subprocess

import pytest
from PIL import Image

from app.config import get_config
from app.schemas import AgentSettings
from app.services.video_engine import (
    MediaValidationError,
    assemble_clip,
    render_overlay,
    validate_video_file,
)


def _make_tone_wav(path, seconds=20):
    cfg = get_config()
    result = subprocess.run(
        [
            cfg.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"sine=frequency=220:duration={seconds}",
            "-ac", "2", "-ar", "48000", str(path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return path


def test_overlay_is_rendered_with_arabic_text():
    overlay = render_overlay("الفاتحة", "مشاري العفاسي", "بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ", 1, 3, 1)
    assert overlay.size == (1080, 1920)
    assert overlay.mode == "RGBA"
    bbox = overlay.getbbox()
    assert bbox is not None
    alpha = overlay.getchannel("A")
    assert alpha.getextrema()[1] > 100


def test_assemble_clip_outputs_valid_vertical_video_and_rejects_bad_files(tmp_path):
    audio = _make_tone_wav(tmp_path / "tone.wav", 20)
    settings = AgentSettings(video_quality="low", show_ayah_text=True, background_style="emerald")
    out, thumb, meta = assemble_clip(
        [audio],
        surah_name="الفاتحة",
        reciter_name="مشاري العفاسي",
        ayah_text="بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ",
        ayah_from=1,
        ayah_to=1,
        surah_number=1,
        settings=settings,
        workdir=tmp_path / "work",
    )
    assert out.exists() and thumb.exists()
    assert meta["width"] == 1080 and meta["height"] == 1920
    assert meta["video_codec"] == "h264" and meta["audio_codec"] == "aac"
    assert 19.5 <= meta["duration_seconds"] <= 20.6
    assert meta["quality_score"] >= 80
    with Image.open(thumb) as img:
        assert img.size == (540, 960)

    # Every valid output must decode cleanly and pass metadata validation again.
    revalidated = validate_video_file(out, min_duration=15, max_duration=30)
    assert revalidated["pix_fmt"] == "yuv420p"

    # A corrupted file must never pass.
    corrupt = tmp_path / "corrupt.mp4"
    corrupt.write_bytes(b"not a real mp4" * 2000)
    with pytest.raises(MediaValidationError):
        validate_video_file(corrupt)

    # A file shorter than 15 seconds must be rejected.
    cfg = get_config()
    short = tmp_path / "short.mp4"
    trim = subprocess.run(
        [cfg.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-ss", "0", "-t", "10", "-i", str(out), "-c", "copy", str(short)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert trim.returncode == 0, trim.stderr
    with pytest.raises(MediaValidationError) as exc:
        validate_video_file(short, min_duration=15, max_duration=30)
    assert "مدة" in str(exc.value)


def test_duration_rules_for_audio_assembly(tmp_path):
    audio = _make_tone_wav(tmp_path / "short.wav", 10)
    settings = AgentSettings(video_quality="low")
    with pytest.raises(MediaValidationError):
        assemble_clip(
            [audio],
            surah_name="الفاتحة",
            reciter_name="مشاري العفاسي",
            ayah_text="بِسْمِ ٱللَّهِ",
            ayah_from=1,
            ayah_to=1,
            surah_number=1,
            settings=settings,
            workdir=tmp_path / "work-short",
        )
