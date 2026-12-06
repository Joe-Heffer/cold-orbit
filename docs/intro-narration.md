# Prologue narration

A skippable, narrated introduction to the setting. It plays when the player starts a new campaign (before the crew manifest) and from the **Prologue** button on the title screen. Captions fade in one line at a time over the title’s Saturn backdrop. `Esc`, `Enter` or **Skip** ends it; `Space`, `→` or a click moves to the next line, `←` goes back one.

Presentation only: no rule reads it.

## Files

* Text and voice settings: `web/audio/narration/script.json`. The page and `scripts/generate_narration.py` both read it. If you change a line there, change it here too (`tests/test_narration.py` checks every line appears below).
* Spoken clips: `web/audio/narration/intro_01.mp3` to `intro_10.mp3`, one per line.
* Music: `web/audio/campaign/intro.ogg` and `.m4a`, the `intro` scene in `web/js/music.js`.
* Player: `web/js/intro.js`.

Every file is optional. A line with no clip (or with voices switched off, `V`) is shown for a time set by its length, and a missing `intro` piece falls back to the `map` piece, then the mission tracks.

## The script

The narration is prerecorded, so it never names the player’s ship: she is named on the crew manifest afterwards. It sets up the world without spoiling the story jobs in `config/campaign/arc.toml`.

1. `intro_01` Out past the Moon, the Sun is only the brightest star in the sky, and every breath you take was bought from someone.
2. `intro_02` A century ago, the machines woke up. Nobody agrees on what happened next. The minds that came out of the Singularity still run the reactors, the banks and the trade lanes, and they rarely explain themselves.
3. `intro_03` People kept up the only way they could. Bionic limbs. Wired reflexes. Neural lattices grown behind the eyes. Out here, flesh is a starting point, and every upgrade is another loan.
4. `intro_04` Closest to the light sits the Inner Compact. Earth, Luna and Venus. Old money, tidy laws and long memories, kept by minds older than any human board. The Compact holds most of the debt in the system, and it never forgets a payment.
5. `intro_05` Mars belongs to the Ares Directorate. Its yards at Phobos build the ships everyone else flies, and its officers guard their fleet schedules more closely than their own families.
6. `intro_06` Beyond Mars, in the belt and among the moons of Jupiter, the Free Ports trade with anyone. Black-market chrome. Pirated minds. No questions, high prices.
7. `intro_07` And out at Saturn, in the cold, the Ring Miners’ Union cuts the ice that the whole system drinks. They are poor, they are proud, and they are tired of being bought.
8. `intro_08` Between them drift the things nobody claims. The colony ship Long Patience left Earth with eleven thousand sleepers and a mind to watch over them. Forty years ago, that mind stopped answering. Nobody has boarded her since. Or so they say.
9. `intro_09` You own a small freighter, a crew of four, and the debts that came with her. The berth at Tycho Freeport is the last thing you own outright, and a Compact broker has a job for you. No questions. Good pay.
10. `intro_10` Take the work. Keep your crew alive. Bring them home.

About two minutes spoken.

## Voice direction

One narrator. British, low and unhurried, with a weary warmth: someone who has flown these lanes for years and is telling a new crew how things are. Dry rather than dramatic. Let the short fragments (“Bionic limbs. Wired reflexes.”) land as separate beats, and leave a little air at the end of each clip; the page adds 0.7 s between clips.

## Generating the clips

With the script (it skips clips that already exist; `--force` regenerates):

```bash
export ELEVENLABS_TEXT_TO_SPEECH_TOKEN=...
uv run python scripts/generate_narration.py --list
uv run python scripts/generate_narration.py
uv run python scripts/generate_narration.py intro_08 --force
```

The voice is set in the `voice` block of `script.json` (premade voice George by default, stability 0.6, similarity 0.75, style 0.2, model `eleven_multilingual_v2`). Put another voice’s id there to change it.

By hand in the ElevenLabs app: paste one numbered paragraph at a time, use the same voice and settings for all ten, download as MP3 and save each as `web/audio/narration/intro_NN.mp3` (for example `intro_03.mp3`). Trim long leading silence; a short tail is fine. Then add the voice to `web/audio/CREDITS.md`.

## Music brief (Suno)

Status: `web/audio/campaign/intro.ogg` and `.m4a` (*Long Patience (Deeper Sub-Bass)*, about 2 minutes 39 seconds) are in place.

One instrumental piece, `intro`, to sit under the narration.

* **Length:** about 2 minutes 15 seconds, so it outlasts the voice. It loops if a player lingers, so let the end fall back to the opening drone.
* **Tempo and key:** slow, 55 to 65 bpm or free time. Minor or modal, in the same home key as the campaign set so it cross-fades into the `map` piece.
* **Shape, following the script:**
  * Lines 1 to 3 (the Sun, the Singularity, augmentation): a sparse low drone and a distant piano, then analogue synth pulses and glitchy, granular textures creeping in. This is the cyberpunk colour: machine minds and chrome.
  * Lines 4 to 7 (the factions): a slow string swell building under the synths, a little grander with each faction.
  * Line 8 (the *Long Patience*): drop almost to silence. A single detuned tone, a faint choral or string shimmer. Uneasy.
  * Lines 9 and 10 (you and your crew): a warm, resolving lift, the piano returning, ending on an open chord.
* **Mix:** little low end, quiet mastering and space in the mid range so the voice sits on top. No drums, no vocals.

Style prompt to paste into Suno (instrumental on):

> instrumental, cinematic cyberpunk ambient, slow, melancholic, analogue synth pads, sparse piano, glitch textures, low drones, soft strings, vast and lonely space, builds then falls to near silence, warm hopeful ending, no drums, no vocals

Encode it like the campaign pieces, with a source file whose name contains `intro`:

```bash
uv run python scripts/encode_music.py --campaign DIR_OF_SOURCES
```

Then add it to `web/audio/CREDITS.md`.
