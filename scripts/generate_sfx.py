"""Generate game sound effects with the ElevenLabs sound-effects API.

Usage:
    uv run python scripts/generate_sfx.py                 # every effect not yet generated
    uv run python scripts/generate_sfx.py shot detonated  # only the named effects
    uv run python scripts/generate_sfx.py --force         # regenerate everything
    uv run python scripts/generate_sfx.py --list          # show effect names and prompts

The API key is read from the ELEVENLABS_SOUND_EFFECTS_TOKEN environment variable. Output goes to
web/audio/sfx/<name>.mp3. Effect names follow event kinds (engine/events.py) where one fits, so
the page can map events to sounds directly. Existing files are skipped unless --force is given,
because each generation costs credits. Uses only the standard library.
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
OUT = ROOT / "web" / "audio" / "sfx"
URL = "https://api.elevenlabs.io/v1/sound-generation"
OUTPUT_FORMAT = "mp3_44100_64"
TOKEN_VAR = "ELEVENLABS_SOUND_EFFECTS_TOKEN"

# name -> (prompt, duration in seconds)
EFFECTS: dict[str, tuple[str, float]] = {
    "shot": ("Single sharp sci-fi pistol shot in a metal corridor, short echo", 1.0),
    "overwatch_fired": ("Rifle crack from a covering position, dry and punchy, brief ring-out", 1.2),
    "detonated": ("Compact grenade explosion in a steel space station corridor, debris rattle", 2.0),
    "hit": ("Bullet impact on a body armour vest, dull thud", 0.6),
    "killed": ("Heavy body falling to a metal floor, short gasp of breath", 1.2),
    "door_changed": ("Pneumatic sliding bulkhead door opening with a hiss and a clunk", 1.5),
    "door_jammed": ("Metal door grinding and jamming with a harsh screech and a thud", 1.5),
    "gravity_changed": ("Deep descending mechanical hum as artificial gravity cuts out", 2.5),
    "power_changed": ("Electrical power cut, lights thunking off, descending whine", 1.8),
    "window_broken": ("Thick glass viewport cracking and shattering, then rushing air", 2.0),
    "vacuum": ("Air venting into space, a rising hiss that fades to silence", 2.5),
    "pipe_broken": ("Pressurised pipe bursting with a loud hiss of escaping steam", 2.0),
    "ignited": ("Gas whoomph ignition followed by a crackling flame", 2.0),
    "ice_slid": ("Boots sliding on an icy metal floor, scrape and skid", 1.2),
    "collided": ("Two bodies colliding in a corridor, heavy thump and grunt", 0.8),
    "moved": ("Single heavy boot step on a metal grating", 0.5),
    "spotted": ("Short tense alarm sting, two rising electronic tones", 1.0),
    "noise": ("Distant clang of metal in a quiet corridor, subtle reverb", 1.2),
    "objective": ("Short hopeful electronic chime, data download complete", 1.5),
    "mission_end": ("Low cinematic sting with a slow fading synth tail", 3.0),
    # Optional campaign clips. The page synthesises a stand-in for each until the clip exists.
    "campaign_ignition": ("Small spaceship main engine igniting, a deep rumbling roar that swells and settles", 3.0),
    "campaign_arrive": ("Spaceship docking at a station: soft thud, then two heavy metal clamps locking", 2.5),
    "campaign_load": ("Heavy cargo crate set down in a ship hold, a deep metal thunk", 1.0),
}


def generate(name: str, prompt: str, seconds: float, key: str) -> bytes:
    body = json.dumps({"text": prompt, "duration_seconds": seconds, "prompt_influence": 0.5})
    req = urllib.request.Request(
        f"{URL}?output_format={OUTPUT_FORMAT}",
        data=body.encode(),
        headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            audio: bytes = resp.read()
            return audio
    except urllib.error.HTTPError as err:
        detail = err.read().decode(errors="replace")[:300]
        raise RuntimeError(f"{name}: HTTP {err.code}: {detail}") from err


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("names", nargs="*", help="effects to generate (default: all)")
    parser.add_argument("--force", action="store_true", help="overwrite existing files")
    parser.add_argument("--list", action="store_true", help="list effects and exit")
    args = parser.parse_args()

    if args.list:
        for name, (prompt, seconds) in EFFECTS.items():
            print(f"{name:16} {seconds:>4}s  {prompt}")
        return 0

    unknown = [n for n in args.names if n not in EFFECTS]
    if unknown:
        print(f"Unknown effects: {', '.join(unknown)} (see --list)", file=sys.stderr)
        return 2
    key = os.environ.get(TOKEN_VAR)
    if not key:
        print(f"Set {TOKEN_VAR} to your ElevenLabs API key.", file=sys.stderr)
        return 2

    OUT.mkdir(parents=True, exist_ok=True)
    failures = 0
    for name in args.names or EFFECTS:
        dest = OUT / f"{name}.mp3"
        if dest.exists() and not args.force:
            print(f"skip   {name} (exists)")
            continue
        prompt, seconds = EFFECTS[name]
        try:
            dest.write_bytes(generate(name, prompt, seconds, key))
        except (RuntimeError, urllib.error.URLError, TimeoutError) as err:
            failures += 1
            print(f"FAIL   {err}", file=sys.stderr)
            continue
        print(f"wrote  {dest.relative_to(ROOT)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
