"""Generate Windows and macOS icon assets from the DayBlock sun design."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = PROJECT_ROOT / "assets"
ICONSET_DIR = ASSET_DIR / "DayBlock.iconset"
MASTER_SIZE = 1024
BACKGROUND = "#e7e7e3"
SUN = "#111111"


def draw_rounded_line(draw: ImageDraw.ImageDraw, start: tuple[float, float], end: tuple[float, float], width: int) -> None:
    """Draw a ray with round end caps, matching the SVG source."""
    draw.line((start, end), fill=SUN, width=width)
    radius = width / 2
    for x, y in (start, end):
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=SUN)


def render_master() -> Image.Image:
    """Render a large antialiased source image for all platform sizes."""
    scale = 4
    size = MASTER_SIZE * scale
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    margin, corner = 40 * scale, 220 * scale
    draw.rounded_rectangle((margin, margin, size - margin, size - margin), radius=corner, fill=BACKGROUND)

    center = size / 2
    for index in range(12):
        angle = math.radians(index * 30 - 90)
        start = (center + 315 * scale * math.cos(angle), center + 315 * scale * math.sin(angle))
        end = (center + 400 * scale * math.cos(angle), center + 400 * scale * math.sin(angle))
        draw_rounded_line(draw, start, end, 58 * scale)

    sun_radius = 205 * scale
    draw.ellipse((center - sun_radius, center - sun_radius, center + sun_radius, center + sun_radius), fill=SUN)
    return image.resize((MASTER_SIZE, MASTER_SIZE), Image.Resampling.LANCZOS)


def save_iconset(master: Image.Image) -> None:
    ICONSET_DIR.mkdir(parents=True, exist_ok=True)
    sizes = {
        "icon_16x16.png": 16,
        "icon_16x16@2x.png": 32,
        "icon_32x32.png": 32,
        "icon_32x32@2x.png": 64,
        "icon_128x128.png": 128,
        "icon_128x128@2x.png": 256,
        "icon_256x256.png": 256,
        "icon_256x256@2x.png": 512,
        "icon_512x512.png": 512,
        "icon_512x512@2x.png": 1024,
    }
    for filename, size in sizes.items():
        master.resize((size, size), Image.Resampling.LANCZOS).save(ICONSET_DIR / filename)


def main() -> None:
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    master = render_master()
    master.save(ASSET_DIR / "dayblock-icon-1024.png")
    master.resize((256, 256), Image.Resampling.LANCZOS).save(ASSET_DIR / "dayblock-icon-256.png")
    master.save(ASSET_DIR / "DayBlock.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    save_iconset(master)
    print("Generated DayBlock icon assets in ./assets")


if __name__ == "__main__":
    main()
