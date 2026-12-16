"""Generate the prologue narration with the ElevenLabs text-to-speech API.

Usage:
    uv run python scripts/generate_narration.py              # every clip not yet generated
    uv run python scripts/generate_narration.py intro_03     # only the named clips
    uv run python scripts/generate_narration.py --force      # regenerate everything
    uv run python scripts/generate_narration.py --list       # show the clips and the voice

The text and voice live in web/audio/narration/script.json, which the page also reads, so the
captions and the audio cannot drift apart. The API key is read from the
ELEVENLABS_TEXT_TO_SPEECH_TOKEN environment variable. Output goes to
web/audio/narration/<clip>.mp3. Existing files are skipped unless --force is given, because each
generation costs credits. See docs/intro-narration.md for doing the same by hand. Uses only the
standard library.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "audio" / "narration"
SCRIPT = OUT / "script.json"
URL = "https://api.elevenlabs.io/v1/text-to-speech"
MODEL = "eleven_multilingual_v2"
OUTPUT_FORMAT = "mp3_44100_128"  # the narration is heard on its own, so a little more than the barks
TOKEN_VAR = "ELEVENLABS_TEXT_TO_SPEECH_TOKEN"


def load_script() -> tuple[dict, dict[str, str]]:
    """(voice settings, clip -> text), in script order."""
    data = json.loads(SCRIPT.read_text())
    return data["voice"], {line["clip"]: line["text"] for line in data["lines"]}


def generate(clip: str, text: str, voice: dict, key: str) -> bytes:
    body = json.dumps(
        {
            "text": text,
            "model_id": MODEL,
            "voice_settings": {
                "stability": voice.get("stability", 0.6),
                "similarity_boost": voice.get("similarity_boost", 0.75),
                "style": voice.get("style", 0.2),
            },
        }
    )
    req = urllib.request.Request(
        f"{URL}/{voice['id']}?output_format={OUTPUT_FORMAT}",
        data=body.encode(),
        headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            audio: bytes = resp.read()
            return audio
    except urllib.error.HTTPError as err:
        detail = err.read().decode(errors="replace")[:300]
        raise RuntimeError(f"{clip}: HTTP {err.code}: {detail}") from err


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("names", nargs="*", help="clips to generate (default: all)")
    parser.add_argument("--force", action="store_true", help="overwrite existing files")
    parser.add_argument("--list", action="store_true", help="list the clips and exit")
    args = parser.parse_args()

    voice, clips = load_script()
    if args.list:
        print(f"voice {voice.get('name', voice['id'])} ({voice['id']})")
        for clip, text in clips.items():
            print(f"{clip}  {text}")
        return 0

    unknown = [n for n in args.names if n not in clips]
    if unknown:
        print(f"Unknown clips: {', '.join(unknown)} (see --list)", file=sys.stderr)
        return 2
    key = os.environ.get(TOKEN_VAR)
    if not key:
        print(f"Set {TOKEN_VAR} to your ElevenLabs API key.", file=sys.stderr)
        return 2

    failures = 0
    for clip in args.names or list(clips):
        dest = OUT / f"{clip}.mp3"
        if dest.exists() and not args.force:
            print(f"skip   {clip} (exists)")
            continue
        try:
            dest.write_bytes(generate(clip, clips[clip], voice, key))
        except (RuntimeError, urllib.error.URLError, TimeoutError) as err:
            failures += 1
            print(f"FAIL   {err}", file=sys.stderr)
            continue
        print(f"wrote  {dest.relative_to(ROOT)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
