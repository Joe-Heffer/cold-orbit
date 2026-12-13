"""Compose web/social-card.png (1200x630), the link-preview image for social networks.

Usage: uv run --with pillow --with fonttools --with brotli python scripts/make_social_card.py
Layers the painted Tycho scene, darkens it for legibility and sets the title in Workbench.
"""

from __future__ import annotations

import io
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
SCENE = WEB / "scenes" / "station.tycho"
W, H = 1200, 630


def load_font(size: int) -> ImageFont.FreeTypeFont:
    font = TTFont(WEB / "fonts" / "Workbench.woff2")
    font.flavor = None
    buf = io.BytesIO()
    font.save(buf)
    buf.seek(0)
    return ImageFont.truetype(buf, size)


def main() -> None:
    layers = [Image.open(SCENE / f"{n}.webp").convert("RGBA") for n in ("0-sky", "1-far", "2-mid", "3-near")]
    scene = layers[0]
    for layer in layers[1:]:
        scene = Image.alpha_composite(scene, layer)
    scale = max(W / scene.width, H / scene.height)
    scene = scene.resize((round(scene.width * scale), round(scene.height * scale)), Image.LANCZOS)
    left, top = (scene.width - W) // 2, (scene.height - H) // 2
    card = scene.crop((left, top, left + W, top + H)).convert("RGBA")

    shade = Image.new("RGBA", (W, H))
    px = shade.load()
    for x in range(W):
        alpha = int(215 * max(0.0, 1 - x / (W * 0.85)) + 40)
        for y in range(H):
            px[x, y] = (7, 11, 24, min(alpha, 235))
    card = Image.alpha_composite(card, shade)

    draw = ImageDraw.Draw(card)
    draw.text((80, 190), "COLD ORBIT", font=load_font(120), fill=(238, 244, 255))
    draw.text((84, 335), "Simultaneous-turn tactics in a cold Solar System", font=load_font(36), fill=(150, 190, 235))
    draw.text((84, 520), "Free alpha playtest  ·  plays in your browser", font=load_font(28), fill=(200, 210, 230))
    card.convert("RGB").save(WEB / "social-card.png", optimize=True)


if __name__ == "__main__":
    main()
