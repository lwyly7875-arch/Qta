"""Procedural, offline Islamic backgrounds (1080x1920). No external assets or logos."""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 1920
STYLES = ("emerald", "midnight", "sand", "mosque")

PALETTES = {
    "emerald": ((4, 38, 34), (5, 20, 19), (212, 175, 100)),
    "midnight": ((10, 22, 48), (5, 9, 25), (224, 190, 120)),
    "sand": ((49, 38, 26), (18, 15, 12), (216, 181, 118)),
    "mosque": ((37, 29, 66), (79, 46, 68), (238, 196, 128)),
}


def _gradient(top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", (W, H), top)
    draw = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        color = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        draw.line([(0, y), (W, y)], fill=color)
    return img


def _islamic_pattern(color: tuple[int, int, int]) -> Image.Image:
    tile = Image.new("RGBA", (180, 180), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    c = (*color, 26)
    for cx, cy in ((90, 90), (0, 0), (180, 0), (0, 180), (180, 180)):
        # Eight-pointed star (two rotated squares)
        for rot in (0, 45):
            pts = []
            for k in range(4):
                ang = math.radians(rot + k * 90)
                pts.append((cx + 48 * math.cos(ang), cy + 48 * math.sin(ang)))
            d.polygon(pts, outline=c)
        d.ellipse((cx - 14, cy - 14, cx + 14, cy + 14), outline=c, width=2)
        d.line([(cx - 60, cy), (cx + 60, cy)], fill=c, width=1)
        d.line([(cx, cy - 60), (cx, cy + 60)], fill=c, width=1)
    return tile


def _ornament(draw: ImageDraw.ImageDraw, cx: float, cy: float, color: tuple[int, int, int, int], scale: float = 1.0):
    for sign in (-1, 1):
        for i in range(4):
            r = (8 + i * 7) * scale
            x = cx + sign * (40 + i * 30) * scale
            draw.ellipse((x - r, cy - r / 2, x + r, cy + r / 2), outline=color, width=2)
        draw.line(
            [(cx + sign * 24 * scale, cy), (cx + sign * 155 * scale, cy)],
            fill=color,
            width=2,
        )
    diamond = [(cx, cy - 13 * scale), (cx + 13 * scale, cy), (cx, cy + 13 * scale), (cx - 13 * scale, cy)]
    draw.polygon(diamond, fill=color)


def _mosque_silhouette(draw: ImageDraw.ImageDraw, base_y: int, color: tuple[int, int, int, int]):
    # Minarets
    for x in (110, 970):
        draw.rectangle((x - 15, base_y - 470, x + 15, base_y + 40), fill=color)
        draw.rectangle((x - 25, base_y - 400, x + 25, base_y - 378), fill=color)
        draw.pieslice((x - 22, base_y - 535, x + 22, base_y - 470), 180, 360, fill=color)
        draw.line((x, base_y - 535, x, base_y - 570), fill=color, width=4)
    # Domes
    for cx, r, top in ((540, 190, base_y - 300), (290, 115, base_y - 170), (790, 115, base_y - 170)):
        draw.pieslice((cx - r, top, cx + r, top + 2 * r), 180, 360, fill=color)
        draw.rectangle((cx - r, top + r, cx + r, base_y + 50), fill=color)
        draw.line((cx, top, cx, top - 44), fill=color, width=5)
        draw.ellipse((cx - 7, top - 53, cx + 7, top - 39), fill=color)
    draw.rectangle((0, base_y, W, H), fill=color)


def render_background(style: str, output_path: Path | None = None) -> Path:
    if style not in PALETTES:
        style = "emerald"
    top, bottom, accent = PALETTES[style]
    img = _gradient(top, bottom)

    # Central soft glow
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W // 2 - 520, 600, W // 2 + 520, 1640), fill=(*accent, 28))
    glow = glow.filter(ImageFilter.GaussianBlur(150))
    img = Image.alpha_composite(img.convert("RGBA"), glow)

    # Islamic geometry
    pattern = _islamic_pattern(accent)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for y in range(-20, H + 20, 150):
        for x in range(-60, W + 60, 150):
            layer.alpha_composite(pattern, (x, y))
    img = Image.alpha_composite(img, layer)

    draw = ImageDraw.Draw(img)
    if style == "mosque":
        for _x, _y in ((140, 260), (300, 190), (760, 250), (900, 360), (220, 520), (880, 590)):
            draw.ellipse((_x - 3, _y - 3, _x + 3, _y + 3), fill=(245, 225, 180, 170))
        _mosque_silhouette(draw, 1660, (15, 12, 30, 235))

    gold = (*accent, 145)
    soft_gold = (*accent, 70)
    # Outer frame with pointed top arch
    draw.rounded_rectangle((58, 58, W - 58, H - 58), radius=64, outline=gold, width=3)
    draw.rounded_rectangle((82, 82, W - 82, H - 82), radius=48, outline=soft_gold, width=1)
    for cx, cy in ((58, 58), (W - 58, 58), (58, H - 58), (W - 58, H - 58)):
        draw.ellipse((cx - 15, cy - 15, cx + 15, cy + 15), fill=(*top, 255), outline=gold, width=3)
    _ornament(draw, W / 2, 406, (*accent, 150), 0.9)
    _ornament(draw, W / 2, 1515, (*accent, 135), 0.8)

    output_path = output_path or (Path(__file__).resolve().parents[2] / "assets" / "backgrounds" / f"{style}.png")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(output_path, "PNG", optimize=True)
    return output_path


def ensure_background(style: str) -> Path:
    path = Path(__file__).resolve().parents[2] / "assets" / "backgrounds" / f"{style}.png"
    if not path.exists():
        render_background(style, path)
    return path


def render_all_backgrounds() -> list[Path]:
    return [render_background(style) for style in STYLES]
