# Sprites for the browser build

The browser build draws walls, doors, windows, pipes, consoles, loose objects and figures from one sprite atlas, `web/sprites/atlas.png` with its frame table `atlas.json`. The sprites are 3D models written in [Forma](https://github.com/wrong-nebula/forma)'s Forma-Pipe language and rendered with a camera that matches `web/js/iso.js`. Floors, fog, dust, ice, markers, paths, shots and every playback effect stay procedural, as do the badges, health pips and rings drawn over units.

They are placeholders. They exist to make the playtest build easier to read, not to set the game's look.

## Rebuild

```bash
cd art
npm install
npm run build             # lint, model, render, pack: writes web/sprites/
node build.mjs --sheet    # also writes build/sheet.png, every frame on a floor diamond
npm run lint              # only check the models
```

It needs Node 20 or later and the pre-installed Playwright Chromium. The atlas is committed, so the game itself needs none of this. Rebuild and commit the atlas after changing a model.

## How it works

1. `sprites.mjs` lists every sprite: a model file in `models/`, parameters, and how many quarter-turn views to render. Parameters are written as `name = value` lines ahead of the model text, so `wall.forma` makes both the full wall (`H = 34`) and the cut-away wall (`H = 9`), and `figure.forma` makes every crew role and the guard from colour parameters.
2. `build.mjs` runs `forma-3d lint`, then `forma-3d eval --scene --strict` to write one GLB per sprite into `build/`.
3. `render.html` runs in headless Chromium through Playwright. It loads each GLB with three.js and renders it with an orthographic camera at 30° elevation, which gives the game's 2:1 diamond, at twice the game's scale. A small shader lights the faces like the procedural `block()` (top 1, screen left 0.66, screen right 0.5). Each frame is trimmed and its anchor recorded: the pixel where the square's floor centre lands. All frames are then shelf-packed into the atlas.
4. `web/js/sprites.js` loads the atlas, makes a darkened copy for squares out of sight, and draws a frame with its anchor on `cam.toScreen(x, y, z)`. The frame for a view is `(cam.rot + orient) % views`.

## Modelling conventions

* One map square is 1 × 1 model units, centred on the origin, with z up and the floor at z = 0.
* Heights are written in the game's screen pixels times `P = 1/39.19` (one model unit of height is 39.19 px at zoom 1). `WALL_H` is 34 px, `LOW_WALL_H` 9 px.
* Map +x is screen right-down and map +y is screen left-down in view 0. Doors, windows and low walls are modelled running along x; `render.js` turns them a quarter for walls that run along y.
* Figures face +x+y, towards the camera, and have one view, like the procedural figures. There is no facing in the game state.
* Colours are display values (`color=(r, g, b)` from 0 to 1) taken from the palette in `render.js`. Forma stores them as linear glTF factors; the renderer turns them back.
* Each `mat(...)` goes on a part or an `inst` prototype, not on the `inst` itself.

## Adding a sprite

Write `models/<name>.forma`, add it to `sprites.mjs`, rebuild, look at `build/sheet.png`, then call `drawSprite(ctx, cam, "<name>", x, y, { orient, dim, z })` from `render.js` and keep a procedural fallback for when it returns false.

## Licence

Forma is GPL-3.0-or-later and three.js is MIT. Both are build tools here and are not shipped with the game. The models in `models/` and the atlas made from them belong to this project.
