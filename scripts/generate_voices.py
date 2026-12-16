"""Generate spoken barks for the crew and guards with the ElevenLabs text-to-speech API.

Usage:
    uv run python scripts/generate_voices.py                      # every line not yet generated
    uv run python scripts/generate_voices.py gunner_spotted_1     # only the named lines
    uv run python scripts/generate_voices.py --speaker scout      # only one speaker's lines
    uv run python scripts/generate_voices.py --force              # regenerate everything
    uv run python scripts/generate_voices.py --list               # show lines and voices

The API key is read from the ELEVENLABS_TEXT_TO_SPEECH_TOKEN environment variable. Output goes to
web/audio/voice/<speaker>_<cue>_<n>.mp3, plus web/audio/voice/manifest.json (speaker -> cue ->
files) so the page needs no clip list of its own. Speakers are crew roles (engineer, gunner,
scout, leader) and two guard voices (guard_a, guard_b). Cues are the moments web/js/anim.js
barks on. Existing files are skipped unless --force is given, because each generation costs
credits. Uses only the standard library.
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
OUT = ROOT / "web" / "audio" / "voice"
URL = "https://api.elevenlabs.io/v1/text-to-speech"
MODEL = "eleven_multilingual_v2"
OUTPUT_FORMAT = "mp3_44100_64"
TOKEN_VAR = "ELEVENLABS_TEXT_TO_SPEECH_TOKEN"

# speaker -> (premade voice id, voice name, stability, style)
VOICES: dict[str, tuple[str, str, float, float]] = {
    "engineer": ("XB0fDUnXU5powFXDhCwa", "Charlotte", 0.45, 0.35),
    "gunner": ("2EiwWnXFnvU5JabPnv8n", "Clyde", 0.35, 0.5),
    "scout": ("N2lVS1w4EtoT3dr4eOWO", "Callum", 0.4, 0.4),
    "leader": ("JBFqnCBsd6RMkjVDRZzb", "George", 0.55, 0.3),
    "guard_a": ("onwK4e9ZLuTAKqWW03F9", "Daniel", 0.5, 0.2),
    "guard_b": ("nPczCjzI2devNBz1zQrb", "Brian", 0.5, 0.2),
}

# speaker -> cue -> variants. Keep lines short: a beat lasts about two seconds.
_GUARD = {
    "spotted": ["Contact! Hostiles on deck.", "Intruder sighted. Engaging.", "Eyes on target!"],
    "heard": ["Noise in the corridor. Checking it.", "Did you hear that?", "Movement. Moving to investigate."],
    "wounded": ["Argh! I'm hit!", "Man down, I'm hit!"],
    "killed": ["Ngh...", "Control... I'm..."],
    "alarm": ["Hull breach! Seal it!", "We're losing air!"],
}
LINES: dict[str, dict[str, list[str]]] = {
    "engineer": {
        "spotted": ["Guard, dead ahead.", "Got one. Security, in the open."],
        "wounded": ["Ow! Bloody hell, I'm hit.", "Hit! Still working, still working."],
        "killed": ["Ah... sorry, lads..."],
        "kill": ["That's one less.", "Down. Stay down."],
        "ability": ["Rerouting. Hold on to something.", "Console's mine.", "Flipping the switch."],
        "objective": ["Drill's running. Move!"],
    },
    "gunner": {
        "spotted": ["Target. I see him.", "Hostile, right there!"],
        "wounded": ["Gah! That stung.", "I'm hit, I'm hit!"],
        "killed": ["Not... like this..."],
        "kill": ["Got him!", "Scratch one."],
        "ability": ["Fire in the hole!", "Bouncing one off the wall.", "Grenade out!"],
        "objective": ["Drill's going. Let's get gone."],
    },
    "scout": {
        "spotted": ["Contact. Quiet now.", "There. One guard."],
        "wounded": ["Ugh! Took one.", "Hit. I can still move."],
        "killed": ["Cold... it's so cold..."],
        "kill": ["Clean.", "Target down."],
        "ability": ["Listening.", "Tagged him.", "Decoy's out. Let them chase it."],
        "objective": ["Drill's live. Exit's the dock."],
    },
    "leader": {
        "spotted": ["Eyes up, we've got company.", "Hostile spotted. Stick to the plan."],
        "wounded": ["Argh! Keep going, keep going!", "I'm hit. Doesn't matter. Move!"],
        "killed": ["Finish... the job..."],
        "kill": ["Good. Next.", "That's how it's done."],
        "ability": ["Now! Go, go!", "That's your signal. Move!"],
        "objective": ["Drill's running. Everyone to the dock!"],
    },
    "guard_a": _GUARD,
    "guard_b": _GUARD,
}


def clip_names() -> dict[str, tuple[str, str]]:
    """name -> (speaker, text), in a stable order."""
    out = {}
    for speaker, cues in LINES.items():
        for cue, texts in cues.items():
            for i, text in enumerate(texts, 1):
                out[f"{speaker}_{cue}_{i}"] = (speaker, text)
    return out


def manifest() -> dict[str, dict[str, list[str]]]:
    return {
        speaker: {cue: [f"{speaker}_{cue}_{i}" for i in range(1, len(texts) + 1)] for cue, texts in cues.items()}
        for speaker, cues in LINES.items()
    }


def generate(name: str, speaker: str, text: str, key: str) -> bytes:
    voice_id, _, stability, style = VOICES[speaker]
    body = json.dumps(
        {
            "text": text,
            "model_id": MODEL,
            "voice_settings": {"stability": stability, "similarity_boost": 0.75, "style": style},
        }
    )
    req = urllib.request.Request(
        f"{URL}/{voice_id}?output_format={OUTPUT_FORMAT}",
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
    parser.add_argument("names", nargs="*", help="lines to generate (default: all)")
    parser.add_argument("--speaker", choices=sorted(LINES), help="only this speaker's lines")
    parser.add_argument("--force", action="store_true", help="overwrite existing files")
    parser.add_argument("--list", action="store_true", help="list lines and exit")
    args = parser.parse_args()

    clips = clip_names()
    if args.list:
        for speaker, (_, voice, _, _) in VOICES.items():
            print(f"{speaker:9} voice {voice}")
        for name, (_, text) in clips.items():
            print(f"{name:22} {text}")
        return 0

    unknown = [n for n in args.names if n not in clips]
    if unknown:
        print(f"Unknown lines: {', '.join(unknown)} (see --list)", file=sys.stderr)
        return 2
    key = os.environ.get(TOKEN_VAR)
    if not key:
        print(f"Set {TOKEN_VAR} to your ElevenLabs API key.", file=sys.stderr)
        return 2

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "manifest.json").write_text(json.dumps(manifest(), indent=1) + "\n")
    names = args.names or [n for n, (sp, _) in clips.items() if not args.speaker or sp == args.speaker]
    failures = 0
    for name in names:
        dest = OUT / f"{name}.mp3"
        if dest.exists() and not args.force:
            print(f"skip   {name} (exists)")
            continue
        speaker, text = clips[name]
        try:
            dest.write_bytes(generate(name, speaker, text, key))
        except (RuntimeError, urllib.error.URLError, TimeoutError) as err:
            failures += 1
            print(f"FAIL   {err}", file=sys.stderr)
            continue
        print(f"wrote  {dest.relative_to(ROOT)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
