// Sprite atlas made from the Forma models in art/ (see art/README.md). render.js asks for a
// sprite by name and falls back to its procedural shapes when the atlas is missing or the
// player has switched art off.

import { storage } from "./util.js";

const STORE_KEY = "cold-orbit-art";

export const sprites = {
  loaded: false,
  failed: false,
  enabled: storage.get(STORE_KEY) !== "shapes",
  meta: null,
  img: null,
  dark: null,     // the atlas at 45% brightness, for squares out of sight (shade(c, -0.55))
};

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
    const dark = document.createElement("canvas");
    dark.width = img.width;
    dark.height = img.height;
    const g = dark.getContext("2d");
    g.drawImage(img, 0, 0);
    g.globalCompositeOperation = "source-atop";
    g.fillStyle = "rgba(0,0,0,.55)";
    g.fillRect(0, 0, dark.width, dark.height);
    Object.assign(sprites, { meta, img, dark, loaded: true });
  } catch (e) {
    sprites.failed = true;
    console.warn("Sprites not loaded; drawing shapes instead.", e);
  }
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
