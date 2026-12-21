#!/usr/bin/env python3
"""Generate the VidGrab app icon, adaptive icon, monochrome icon and splash mark.

Usage: python3 scripts/generate-assets.py
Requires Pillow (pip install pillow).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets" / "images"
SIZE = 1024
SCALE = 2  # draw at 2x and downsample for smooth edges

BRAND_START = (68, 78, 231)    # #444CE7
BRAND_END = (124, 58, 237)     # #7C3AED
WHITE = (255, 255, 255, 255)


def gradient_background(size: int) -> Image.Image:
    small = 256
    img = Image.new("RGB", (small, small))
    pixels = img.load()
    for y in range(small):
        for x in range(small):
            t = (x + y) / (2 * (small - 1))
            pixels[x, y] = (
                int(BRAND_START[0] + (BRAND_END[0] - BRAND_START[0]) * t),
                int(BRAND_START[1] + (BRAND_END[1] - BRAND_START[1]) * t),
                int(BRAND_START[2] + (BRAND_END[2] - BRAND_START[2]) * t),
            )
    return img.resize((size, size), Image.Resampling.BICUBIC).convert("RGBA")


def draw_mark(size: int, scale: float, color: tuple[int, int, int, int]) -> Image.Image:
    """White download arrow + tray, centered, scaled around the canvas center."""
    canvas = size * SCALE
    layer = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    def pt(x: float, y: float) -> tuple[float, float]:
        # Coordinates are authored on a 1024 grid, centered at (512, 512).
        cx, cy = 512.0, 512.0
        return (
            (cx + (x - cx) * scale) * SCALE,
            (cy + (y - cy) * scale) * SCALE,
        )

    def box(x0: float, y0: float, x1: float, y1: float) -> list[float]:
        a = pt(x0, y0)
        b = pt(x1, y1)
        return [a[0], a[1], b[0], b[1]]

    # Arrow shaft
    draw.rounded_rectangle(box(452, 176, 572, 540), radius=34 * SCALE * scale, fill=color)
    # Arrow head
    draw.polygon([pt(326, 512), pt(698, 512), pt(512, 716)], fill=color)
    # Tray
    tray_width = int(62 * SCALE * scale)
    draw.line(
        [pt(276, 706), pt(276, 762), pt(302, 806), pt(356, 830), pt(668, 830), pt(722, 806), pt(748, 762), pt(748, 706)],
        fill=color,
        width=tray_width,
        joint="curve",
    )
    # Round the tray end caps
    r = tray_width / 2
    for x, y in ((276, 706), (748, 706)):
        px, py = pt(x, y)
        draw.ellipse([px - r, py - r, px + r, py + r], fill=color)

    return layer.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Full app icon (iOS / fallback / favicon)
    icon = gradient_background(SIZE)
    icon.alpha_composite(draw_mark(SIZE, 0.92, WHITE))
    icon.convert("RGB").save(OUT_DIR / "icon.png", optimize=True)

    # Android adaptive icon foreground: transparent, mark inside the 66% safe zone
    foreground = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    foreground.alpha_composite(draw_mark(SIZE, 0.62, WHITE))
    foreground.save(OUT_DIR / "adaptive-icon.png", optimize=True)
    foreground.save(OUT_DIR / "adaptive-icon-monochrome.png", optimize=True)

    # Splash mark (white on transparent; background comes from app config)
    splash = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    splash.alpha_composite(draw_mark(SIZE, 1.0, WHITE))
    splash.save(OUT_DIR / "splash-icon.png", optimize=True)

    print(f"Generated icons in {OUT_DIR}")


if __name__ == "__main__":
    main()
