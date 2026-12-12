// Sprite atlas made from the Forma models in art/ (see art/README.md). render.js asks for a
// sprite by name and falls back to its procedural shapes when the atlas is missing or the
// player has switched art off.

import { storage } from "./util.js";
import { SKETCH, hexRgb, onSheetTheme } from "./sheet.js";

const STORE_KEY = "cold-orbit-art";

export const sprites = {
  loaded: false,
  failed: false,
  enabled: storage.get(STORE_KEY) !== "shapes",
  meta: null,
  img: null,
  dark: null,     // the atlas faded to the pencil underdrawing, for squares out of sight
};

// The faded copy follows the sheet: repaint it when the theme changes.
onSheetTheme(() => {
  if (!sprites.raw) return;
  const { painted, dark } = paintAtlas(sprites.raw);
  Object.assign(sprites, { img: painted, dark });
});

export function spritesOn() {
  return sprites.loaded && sprites.enabled;
}

export function setSpritesEnabled(on) {
  sprites.enabled = on;
  storage.set(STORE_KEY, on ? "sprites" : "shapes");
}

export async function loadSprites(base = "sprites/") {
  try {
    const res = await fetch(base + "atlas.json");
    if (!res.ok) throw new Error(`atlas.json: ${res.status}`);
    const meta = await res.json();
    const img = new Image();
    img.src = base + "atlas.png";
    await img.decode();
    const { painted, dark } = paintAtlas(img);
    Object.assign(sprites, { meta, img: painted, dark, raw: img, loaded: true });
  } catch (e) {
    sprites.failed = true;
    console.warn("Sprites not loaded; drawing shapes instead.", e);
  }
}

// The models are rendered in bright toy colours; the concept sheet wants muted paint. Each
// pixel keeps most of its light and shade but only a little of its colour, with a harder
// contrast for the low sun and a warm cast. The out-of-sight copy fades towards the paper
// like a pencil underdrawing.
function paintAtlas(img) {
  const mk = () => { const c = document.createElement("canvas"); c.width = img.width; c.height = img.height; return c; };
  const painted = mk(), dark = mk();
  const g = painted.getContext("2d", { willReadFrequently: true });
  g.drawImage(img, 0, 0);
  const data = g.getImageData(0, 0, img.width, img.height);
  const fade = new ImageData(new Uint8ClampedArray(data.data), img.width, img.height);
  const d = data.data, f = fade.data;
  const SAT = 0.38, PAPER = hexRgb(SKETCH);
  for (let i = 0; i < d.length; i += 4) {
    if (!d[i + 3]) continue;
    const r = d[i], gg = d[i + 1], b = d[i + 2];
    const l = 0.3 * r + 0.59 * gg + 0.11 * b;
    const lc = Math.max(14, Math.min(250, (l - 112) * 1.55 + 128));  // harder light
    const tint = [lc * 1.02, lc * 1.0, lc * 0.96];                    // warm grey
    for (let k = 0; k < 3; k++) {
      const v = tint[k] + ([r, gg, b][k] - l) * SAT;
      d[i + k] = v;
      f[i + k] = PAPER[k] + (l * 0.55 + 40 - PAPER[k]) * 0.42;
    }
  }
  g.putImageData(data, 0, 0);
  dark.getContext("2d").putImageData(fade, 0, 0);
  return { painted, dark };
}

// Draw sprite `name` with its floor-centre anchor on square (x, y) at height z (screen pixels at
// zoom 1). `orient` is quarter turns of the model on the map; the camera's turn is added here.
// Returns false if there is no such sprite, so the caller can draw its shape instead.
export function drawSprite(ctx, cam, name, x, y, { orient = 0, dim = false, z = 0 } = {}) {
  if (!spritesOn()) return false;
  const { meta } = sprites;
  const sp = meta.sprites[name];
  if (!sp) return false;
  const k = (((cam.rot + orient) % sp.views) + sp.views) % sp.views;
  const f = meta.frames[`${name}/${k}`];
  if (!f) return false;
  const [sx, sy] = cam.toScreen(x, y, z);
  const s = cam.zoom / meta.scale;
  ctx.drawImage(dim ? sprites.dark : sprites.img, f.x, f.y, f.w, f.h, sx - f.ax * s, sy - f.ay * s, f.w * s, f.h * s);
  return true;
}
