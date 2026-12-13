# Campaign audio

The campaign (Solar System map and station screens) sounds like a small, tired ship a long way from anywhere. The mood is melancholic and cinematic, set against the tense mission tracks. All of it is presentation: no rule reads it and none depends on it, so it never appears in the tuning log.

## What plays when

| Where | Music | Ambience |
| --- | --- | --- |
| The opening title screen | `title` (falls back to `map`). Loops. | Off. |
| Solar System map, in flight | `map` | Ship bed. Thrum rises in cruise, rises further with a roar on a hard burn. |
| Docked at an Inner Compact station | `inner` | Ship bed plus soft airflow and a faint bright hum. |
| Docked at an Ares Directorate station | `ares` | Ship bed plus low machinery with a slow pulse. |
| Docked at a Belt Free Port | `belt` | Ship bed plus a murmur of voices and occasional pings. |
| Docked at a Ring Miners' Union station | `ring` | Ship bed plus a heavy plant rumble and clanks. |
| Docked at the *Long Patience* | `hulk` | Bed pulled well down, two detuned tones, rare creaks. |
| The prologue (new campaign, or **Prologue** on the title) | `intro` (see [`intro-narration.md`](intro-narration.md)) | Off. |
| A mission (including boarding) | the three mission tracks shuffled (and `extraction` when escaping) | Looping corridor ambience (`mission_bed.mp3`). |

Scenes cross-fade over three seconds. A missing campaign piece falls back to `map`, then to the mission tracks, so the page is never silent for want of a file. Skirmish from the title switches to the mission tracks; the campaign hands over to the map scene as soon as the ship is under way.

## Ambience (`web/js/ambience.js`)

Generated in the browser with Web Audio, with no files:

* Ventilation: brown noise through a drifting low-pass.
* Reactor thrum: three detuned partials near 50, 75 and 100 Hz, each swelling slowly.
* Thin air: a faint hiss high in the band.
* Scattered one-offs every 8 to 25 seconds: hull creaks, distant pings, ticks and (aboard Ares and Ring stations) clanks. Which ones depend on the place.
* The ship's state shapes it. Below 40% hull the thrum sags and the ship talks twice as often. Below 25% fuel the air thins. Flight raises the thrum, and a hard burn adds a roar.

It follows the sound-effects switch (`M`) and is suspended while the campaign screen is closed.

## Cues (`web/js/sfx.js`, `CAMPAIGN`)

Synthesised, softer and more metallic than the mission ticks.

* Map and menus: `map_hover`, `plot` (a course is plotted), `confirm` (jobs, wages, upgrades, crew), and `deny` (the existing cue, on errors).
* Travel: `ignition` and `ignition_burn` on setting course, `arrive` on docking.
* Trade: `buy` (falling pair, then `load`), `sell` (rising pair with a shimmer), `refuel` (also used for repairs).
* Encounter stings, by family: hostile (raiders, gunship, boarders), neutral (customs, smugglers, beacon, debris), eerie (silent, storm, leak, stowaway).

`ignition`, `arrive` and `load` can be replaced by generated clips (`campaign_ignition`, `campaign_arrive`, `campaign_load` in `scripts/generate_sfx.py`). The synthesised version plays until the clip exists.

## Music brief

Status: all eight pieces (including `title` and `intro`) are in `web/audio/campaign/`. `hulk` (Forty Years Quiet) runs about 3.5 minutes, longer than the brief's 1 to 2. Stations play their faction's piece unless a `station-<id>` scene is registered in `web/js/music.js` (no extra network request is made until a track is added).

All eight pieces share a home key, minor or modal, so that cross-fades blend (`intro` plays under the prologue narration, see [`intro-narration.md`](intro-narration.md), and `title` plays on the opening screen). Aim for 2 to 4 minutes each, slow (50 to 70 bpm or free time), with long decays and space between phrases, and a seamless loop. Leave room under the ambience and effects: the encoder normalises loudness, so master them quietly and with little low end.

* **`map`** (between worlds). Sparse pads and a lone piano or soft strings, mostly silence. Distance and slow drift. No percussion.
* **`inner`** (Tycho, Gateway Ring, Aphrodite Aerostat). Civic and polished: warm piano and soft strings, a little hope. Old money, tidy laws, long memories.
* **`ares`** (Caloris Foundry, Phobos Yard). Martial but weary: low strings and muted brass over a slow marching pulse.
* **`belt`** (Ceres Hollow, Vesta Drift Market, Ganymede Relay). Looser, improvised and lived-in: acoustic guitar or fiddle over pads.
* **`ring`** (Callisto Ice Works, Titan, Drill 9). Industrial and heavy: a slow metallic pulse, low drones, cold.
* **`hulk`** (Long Patience). Near silence: a single distant tone and a faint choral or string swell, 1 to 2 minutes. Unsettling and sad. A colony ship that went quiet forty years ago.

Encode them with:

```bash
uv run python scripts/encode_music.py --campaign DIR_OF_SOURCES
```

The script matches each source by a file name containing the piece's name (`map`, `inner`, `ares`, `belt`, `ring`, `hulk`, `intro`, `title`) and writes `web/audio/campaign/<piece>.ogg` and `.m4a`. Add the credits to `web/audio/CREDITS.md`.
