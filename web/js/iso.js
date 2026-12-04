// Isometric projection, camera and picking. Map squares are (x, y) with (0, 0) top left.
// The view can be rotated in quarter turns so nothing stays hidden behind a wall.

export const TW = 64;           // tile width on screen at zoom 1
export const TH = 32;           // tile height (2:1 diamond)
export const WALL_H = 34;       // full wall height
export const LOW_WALL_H = 9;    // cut-away wall height

export class Camera {
  constructor(width, height) {
    this.w = width;             // map size in squares
    this.h = height;
    this.rot = 0;               // quarter turns
    this.zoom = 1;
    this.panX = 0;              // screen offset in CSS pixels
    this.panY = 0;
    this.shake = 0;
  }

  // Map square -> rotated square.
  rotate(x, y) {
    const { w, h } = this;
    switch (this.rot & 3) {
      case 0: return [x, y];
      case 1: return [h - 1 - y, x];
      case 2: return [w - 1 - x, h - 1 - y];
      default: return [y, w - 1 - x];
    }
  }

  // Rotated square -> map square.
  unrotate(rx, ry) {
    const { w, h } = this;
    switch (this.rot & 3) {
      case 0: return [rx, ry];
      case 1: return [ry, h - 1 - rx];
      case 2: return [w - 1 - rx, h - 1 - ry];
      default: return [w - 1 - ry, rx];
    }
  }

  rotSize() {
    return this.rot & 1 ? [this.h, this.w] : [this.w, this.h];
  }

  // Centre of a square's floor diamond on screen (CSS pixels). Accepts fractional squares.
  toScreen(x, y, z = 0) {
    const [rx, ry] = this.rotateF(x, y);
    const s = this.zoom;
    return [
      this.panX + (rx - ry) * (TW / 2) * s,
      this.panY + (rx + ry) * (TH / 2) * s - z * s,
    ];
  }

  // Fractional rotation (for animation between squares).
  rotateF(x, y) {
    const { w, h } = this;
    switch (this.rot & 3) {
      case 0: return [x, y];
      case 1: return [h - 1 - y, x];
      case 2: return [w - 1 - x, h - 1 - y];
      default: return [y, w - 1 - x];
    }
  }

  depth(x, y) {
    const [rx, ry] = this.rotateF(x, y);
    return rx + ry;
  }

  // Screen point -> map square (on the floor plane), or null if off the map.
  pick(px, py) {
    const s = this.zoom;
    const u = (px - this.panX) / ((TW / 2) * s);
    const v = (py - this.panY) / ((TH / 2) * s);
    const rx = Math.floor((u + v) / 2 + 0.5);
    const ry = Math.floor((v - u) / 2 + 0.5);
    const [x, y] = this.unrotate(rx, ry);
    if (x < 0 || y < 0 || x >= this.w || y >= this.h) return null;
    return [x, y];
  }

  // Centre the map in a viewport of the given size, fitting it if `fit`.
  frame(vw, vh, fit = true) {
    const [rw, rh] = this.rotSize();
    const mapW = (rw + rh) * (TW / 2);
    const mapH = (rw + rh) * (TH / 2) + WALL_H;
    if (fit) this.zoom = Math.max(0.45, Math.min(1.6, Math.min((vw - 40) / mapW, (vh - 40) / mapH)));
    const s = this.zoom;
    // rotated square (0,0) sits at the top corner; centre the diamond's bounding box
    const left = -rh * (TW / 2) * s;
    this.panX = vw / 2 - (left + mapW * s / 2);
    this.panY = (vh - mapH * s) / 2 + WALL_H * s;
  }
}

// Corners of a square's floor diamond, at height z: top, right, bottom, left.
export function diamond(cam, x, y, z = 0) {
  const [cx, cy] = cam.toScreen(x, y, z);
  const s = cam.zoom;
  return [
    [cx, cy - (TH / 2) * s],
    [cx + (TW / 2) * s, cy],
    [cx, cy + (TH / 2) * s],
    [cx - (TW / 2) * s, cy],
  ];
}
