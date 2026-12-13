# Scenes and lore

Painted pictures with depth at the top of the campaign screens, and a Codex of illustrated lore entries. Presentation only: no tactical or campaign rule reads any of it.

## Where scenes appear

| Screen | Scene id | Code |
| --- | --- | --- |
| Dock panel and base side panel | `station.<station>` | `side()`, `colonySide()` in `web/js/system.js` |
| In flight | `transit` | `side()` |
| Encounter dialog | `encounter.<encounter>` | `showEncounter()` |
| Ship engagement | `battle` | `showBattle()` |
| Mission briefing | `map.<map>` | `showMission()` |
| Mission complete or failed banner | `outcome.win`, `outcome.fail` | `drawHud()` in `web/js/main.js` |
| Campaign won or lost | `campaign.win`, `campaign.lose` | `showOver()`, `side()` |
| Codex | the entry’s `scene` (`faction.*`, `codex.*` and the above) | `web/js/codex.js` |

The dock panel and the mission briefing also show the entry’s one-line `line` from the lore under the station text or mission title.

## How the depth works

A scene is 3 or 4 transparent layers, back to front: a backdrop (`sky`), then `far`, `mid` and `near`. `web/js/scene.js` stacks them and moves each one in proportion to its `depth` (0 for the backdrop, 1 for the nearest layer) with the pointer, the device’s tilt where the browser gives it, and a slow drift. Nearer layers are scaled up slightly so their edges never show. One animation loop serves every scene on screen and stops when none is visible or the tab is hidden. With `prefers-reduced-motion` the layers stay still.

Until a scene is painted, the page draws a procedural stand-in from the catalogue’s `placeholder` motif and palette, also in four layers, so the parallax works before any art exists.

## The catalogue

`art/scenes/scenes.toml` lists every scene:

```toml
[scenes."station.tycho"]
title = "Tycho Freeport"
reference = "A crater port on the Moon at lunar night: ..."   # the whole picture
placeholder = { motif = "crater", palette = ["#05070f", "#1a2236", "#6fa8ff", "#0b0e16"] }
layers = [
  { name = "sky", depth = 0.0, prompt = "the black lunar sky ... with the blue and white Earth" },
  { name = "far", depth = 0.25, prompt = "the far rim of Tycho crater" },
  { name = "mid", depth = 0.55, prompt = "the port: domes, landing pads, cranes" },
  { name = "near", depth = 1.0, prompt = "foreground regolith and a pressure-hab railing" },
]
```

* `[style]` holds the preamble shared by every prompt, the aspect ratio (`21:9`) and the layer size (1280 × 548).
* Motifs: `planet`, `ring`, `crater`, `cloud`, `cavern`, `hull`, `corridor`, `debris`, `flare`, `dock`, `outpost`. The palette is sky top, sky bottom, accent, silhouette.
* Depths must start at 0 and rise. `tests/test_scenes.py` checks the shape and that every station, encounter, faction and playable map has a scene.

`scripts/build_web.py` turns the catalogue into `web/data/scenes.json` (titles, placeholders and the painted layers found in `web/scenes/<id>/`) together with the lore, so the page never parses TOML. Rebuild after painting or editing either file.

## Painting scenes with Nano Banana

`scripts/generate_scenes.py` calls the Gemini image API (`generativelanguage.googleapis.com`). It needs a key in `GEMINI_API_KEY` and Pillow, which is in the optional `art` dependency group:

```bash
export GEMINI_API_KEY=...
export GEMINI_IMAGE_MODEL=...            # the Nano Banana model id; the script has a default
uv run --group art python scripts/generate_scenes.py --list
uv run --group art python scripts/generate_scenes.py --dry-run station.tycho   # prompts only
uv run --group art python scripts/generate_scenes.py station.tycho
uv run --group art python scripts/generate_scenes.py station.                  # a whole group
uv run --group art python scripts/generate_scenes.py                           # everything unpainted
uv run python scripts/build_web.py
```

For each scene it:

1. Paints the `reference` picture from the style preamble and the scene prompt.
2. Sends the reference back once per layer. The backdrop is repainted with everything in front of it removed. Every other layer is asked for alone on flat `#00FF00`.
3. Keys the green to transparency (`key_rgba`: soft edge, green spill pulled down), scales and crops to 1280 × 548 and writes `web/scenes/<id>/<n>-<name>.webp`.

The reference and the raw layer images are kept in `art/scenes/out/<id>/` (not committed), so `--layers-only` can re-cut the layers without painting the reference again. Painted scenes are skipped unless `--force` is given, because each image costs credits: a four-layer scene is five images, about 200 images for the whole catalogue.

Check each scene in the page. If a layer’s cut-out is ragged or the model drew a background into it, rerun that scene, or edit the layer’s prompt to name its subject more narrowly. Commit the WebP files once you are happy with them.

### Size

At quality 78 a backdrop is roughly 80 to 150 KB and a mostly transparent layer 20 to 80 KB, so the full set is about 8 to 12 MB. Each scene loads only when its screen opens, and the service worker keeps what has been seen.

## Lore and the Codex

`config/campaign/lore.toml` holds the Codex entries:

```toml
[lore.tycho]
section = "stations"           # world, factions, stations, encounters or missions
title = "Tycho Freeport"
scene = "station.tycho"
unlock = "visit:tycho"         # start, visit:<station>, encounter:<id> or map:<name>
line = "Home berth. The rent is paid until the end of the month."   # optional
text = "A crater port dug under the dust of Tycho ..."
```

* `{ship}` in a title or text becomes the player’s ship name.
* The file is optional, like `bases.toml`: the campaign loads without it. When present it is validated with the rest of the campaign config (`LoreEntry` in `src/cold_orbit/campaign/config.py`), so an unknown station or encounter in `unlock` is an error.
* The Codex opens from **Codex** on the title screen and on the Solar System toolbar. `start` entries are open from the beginning; the rest open the first time the ship docks at the station, meets the encounter or launches the mission. What has been found is kept in this browser (`cold-orbit.codex.v1` in local storage) across campaigns. Entries not yet found show as “Unknown signal”.
* Keep entries to two to four sentences, in the voice of the prologue ([`intro-narration.md`](intro-narration.md)) and the crew bible ([`characters.md`](characters.md)), and do not spoil the story jobs in `arc.toml`.

## Adding a scene

1. Add the scene to `art/scenes/scenes.toml` with a placeholder and layer prompts.
2. Put `sceneHtml(id)` in the panel’s markup and call `mountScenes(root)` after setting it (`bindPanel` and `dialog` in `system.js` already do).
3. If it deserves a Codex entry, add one to `lore.toml`.
4. Run `uv run pytest tests/test_scenes.py`, then paint it and rebuild the page.
