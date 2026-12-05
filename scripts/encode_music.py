"""Shrink the source music for the browser page.

Usage: uv run python scripts/encode_music.py DIR_OF_MP3S

Reads the three source tracks from DIR_OF_MP3S (matched by the name in TRACKS, ignoring any
upload prefix) and writes web/audio/<slug>.ogg (Opus) and web/audio/<slug>.m4a (AAC fallback
for older Safari). Both are 48 kbps, loudness-matched, with tags and cover art removed.
The encoded files are committed; the sources are not.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "audio"
TRACKS = {"Ice_and_Static": "ice-and-static", "Red_Grit": "red-grit", "Linked_Moves": "linked-moves"}
# Quiet enough to sit under game sound effects; the same for every track.
LOUDNESS = "loudnorm=I=-18:TP=-1.5:LRA=11"
CODECS = {
    "ogg": ["-c:a", "libopus", "-b:a", "48k", "-vbr", "on", "-application", "audio", "-ar", "48000"],
    "m4a": ["-c:a", "aac", "-b:a", "48k", "-ar", "44100", "-movflags", "+faststart"],
}


def encode(src: Path, dest: Path, codec: list[str]) -> None:
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", "-map_metadata", "-1",
           "-af", LOUDNESS, *codec, str(dest)]
    subprocess.run(cmd, check=True)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    src_dir = Path(sys.argv[1])
    OUT.mkdir(parents=True, exist_ok=True)
    for name, slug in TRACKS.items():
        matches = sorted(src_dir.glob(f"*{name}*.mp3"))
        if not matches:
            sys.exit(f"no source file for {name} in {src_dir}")
        for ext, codec in CODECS.items():
            dest = OUT / f"{slug}.{ext}"
            encode(matches[0], dest, codec)
            print(f"{dest.relative_to(ROOT)}: {dest.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
