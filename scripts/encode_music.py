"""Shrink the source music for the browser page.

Usage: uv run python scripts/encode_music.py DIR_OF_MP3S
       uv run python scripts/encode_music.py --campaign DIR_OF_CAMPAIGN_SOURCES

Reads the three source tracks from DIR_OF_MP3S (matched by the name in TRACKS, ignoring any
upload prefix) and writes web/audio/<slug>.ogg (Opus) and web/audio/<slug>.m4a (AAC fallback
for older Safari). Both are 48 kbps, loudness-matched, with tags and cover art removed.
The encoded files are committed; the sources are not.

With --campaign, reads the campaign pieces (map, inner, ares, belt, ring, hulk, intro, title: any of
mp3, wav, flac, ogg or m4a, matched by file name containing the piece's name) and writes
web/audio/campaign/<piece>.ogg and .m4a the same way. Pieces that are missing are skipped,
because the page falls back to the map piece, then the mission tracks (see docs/campaign-audio.md).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "audio"
TRACKS = {"Ice_and_Static": "ice-and-static", "Red_Grit": "red-grit", "Linked_Moves": "linked-moves"}
CAMPAIGN_PIECES = ("map", "inner", "ares", "belt", "ring", "hulk", "intro", "title")
CAMPAIGN_EXTENSIONS = ("mp3", "wav", "flac", "ogg", "m4a")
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


def encode_campaign(src_dir: Path) -> None:
    out = OUT / "campaign"
    out.mkdir(parents=True, exist_ok=True)
    for piece in CAMPAIGN_PIECES:
        matches = sorted(p for ext in CAMPAIGN_EXTENSIONS for p in src_dir.glob(f"*{piece}*.{ext}"))
        if not matches:
            print(f"skip   {piece} (no source file in {src_dir})")
            continue
        for ext, codec in CODECS.items():
            dest = out / f"{piece}.{ext}"
            encode(matches[0], dest, codec)
            print(f"{dest.relative_to(ROOT)}: {dest.stat().st_size / 1e6:.2f} MB")


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--campaign":
        return encode_campaign(Path(sys.argv[2]))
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
    ext_matches = sorted(p for ext in CAMPAIGN_EXTENSIONS for p in src_dir.glob(f"*extraction*.{ext}"))
    if ext_matches:
        for ext, codec in CODECS.items():
            dest = OUT / f"extraction.{ext}"
            encode(ext_matches[0], dest, codec)
            print(f"{dest.relative_to(ROOT)}: {dest.stat().st_size / 1e6:.2f} MB")
    return None


if __name__ == "__main__":
    main()
