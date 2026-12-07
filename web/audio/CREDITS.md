# Music credits

* Ice and Static, jheffer
* Red Grit, jheffer
* Linked Moves, jheffer
* Extraction (`extraction`, made with Google Flow Music), jheffer

Re-encoded for the web with `scripts/encode_music.py` (48 kbps Opus and AAC).

Campaign pieces (`web/audio/campaign/`), re-encoded the same way:

* `map`: Slow Burn Between Voids, jheffer
* `inner`: Old Money, Tidy Laws, jheffer
* `ares`: Weary March, jheffer
* `belt`: Lived-In, jheffer
* `ring`: Cold Plant, jheffer
* `hulk`: Forty Years Quiet, jheffer
* `intro` (the prologue, made with Suno): Long Patience (Deeper Sub-Bass), jheffer
* `title` (the title screen): Cold Orbit, jheffer

The campaign's ambience is generated in the browser by `web/js/ambience.js`, and its interface and travel cues are synthesised in `web/js/sfx.js`.

# Sound effects

Generated with the ElevenLabs sound-effects API by `scripts/generate_sfx.py` (see `web/audio/sfx/`).

Later additions, trimmed and re-encoded with ffmpeg from supplied ElevenLabs clips: `shot_missed` (ricochet), `wounded` (grunt), `overwatch_burst` (burst of rounds, played for overwatch fire), `aimed` (soft electronic targeting tone), `stance_changed` (kit rustle), `treated` (injector hiss), `thrown` (arm-throw whoosh), `charge_planted` (magnetic clamp and rising beeps). The later clips are mono, 48 kbps, with leading and trailing silence cropped. `web/audio/mission_bed.mp3` is a looping station-corridor ambience that plays under missions.

# Voices

Spoken barks for the crew and guards, generated with the ElevenLabs text-to-speech API (premade voices Charlotte, Clyde, Callum, George, Daniel and Brian) by `scripts/generate_voices.py` (see `web/audio/voice/`).

# Narration

The prologue (`web/audio/narration/`), generated with the ElevenLabs text-to-speech API by `scripts/generate_narration.py` (see `docs/intro-narration.md`). Voice: `t1DDiyW5br0D19cWlj3R`.
