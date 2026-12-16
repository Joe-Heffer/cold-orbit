"""Paint the campaign's parallax scenes with Nano Banana (the Gemini image API).

Usage:
    uv run --group art python scripts/generate_scenes.py                  # every scene not yet painted
    uv run --group art python scripts/generate_scenes.py station.tycho    # one scene
    uv run --group art python scripts/generate_scenes.py station.         # every id with that prefix
    uv run --group art python scripts/generate_scenes.py --force battle   # repaint
    uv run --group art python scripts/generate_scenes.py --layers-only X  # re-cut layers from the kept reference
    uv run --group art python scripts/generate_scenes.py --list           # ids and painted state
    uv run --group art python scripts/generate_scenes.py --dry-run X      # print the prompts, call nothing

The catalogue is art/scenes/scenes.toml (docs/scenes-and-lore.md). For each scene the script
paints the whole `reference` picture first, then sends it back once per layer: the backdrop
layer is repainted with everything in front of it removed, and every other layer is asked for
alone on flat green, which is keyed to transparency here. Layers are written to
web/scenes/<id>/<n>-<name>.webp; the reference is kept in art/scenes/out/<id>/ (not committed)
so layers can be re-cut without paying for it again. Run scripts/build_web.py afterwards so the
page lists the new layers.

The API key is read from GEMINI_API_KEY. The model is GEMINI_IMAGE_MODEL or --model (default
below). Existing scenes are skipped unless --force is given, because each image costs credits.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image  # the art dependency group; imported where it is used

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = ROOT / "art" / "scenes" / "scenes.toml"
OUT = ROOT / "web" / "scenes"
KEEP = ROOT / "art" / "scenes" / "out"
TOKEN_VAR = "GEMINI_API_KEY"
MODEL_VAR = "GEMINI_IMAGE_MODEL"
DEFAULT_MODEL = "gemini-3-pro-image-preview"  # set GEMINI_IMAGE_MODEL to the Nano Banana release to use
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
WEBP_QUALITY = 78

KEY_COLOUR = "#00FF00"
BACKDROP_PROMPT = (
    "Repaint this exact picture showing only {what}. Remove every structure, ship, object and "
    "foreground element in front of it and fill the space they covered so the backdrop continues "
    "naturally. Keep the same composition, lighting, palette and painting style. No text."
)
LAYER_PROMPT = (
    "From this exact picture, keep only {what}, in exactly the same position, size, lighting and "
    "style. Replace everything else, including the sky and background, with a perfectly flat, "
    "uniform pure green ({key}). No shadows or glow on the green, no gradients, no text."
)


# ---- catalogue ----------------------------------------------------------------------------------
def load_catalogue(path: Path = CATALOGUE) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def layer_file(index: int, name: str) -> str:
    return f"{index}-{name}.webp"


def painted(sid: str, scene: dict) -> bool:
    return all((OUT / sid / layer_file(i, ly["name"])).exists() for i, ly in enumerate(scene["layers"]))


def reference_prompt(style: dict, scene: dict) -> str:
    return f"{style['preamble']}\n\nScene: {scene['reference']}"


def layer_prompt(index: int, layer: dict) -> str:
    template = BACKDROP_PROMPT if index == 0 else LAYER_PROMPT
    return template.format(what=layer["prompt"], key=KEY_COLOUR)


# ---- chroma key (pure Python on RGBA bytes, so it can be tested without Pillow) ------------------
def key_rgba(data: bytes, lo: int = 40, hi: int = 110) -> bytes:
    """Turn green-screen pixels transparent. Greenness is how far green exceeds the larger of
    red and blue: below `lo` a pixel is kept, above `hi` it is cut, and in between it fades.
    Green spill on kept pixels is pulled down to the red/blue level."""
    out = bytearray(data)
    span = hi - lo
    for i in range(0, len(out), 4):
        r, g, b, a = out[i], out[i + 1], out[i + 2], out[i + 3]
        m = max(b, r)
        green = g - m
        if green <= lo:
            if green > 0:
                out[i + 1] = m + green // 3
            continue
        if green >= hi:
            out[i + 3] = 0
            continue
        keep = (hi - green) / span
        out[i + 1] = m
        out[i + 3] = int(a * keep)
    return bytes(out)


# ---- API -------------------------------------------------------------------------------------------
def call(prompt: str, key: str, model: str, aspect: str, image: bytes | None = None) -> bytes:
    parts: list[dict] = [{"text": prompt}]
    if image is not None:
        parts.append({"inline_data": {"mime_type": "image/png", "data": base64.b64encode(image).decode()}})
    body = {
        "contents": [{"parts": parts}],
        "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect}},
    }
    req = urllib.request.Request(
        URL.format(model=model),
        data=json.dumps(body).encode(),
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            reply = json.load(resp)
    except urllib.error.HTTPError as err:
        detail = err.read().decode(errors="replace")[:400]
        raise RuntimeError(f"HTTP {err.code}: {detail}") from err
    for cand in reply.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            blob = part.get("inlineData") or part.get("inline_data")
            if blob and blob.get("data"):
                return base64.b64decode(blob["data"])
    raise RuntimeError(f"no image in the reply: {json.dumps(reply)[:400]}")


# ---- images ----------------------------------------------------------------------------------------
def fit(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Scale to cover `size` and crop the middle."""
    from PIL import Image

    w, h = size
    k = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def write_layer(png: bytes, dest: Path, size: tuple[int, int], keyed: bool) -> int:
    from PIL import Image

    img = fit(Image.open(io.BytesIO(png)).convert("RGBA"), size)
    if keyed:
        img = Image.frombytes("RGBA", img.size, key_rgba(img.tobytes()))
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, "WEBP", quality=WEBP_QUALITY, method=6)
    return dest.stat().st_size


def paint(sid: str, scene: dict, style: dict, key: str, model: str, layers_only: bool) -> None:
    size = tuple(style["size"])
    ref_path = KEEP / sid / "reference.png"
    if layers_only and ref_path.exists():
        ref = ref_path.read_bytes()
    else:
        print(f"  {sid}: reference")
        ref = call(reference_prompt(style, scene), key, model, style["aspect"])
        ref_path.parent.mkdir(parents=True, exist_ok=True)
        ref_path.write_bytes(ref)
    for old in (OUT / sid).glob("*.webp"):
        old.unlink()
    for i, layer in enumerate(scene["layers"]):
        print(f"  {sid}: layer {i} {layer['name']}")
        png = call(layer_prompt(i, layer), key, model, style["aspect"], image=ref)
        (KEEP / sid / f"{i}-{layer['name']}.png").write_bytes(png)
        n = write_layer(png, OUT / sid / layer_file(i, layer["name"]), size, keyed=i > 0)
        print(f"    {n // 1024} KB")
        time.sleep(1)


def select(ids: list[str], names: list[str]) -> list[str]:
    if not names:
        return ids
    return [i for i in ids if any(i == n or (n.endswith(".") and i.startswith(n)) for n in names)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("names", nargs="*", help="scene ids, or prefixes ending in '.' (default: all)")
    parser.add_argument("--force", action="store_true", help="repaint scenes that already exist")
    parser.add_argument("--layers-only", action="store_true", help="re-cut layers from the kept reference")
    parser.add_argument("--list", action="store_true", help="list scenes and exit")
    parser.add_argument("--dry-run", action="store_true", help="print the prompts and exit")
    parser.add_argument("--model", default=os.environ.get(MODEL_VAR, DEFAULT_MODEL))
    args = parser.parse_args()

    cat = load_catalogue()
    style, scenes = cat["style"], cat["scenes"]
    chosen = select(list(scenes), args.names)
    if args.names and not chosen:
        print(f"No scene matches {', '.join(args.names)} (see --list)", file=sys.stderr)
        return 2

    if args.list:
        for sid in chosen:
            mark = "painted" if painted(sid, scenes[sid]) else "-"
            print(f"{sid:28} {len(scenes[sid]['layers'])} layers  {mark}")
        return 0
    if args.dry_run:
        for sid in chosen:
            print(f"== {sid}\n[reference] {reference_prompt(style, scenes[sid])}")
            for i, layer in enumerate(scenes[sid]["layers"]):
                print(f"[{i} {layer['name']} depth {layer['depth']}] {layer_prompt(i, layer)}")
        return 0

    key = os.environ.get(TOKEN_VAR)
    if not key:
        print(f"Set {TOKEN_VAR} to a Gemini API key.", file=sys.stderr)
        return 2
    try:
        import PIL  # noqa: F401
    except ImportError:
        print("Pillow is needed: run with `uv run --group art`.", file=sys.stderr)
        return 2

    todo = [s for s in chosen if args.force or args.layers_only or not painted(s, scenes[s])]
    print(f"{len(todo)} scene(s) to paint with {args.model}")
    failed = []
    for sid in todo:
        try:
            paint(sid, scenes[sid], style, key, args.model, args.layers_only)
        except RuntimeError as err:
            print(f"  {sid}: {err}", file=sys.stderr)
            failed.append(sid)
    if failed:
        print(f"Failed: {' '.join(failed)}", file=sys.stderr)
    print("Run `uv run python scripts/build_web.py` so the page picks up the new layers.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
