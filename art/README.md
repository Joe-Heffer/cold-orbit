# Sprites for the browser build

The browser build draws walls, doors, windows, pipes, consoles, loose objects, guards and player crew from one sprite atlas, `web/sprites/atlas.png` with its frame table `atlas.json`.

* **Architecture, consoles, loose objects and guards** are 3D models written in [Forma](https://github.com/wrong-nebula/forma)'s Forma-Pipe language (`art/models/*.forma`).
* **Player crew** (`engineer`, `gunner`, `scout`, `leader` in standing, prone and fallen poses) are sculpted low-poly GLBs built in `art/crew/` using [gabogrid](https://github.com/Joe-Heffer/gabogrid)'s `g3d` toolkit and headless Blender 5.0+, committed in `art/models/crew/`.

Both are rendered into the atlas with a camera that matches `web/js/iso.js`. Floors, fog, dust, ice, markers, paths, shots and every playback effect stay procedural, as do the badges, health pips and rings drawn over units.

## Rebuild

### Sprite atlas (Forma + committed crew GLBs)

```bash
cd art
npm install
npm run build             # lint Forma / verify GLBs, render, pack: writes web/sprites/
node build.mjs --sheet    # also writes build/sheet.png, every frame on a floor diamond
npm run lint              # check Forma models and verify committed GLB headers
```

Atlas rebuilds need Node 20 or later and Playwright Chromium (no Blender required, because `art/models/crew/*.glb` are committed). Rebuild and commit the atlas after changing any model.

### Crew GLB models (optional, requires Blender 5.0+ and gabogrid)

```bash
blender -b --factory-startup --python-exit-code 1 --python art/crew/build.py -- \
  --gabogrid /path/to/gabogrid --sheet
```

`art/crew/build.py` validates every mesh with `g3d.validate.check()` (manifold geometry, outward normals, `"Col"` vertex colours, zero warnings) within low-poly budgets (1,800 triangles standing, 1,600 prone and fallen) and writes the 12 GLBs to `art/models/crew/` (plus optional Workbench contact sheets to `art/build/crew/`).

## How it works

1. `sprites.mjs` lists every sprite: either a `.forma` model in `models/` with optional parameters, or a committed `.glb` in `models/crew/` with its camera scale, turn and shader style, plus how many quarter-turn views to render. Parameters for Forma models are written as `name = value` lines ahead of the model text, so `wall.forma` makes both the full wall (`H = 34`) and the cut-away wall (`H = 9`).
2. `build.mjs` runs `forma-3d lint` and `forma-3d eval --scene --strict` on Forma models to write one GLB per sprite into `build/`, and checks that committed `.glb` sprites exist with a valid `glTF` header.
3. `render.html` runs in headless Chromium through Playwright. It loads each GLB with three.js and renders it with an orthographic camera at 30° elevation, which gives the game's 2:1 diamond, at twice the game's scale. Forma sprites use flat face lighting matching `block()`; crew sprites use vertex-coloured sRGB facets with orbital rim lighting, luminous emissive visors and accents, subtle crease lines and 2× internal supersampling. Each frame is trimmed and its anchor recorded: the pixel where the square's floor centre lands. All frames are then shelf-packed into the atlas.
4. `web/js/sprites.js` loads the atlas, makes a darkened copy for squares out of sight, and draws a frame with its anchor on `cam.toScreen(x, y, z)`. The frame for a view is `(cam.rot + orient) % views`.

## Modelling conventions

* One map square is 1 × 1 model units, centred on the origin, with z up and the floor at z = 0.
* Forma heights are written in the game's screen pixels times `P = 1/39.19` (one model unit of height is 39.19 px at zoom 1). `WALL_H` is 34 px, `LOW_WALL_H` 9 px.
* Map +x is screen right-down and map +y is screen left-down in view 0. Doors, windows and low walls are modelled running along x; `render.js` turns them a quarter for walls that run along y.
* Crew GLBs follow `gabogrid` conventions (metres, +Z up, front facing −Y, grounded on z = 0) and are scaled (`0.58`) and turned (`135°` standing, `120°` prone, `115°` fallen) in `sprites.mjs`. Figures have one view, like the procedural figures; there is no facing in the game state.
* Forma colours are display values (`color=(r, g, b)` from 0 to 1) taken from the palette in `render.js`. Crew GLBs use linear glTF vertex colours (`COLOR_0`) and emissive materials converted back to sRGB in `render.html`.
* Each `mat(...)` in a `.forma` file goes on a part or an `inst` prototype, not on the `inst` itself.

## Adding a sprite

Write `models/<name>.forma` (or add a GLB in `models/`), add it to `sprites.mjs`, rebuild, look at `build/sheet.png`, then call `drawSprite(ctx, cam, "<name>", x, y, { orient, dim, z })` from `render.js` and keep a procedural fallback for when it returns false.

## Licence

Forma is GPL-3.0-or-later and three.js is MIT. Both are build tools here and are not shipped with the game. The models in `models/`, the crew builders in `crew/` and the atlas made from them belong to this project.

