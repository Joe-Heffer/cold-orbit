// Draws the station in isometric view on a 2D canvas. Pure drawing: it reads a scene
// object built by main.js and never changes game state.

import { TW, TH, WALL_H, LOW_WALL_H, diamond } from "./iso.js";
import { drawSprite } from "./sprites.js";
import { backOut } from "./feel.js";
import { PAPER_LO, INK, FONT_LABEL, drawPaper, sheetFrame, rng, hexRgb } from "./sheet.js";

export const ROLE_COLOUR = { engineer: "#c07a24", gunner: "#7d62b8", scout: "#3f8a5f", leader: "#a8861a" };
export const ROLE_LETTER = { engineer: "E", gunner: "G", scout: "S", leader: "L" };
export const GUARD_ROLE_COLOUR = { patroller: "#a8402f", guard: "#a8402f", suppressor: "#a8601c", breacher: "#9a3358" };
export const GUARD_ROLE_LETTER = { patroller: "P", guard: "", suppressor: "S", breacher: "B" };
const GUARD_ROLE_BODY = { patroller: "#a8402f", guard: "#a8402f", suppressor: "#a8601c", breacher: "#9a3358" };
const CREW_BODY = "#6fa9b5";
const GUARD_BODY = "#a8402f";
// Painted floors: gunmetal greys, each room a slightly different cast, lit hard from the left.
const ROOM_TINTS = ["#6c7074", "#6b716d", "#706c71", "#687077", "#736f68", "#677179", "#6e7066", "#716a71"];
const CORRIDOR = "#5f6366", DOCK_FLOOR = "#5f8088";
// Out of sight is left as the pencil underdrawing: pale paper tones with a graphite edge.
const SKETCH = "#d6cfbd";

const TALL = new Set(["#", "+", "W", "X", "=", "~"]);

function shade(hex, f) {
  f = Math.max(-0.95, Math.min(0.95, f));
  const n = parseInt(hex.slice(1), 16);
  let r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
  if (f < 0) { r *= 1 + f; g *= 1 + f; b *= 1 + f; }
  else { r += (255 - r) * f; g += (255 - g) * f; b += (255 - b) * f; }
  return `rgb(${r | 0},${g | 0},${b | 0})`;
}

// A tone for something in or out of sight: dim <= -0.5 means out of sight, drawn as the faded
// underdrawing; smaller shifts are ordinary light and shade.
function fog(hex, dim) {
  if (dim > -0.5) return shade(hex, dim);
  const [r, g, b] = hexRgb(hex), [pr, pg, pb] = hexRgb(SKETCH);
  const k = Math.min(0.9, 0.68 + (-0.5 - dim) * 0.5);
  const l = (r + g + b) / 3;
  const mix = (v, p) => (l * 0.6 + v * 0.4) + (p - (l * 0.6 + v * 0.4)) * k;
  return `rgb(${mix(r, pr) | 0},${mix(g, pg) | 0},${mix(b, pb) | 0})`;
}

function poly(ctx, pts) {
  ctx.beginPath();
  ctx.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
  ctx.closePath();
}

// The drafting sheet behind the station: paper, grid and a ruled border with zone marks.
function background(ctx, w, h) {
  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  const W = ctx.canvas.width, H = ctx.canvas.height, k = W / Math.max(1, w);
  drawPaper(ctx, W, H, { grid: Math.round(24 * k), seed: 7 });
  sheetFrame(ctx, W, H, { margin: 6 * k, scale: k, alpha: 0.8 });
  ctx.restore();
}

// The station's hard shadow on the paper, cast down and to the right by the low sun.
function castShadow(ctx, cam, scene) {
  const { info, view } = scene;
  const s = cam.zoom, ox = 16 * s, oy = 12 * s;
  ctx.save();
  ctx.fillStyle = "rgba(30,32,35,.2)";
  ctx.beginPath();
  for (let y = 0; y < info.height; y++) for (let x = 0; x < info.width; x++) {
    const g = view.grid[y][x];
    if (g === " " || g === undefined) continue;
    const d = diamond(cam, x, y, TALL.has(g) ? 0 : 0);
    ctx.moveTo(d[0][0] + ox, d[0][1] + oy);
    for (let i = 1; i < 4; i++) ctx.lineTo(d[i][0] + ox, d[i][1] + oy);
    ctx.closePath();
  }
  ctx.fill();
  ctx.restore();
}

// A raised block on square (x, y): top face at height hgt, the two faces towards the camera.
function block(ctx, cam, x, y, hgt, top, left, right, alpha = 1) {
  const s = cam.zoom;
  const b = diamond(cam, x, y, 0);
  const t = diamond(cam, x, y, hgt);
  ctx.globalAlpha = alpha;
  ctx.fillStyle = left;
  poly(ctx, [t[3], t[2], b[2], b[3]]);
  ctx.fill();
  ctx.fillStyle = right;
  poly(ctx, [t[2], t[1], b[1], b[2]]);
  ctx.fill();
  ctx.fillStyle = top;
  poly(ctx, t);
  ctx.fill();
  ctx.strokeStyle = "rgba(30,32,35,.55)";
  ctx.lineWidth = Math.max(1, s);
  poly(ctx, t);
  ctx.stroke();
  // the vertical edges too, as an inked outline
  ctx.beginPath();
  ctx.moveTo(t[3][0], t[3][1]); ctx.lineTo(b[3][0], b[3][1]); ctx.lineTo(b[2][0], b[2][1]); ctx.lineTo(b[1][0], b[1][1]); ctx.lineTo(t[1][0], t[1][1]);
  ctx.moveTo(t[2][0], t[2][1]); ctx.lineTo(b[2][0], b[2][1]);
  ctx.stroke();
  ctx.globalAlpha = 1;
  return t;
}

function wallHeight(scene, cam, x, y) {
  // Cut-away: a wall with open floor behind it (towards the back of the screen) is drawn low,
  // so it never hides a room. Walls at the back of rooms stay full height.
  const { info } = scene;
  const [rx, ry] = cam.rotate(x, y);
  for (const [dx, dy] of [[-1, 0], [0, -1], [-1, -1]]) {
    const [bx, by] = cam.unrotate(rx + dx, ry + dy);
    if (bx < 0 || by < 0 || bx >= info.width || by >= info.height) continue;
    if (info.room_grid[by][bx]) return LOW_WALL_H;
  }
  return WALL_H;
}

// Which way a door, window or low wall runs: 0 along x (walls at x - 1 and x + 1), 1 along y.
const WALLISH = new Set(["#", "+", "'", "W", "X", "=", "~", "_"]);
function runsAlong(scene, x, y) {
  const g = scene.view.grid;
  const at = (a, b) => b >= 0 && b < g.length && a >= 0 && a < g[b].length && WALLISH.has(g[b][a]);
  const xs = at(x - 1, y) + at(x + 1, y), ys = at(x, y - 1) + at(x, y + 1);
  return xs >= ys ? 0 : 1;
}

function floorColour(scene, x, y) {
  const room = scene.info.room_grid[y][x];
  if (!room) return CORRIDOR;
  if (room === scene.info.extraction_room) return DOCK_FLOOR;
  const i = scene.info.rooms.indexOf(room);
  return ROOM_TINTS[(i < 0 ? 0 : i) % ROOM_TINTS.length];
}

function drawFloor(ctx, cam, scene, x, y) {
  const g = scene.view.grid[y][x];
  const seen = scene.view.visible[y][x] === "1";
  const dark = scene.view.dark[y][x] === "1";
  const d = diamond(cam, x, y);
  const c = floorColour(scene, x, y);
  const chk = (x + y) % 2 ? 0.05 : 0;
  ctx.fillStyle = seen ? shade(c, dark ? -0.45 : chk) : fog(c, -0.55 - chk);
  poly(ctx, d);
  ctx.fill();
  if (seen) {
    // loose brushwork: two or three strokes per square, the same every frame
    ctx.save();
    ctx.clip();
    const r = rng(x * 7919 + y * 104729 + 1);
    const s = cam.zoom;
    ctx.lineCap = "round";
    for (let i = 0; i < 3; i++) {
      const [px, py] = cam.toScreen(x + (r() - 0.5) * 0.9, y + (r() - 0.5) * 0.9, 0);
      const L = (14 + r() * 26) * s, a = -0.46 + (r() - 0.5) * 0.3;
      ctx.strokeStyle = r() < 0.55 ? (dark ? "rgba(20,21,23,.35)" : "rgba(232,226,212,.10)") : "rgba(20,21,23,.16)";
      ctx.lineWidth = (3 + r() * 5) * s;
      ctx.beginPath();
      ctx.moveTo(px - Math.cos(a) * L / 2, py - Math.sin(a) * L / 2);
      ctx.lineTo(px + Math.cos(a) * L / 2, py + Math.sin(a) * L / 2);
      ctx.stroke();
    }
    ctx.restore();
    poly(ctx, d);
  }
  ctx.strokeStyle = seen ? "rgba(20,21,23,.22)" : "rgba(30,32,35,.2)";
  ctx.lineWidth = 1;
  ctx.stroke();
  if (seen && dark) {
    ctx.fillStyle = "rgba(20,22,28,.3)";
    poly(ctx, d);
    ctx.fill();
  }
  const room = scene.info.room_grid[y][x];
  if (room === scene.info.extraction_room) {
    // hazard chevrons on the dock floor
    ctx.save();
    poly(ctx, d);
    ctx.clip();
    ctx.strokeStyle = seen ? "rgba(166,219,228,.42)" : "rgba(63,143,161,.22)";
    ctx.lineWidth = 3 * cam.zoom;
    for (let k = -2; k <= 2; k++) {
      ctx.beginPath();
      ctx.moveTo(d[3][0] + k * 12 * cam.zoom, d[3][1] + 20 * cam.zoom);
      ctx.lineTo(d[0][0] + k * 12 * cam.zoom, d[0][1] + 20 * cam.zoom);
      ctx.stroke();
    }
    ctx.restore();
  }
  if (g === "^") {               // X5: blown wall: scorched floor and rubble
    ctx.save();
    poly(ctx, d);
    ctx.clip();
    const [cx, cy] = cam.toScreen(x, y, 0);
    const sc = ctx.createRadialGradient(cx, cy, 2, cx, cy, 30 * cam.zoom);
    sc.addColorStop(0, "rgba(20,14,10,.75)");
    sc.addColorStop(1, "rgba(20,14,10,0)");
    ctx.fillStyle = sc;
    ctx.fillRect(cx - 40 * cam.zoom, cy - 30 * cam.zoom, 80 * cam.zoom, 60 * cam.zoom);
    ctx.restore();
    for (let i = 0; i < 9; i++) {
      const h = Math.sin((x * 31 + y * 17 + i * 7.3) * 12.9898) * 43758.5453;
      const fx = h - Math.floor(h), fy = (h * 7.1) - Math.floor(h * 7.1);
      const [px, py] = cam.toScreen(x + (fx - 0.5) * 0.8, y + (fy - 0.5) * 0.8, 0);
      ctx.fillStyle = seen ? shade("#8b9197", -0.1 - fx * 0.3) : fog("#8b9197", -0.6);
      ctx.fillRect(px - 2 * cam.zoom, py - 1.5 * cam.zoom, (2 + 3 * fy) * cam.zoom, (2 + 2 * fx) * cam.zoom);
    }
  }
  if (!seen) return;
  if (g === ":") {               // ice
    ctx.fillStyle = "rgba(205,235,240,.62)";
    poly(ctx, d);
    ctx.fill();
    ctx.strokeStyle = "rgba(255,255,255,.7)";
    ctx.beginPath();
    ctx.moveTo(d[3][0] + 10 * cam.zoom, d[3][1]);
    ctx.lineTo(d[0][0], d[0][1] + 8 * cam.zoom);
    ctx.stroke();
  }
}

function puffs(ctx, cam, x, y, colour, t, n = 4) {
  for (let i = 0; i < n; i++) {
    const ph = t / 1300 + i * 1.7 + x * 0.9 + y * 0.6;
    const [cx, cy] = cam.toScreen(x + 0.25 * Math.sin(ph), y + 0.25 * Math.cos(ph * 1.3), 10 + 6 * Math.sin(ph * 0.7));
    ctx.fillStyle = colour;
    ctx.beginPath();
    ctx.ellipse(cx, cy, 15 * cam.zoom, 9 * cam.zoom, 0, 0, Math.PI * 2);
    ctx.fill();
  }
}

// A label in a small drafted box: square corners and a soot hairline round the fill.
function label(ctx, x, y, text, colour, size, bg) {
  ctx.font = `600 ${size * 1.08}px ${FONT_LABEL}`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  if (bg) {
    const w = ctx.measureText(text).width + size * 0.9;
    const h = size * 1.5;
    ctx.fillStyle = bg;
    ctx.fillRect(x - w / 2, y - h / 2, w, h);
    ctx.strokeStyle = "rgba(30,32,35,.75)";
    ctx.lineWidth = 1;
    ctx.strokeRect(Math.round(x - w / 2) + 0.5, Math.round(y - h / 2) + 0.5, Math.round(w) - 1, Math.round(h) - 1);
  }
  ctx.fillStyle = colour;
  ctx.fillText(text, x, y + 0.5);
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

const CONSOLE_INFO = {
  C: { name: "DRILL", colour: "#5fb07f", sprite: "console_drill" },
  V: { name: "GRAVITY", colour: "#7fb4cc", sprite: "console_gravity" },
  P: { name: "POWER", colour: "#d1a643", sprite: "console_power" },
  K: { name: "DOORS", colour: "#cc8552", sprite: "console_doors" },
  $: { name: "SALVAGE", colour: "#c9a447", sprite: "console_cache" }, // O3: optional, pays if carried out
  T: { name: "TRANSMITTER", colour: "#a982c4", sprite: "console_transmitter" }, // O4: one crew member's side job
};

// O3, O4: a side-job console is done once its cache is taken or the transmitter planted.
function sideJobDone(scene, g, x, y) {
  const env = scene.view.env;
  if (g === "$") return !!(env.caches || []).find((c) => c.pos[0] === x && c.pos[1] === y && c.taken_by);
  if (g === "T") return !env.transmitter || !!env.transmitter.planted_by;
  return false;
}

function drawTile(ctx, cam, scene, x, y, t) {
  const g = scene.view.grid[y][x];
  const seen = scene.view.visible[y][x] === "1";
  const dim = seen ? 0 : -0.55;
  const s = cam.zoom;
  const dark = !seen;
  if (g === "#") {
    const h = wallHeight(scene, cam, x, y);
    if (drawSprite(ctx, cam, h === WALL_H ? "wall" : "wall_low", x, y, { dim: dark })) return;
    block(ctx, cam, x, y, h, fog("#d6d0c1", dim), fog("#80868c", dim), fog("#34383d", dim));
  } else if (g === "+" || g === "'") {
    const h = wallHeight(scene, cam, x, y);
    const id = scene.doorAt.get(`${x},${y}`);
    const known = scene.view.env.doors[id];
    const open = g === "'";
    const name = (open ? "door_open" : "door_closed") + (h === WALL_H ? "" : "_low");
    const drawn = drawSprite(ctx, cam, name, x, y, { orient: runsAlong(scene, x, y), dim: dark });
    if (drawn) {
      // the label below still applies
    } else if (open) {
      // door slid open: posts on the threshold
      const d = diamond(cam, x, y);
      ctx.strokeStyle = fog("#c9a46a", dim);
      ctx.lineWidth = 3 * s;
      poly(ctx, d);
      ctx.stroke();
      block(ctx, cam, x - 0.0, y - 0.0, 3, fog("#c9a46a", dim), fog("#8a6a3c", dim), fog("#4a3a24", dim), 0.6);
    } else {
      const top = block(ctx, cam, x, y, h, fog("#c9a46a", dim), fog("#8a6a3c", dim), fog("#4a3a24", dim));
      if (h === WALL_H) {
        // hazard stripe across the panel
        const b = diamond(cam, x, y, h * 0.45);
        ctx.strokeStyle = fog("#1e2023", dim);
        ctx.lineWidth = 3 * s;
        ctx.beginPath();
        ctx.moveTo(b[3][0], b[3][1]);
        ctx.lineTo(b[2][0], b[2][1]);
        ctx.lineTo(b[1][0], b[1][1]);
        ctx.stroke();
      }
      void top;
    }
    if (id && (scene.hoverKey === `${x},${y}` || scene.showLabels)) {
      const [cx, cy] = cam.toScreen(x, y, (open ? 10 : h) + 12);
      label(ctx, cx, cy, `${id}${known && known.open === null ? "?" : ""}`, "#f4efe3", 10 * Math.max(1, s), "rgba(30,32,35,.85)");
    }
  } else if (g === "W" || g === "=") {
    const h = wallHeight(scene, cam, x, y);
    const name = (g === "=" ? "window_sealed" : "window") + (h === WALL_H ? "" : "_low");
    if (drawSprite(ctx, cam, name, x, y, { orient: runsAlong(scene, x, y), dim: dark })) return;
    if (g === "=") block(ctx, cam, x, y, h, fog("#c8ccc9", dim), fog("#7c868c", dim), fog("#3b4248", dim));
    else block(ctx, cam, x, y, h, fog("#cdebf0", dim), fog("#79aeb9", dim), fog("#2b4a53", dim), 0.8);
  } else if (g === "^") {
    // X5: jagged stubs of the blown wall on either side of the gap
    const along = runsAlong(scene, x, y);
    const h = wallHeight(scene, cam, x, y) === WALL_H ? 26 : 12;
    for (const sgn of [-1, 1]) {
      const sx = x + (along === 0 ? sgn * 0.38 : 0), sy = y + (along === 1 ? sgn * 0.38 : 0);
      blockAt(ctx, cam, sx, sy, 0.22, h * (sgn < 0 ? 1 : 0.7), fog("#d6d0c1", dim), fog("#80868c", dim), fog("#34383d", dim));
    }
  } else if (g === "X") {
    // broken window or blown hull: a hole to space, with a red rim and stars
    const d = diamond(cam, x, y, 2);
    ctx.fillStyle = "#02030a";
    poly(ctx, d);
    ctx.fill();
    ctx.strokeStyle = `rgba(255,70,70,${0.6 + 0.4 * Math.sin(t / 200)})`;
    ctx.lineWidth = 2.5 * s;
    ctx.stroke();
    ctx.fillStyle = "#fff";
    for (let i = 0; i < 4; i++) ctx.fillRect(d[0][0] - 10 * s + i * 6 * s, d[0][1] + 6 * s + (i % 2) * 5 * s, 1.5, 1.5);
    if (scene.windowAt && scene.windowAt.has(`${x},${y}`)) drawSprite(ctx, cam, "window_broken", x, y, { orient: runsAlong(scene, x, y), dim: dark });
    else {
      // X6: torn hull plating around the hole
      for (let i = 0; i < 6; i++) {
        const a = (i / 6) * Math.PI * 2 + 0.4;
        const [px, py] = cam.toScreen(x + 0.42 * Math.cos(a), y + 0.42 * Math.sin(a), 2);
        ctx.fillStyle = fog("#8b9197", dim - 0.15);
        ctx.beginPath();
        ctx.moveTo(px, py - 10 * s);
        ctx.lineTo(px + 5 * s, py);
        ctx.lineTo(px - 4 * s, py + 2 * s);
        ctx.closePath();
        ctx.fill();
      }
    }
  } else if (g === "~") {
    const h = wallHeight(scene, cam, x, y);
    const p = scene.pipeAt.get(`${x},${y}`);
    const broken = p && scene.view.env.pipes[p] && scene.view.env.pipes[p].broken;
    const name = (broken ? "pipe_broken" : "pipe") + (h === WALL_H ? "" : "_low");
    if (drawSprite(ctx, cam, name, x, y, { dim: dark })) {
      if (broken && seen) puffs(ctx, cam, x, y, "rgba(220,245,255,.35)", t, 3);
      return;
    }
    block(ctx, cam, x, y, h, fog("#d6d0c1", dim), fog("#80868c", dim), fog("#34383d", dim));
    const a = cam.toScreen(x - 0.5, y, h * 0.55);
    const b2 = cam.toScreen(x, y + 0.5, h * 0.55);
    const c = cam.toScreen(x + 0.5, y, h * 0.55);
    ctx.strokeStyle = fog(broken ? "#6f9aa3" : "#8fcbd6", dim);
    ctx.lineWidth = 5 * s;
    ctx.beginPath();
    ctx.moveTo(a[0], a[1]);
    ctx.lineTo(b2[0], b2[1]);
    ctx.lineTo(c[0], c[1]);
    ctx.stroke();
    if (broken && seen) puffs(ctx, cam, x, y, "rgba(220,245,255,.35)", t, 3);
  } else if (g === "_") {
    // low wall: cover (K1) that shots and sight pass over
    if (drawSprite(ctx, cam, "low_wall", x, y, { orient: runsAlong(scene, x, y), dim: dark })) return;
    block(ctx, cam, x, y, 12, fog("#c9c3b4", dim), fog("#767c82", dim), fog("#30343a", dim));
  } else if (CONSOLE_INFO[g]) {
    const ci = CONSOLE_INFO[g];
    const done = (g === "C" && scene.view.env.objective_done) || sideJobDone(scene, g, x, y);
    const col = done ? "#8b9197" : ci.colour;
    const sprite = ci.sprite + (done ? "_done" : "");
    if (!drawSprite(ctx, cam, sprite, x, y, { dim: dark })) {
      block(ctx, cam, x, y, 14, fog(col, dim - 0.1), fog(col, dim - 0.45), fog(col, dim - 0.6));
    }
    if (seen || g === "C") {
      const [cx, cy] = cam.toScreen(x, y, 14);
      const glow = ctx.createRadialGradient(cx, cy, 1, cx, cy, 26 * s);
      glow.addColorStop(0, col + "aa");
      glow.addColorStop(1, col + "00");
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(cx, cy, 26 * s, 0, Math.PI * 2);
      ctx.fill();
    }
    if (g === "C" && !done) {
      // objective beacon
      const [cx, cy] = cam.toScreen(x, y, 14);
      const pulse = (t / 1400) % 1;
      ctx.strokeStyle = `rgba(95,176,127,${1 - pulse})`;
      ctx.lineWidth = 2 * s;
      ctx.beginPath();
      ctx.ellipse(cx, cy + 8 * s, (10 + 30 * pulse) * s, (5 + 15 * pulse) * s, 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = "rgba(95,176,127,.22)";
      ctx.fillRect(cx - 3 * s, cy - 90 * s, 6 * s, 90 * s);
    }
    const [lx, ly] = cam.toScreen(x, y, 14 + (g === "C" && !done ? 100 : 22));
    label(ctx, lx, ly, g === "C" && !done ? "OBJECTIVE: DRILL" : ci.name, INK, 9.5 * Math.max(1, s), col);
  }
}

function drawObject(ctx, cam, scene, o, t) {
  const [x, y] = o.pos;
  const s = cam.zoom;
  const seen = scene.view.visible[Math.round(y)][Math.round(x)] === "1";
  const dim = seen ? 0 : -0.5;
  ctx.globalAlpha = o.alpha ?? 1;
  if (drawSprite(ctx, cam, o.kind, x, y, { dim: !seen, z: o.lift || 0 })) {
    if (o.kind === "grenade") {
      const [cx, cy] = cam.toScreen(x, y, 9 + (o.lift || 0));
      ctx.fillStyle = Math.sin(t / 90) > 0 ? "#ff3b3b" : "#550000";
      ctx.beginPath();
      ctx.arc(cx, cy, 2 * s, 0, Math.PI * 2);
      ctx.fill();
    } else if (o.kind === "decoy") {
      const [cx, cy] = cam.toScreen(x, y, 4);
      const p = (t / 700) % 1;
      ctx.strokeStyle = `rgba(201,160,255,${1 - p})`;
      ctx.beginPath();
      ctx.ellipse(cx, cy, 30 * p * s, 15 * p * s, 0, 0, Math.PI * 2);
      ctx.stroke();
    }
  } else if (o.kind === "kiosk") {
    // a colony base counter (web/js/colony.js) with a lit screen in its point's colour
    const col = o.colour || "#5fd3e6";
    blockAt(ctx, cam, x, y, 0.4, 18, fog("#b9b4a6", dim), fog("#6d7278", dim), fog("#2f3337", dim));
    const [cx, cy] = cam.toScreen(x, y, 26);
    const glow = ctx.createRadialGradient(cx, cy, 1, cx, cy, 20 * s);
    glow.addColorStop(0, col + "cc");
    glow.addColorStop(1, col + "00");
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(cx, cy, 20 * s, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = col;
    ctx.fillRect(cx - 7 * s, cy - 5 * s, 14 * s, 8 * s);
  } else if (o.kind === "crate") {
    blockAt(ctx, cam, x, y, 0.36, 16, fog("#c4a77a", dim), fog("#7d6443", dim), fog("#3e3122", dim));
  } else if (o.kind === "canister") {
    const [cx, cy] = cam.toScreen(x, y, 0);
    ctx.fillStyle = fog("#e4ddcd", dim);
    roundRect(ctx, cx - 7 * s, cy - 22 * s, 14 * s, 22 * s, 6 * s);
    ctx.fill();
    ctx.fillStyle = fog("#c07a24", dim);
    ctx.fillRect(cx - 7 * s, cy - 14 * s, 14 * s, 4 * s);
  } else if (o.kind === "grenade") {
    const [cx, cy] = cam.toScreen(x, y, 5 + (o.lift || 0));
    ctx.fillStyle = "#222";
    ctx.beginPath();
    ctx.arc(cx, cy, 5 * s, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = Math.sin(t / 90) > 0 ? "#ff3b3b" : "#550000";
    ctx.beginPath();
    ctx.arc(cx, cy - 4 * s, 2 * s, 0, Math.PI * 2);
    ctx.fill();
  } else if (o.kind === "charge") {
    drawCharge(ctx, cam, x, y, t, o.urgent);
  } else if (o.kind === "decoy") {
    const [cx, cy] = cam.toScreen(x, y, 4);
    ctx.fillStyle = "#c9a0ff";
    ctx.fillRect(cx - 4 * s, cy - 6 * s, 8 * s, 8 * s);
    const p = (t / 700) % 1;
    ctx.strokeStyle = `rgba(201,160,255,${1 - p})`;
    ctx.beginPath();
    ctx.ellipse(cx, cy, 30 * p * s, 15 * p * s, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
}

// X2: a breach charge stuck on a wall, high enough to show over the wall top.
function drawCharge(ctx, cam, x, y, t, urgent) {
  const s = cam.zoom;
  const [cx, cy] = cam.toScreen(x, y, 30);
  const p = (t / (urgent ? 380 : 900)) % 1;
  ctx.strokeStyle = `rgba(255,120,40,${0.9 * (1 - p)})`;
  ctx.lineWidth = 2 * s;
  ctx.beginPath();
  ctx.ellipse(cx, cy + 4 * s, (8 + 26 * p) * s, (4 + 13 * p) * s, 0, 0, Math.PI * 2);
  ctx.stroke();
  ctx.fillStyle = "#2b2b2b";
  roundRect(ctx, cx - 9 * s, cy - 7 * s, 18 * s, 13 * s, 2.5 * s);
  ctx.fill();
  ctx.fillStyle = "#ffab40";
  ctx.fillRect(cx - 7 * s, cy - 5 * s, 14 * s, 4 * s);
  ctx.fillStyle = "#c62828";
  ctx.fillRect(cx - 7 * s, cy + 1 * s, 14 * s, 3 * s);
  const on = Math.sin(t / (urgent ? 70 : 160)) > 0;
  ctx.fillStyle = on ? "#ff3b3b" : "#4a0000";
  ctx.beginPath();
  ctx.arc(cx + 5 * s, cy - 10 * s, 2.4 * s, 0, Math.PI * 2);
  ctx.fill();
  if (on) {
    ctx.fillStyle = "rgba(255,60,60,.35)";
    ctx.beginPath();
    ctx.arc(cx + 5 * s, cy - 10 * s, 6 * s, 0, Math.PI * 2);
    ctx.fill();
  }
}

// A smaller block centred on (x, y), `frac` of a square wide.
function blockAt(ctx, cam, x, y, frac, hgt, top, left, right) {
  const s = cam.zoom;
  const [cx, cy] = cam.toScreen(x, y, 0);
  const hw = (TW / 2) * frac * 2 * s / 2, hh = (TH / 2) * frac * 2 * s / 2;
  const H = hgt * s;
  const B = [[cx, cy - hh], [cx + hw, cy], [cx, cy + hh], [cx - hw, cy]];
  const T = B.map(([a, b]) => [a, b - H]);
  ctx.fillStyle = left;
  poly(ctx, [T[3], T[2], B[2], B[3]]);
  ctx.fill();
  ctx.fillStyle = right;
  poly(ctx, [T[2], T[1], B[1], B[2]]);
  ctx.fill();
  ctx.fillStyle = top;
  poly(ctx, T);
  ctx.fill();
}

export function drawUnit(ctx, cam, scene, u, t) {
  const [x, y] = u.pos;
  const s = cam.zoom;
  const [cx, cy] = cam.toScreen(x, y, 0);
  const guard = u.side === "guard";
  const dead = u.status === "dead";
  ctx.globalAlpha = u.alpha ?? 1;
  if (u.topple !== undefined && !dead) return drawTopple(ctx, cam, scene, u, t);
  const look = guard ? "guard" : u.role ? `crew_${u.role}` : null;
  if (dead && look && drawSprite(ctx, cam, `${look}_dead`, x, y)) {
    ctx.globalAlpha = 1;
    return;
  }
  if (dead) {
    ctx.fillStyle = "rgba(0,0,0,.35)";
    ctx.beginPath();
    ctx.ellipse(cx, cy, 16 * s, 7 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = guard ? "#6e3128" : "#3e6a73";
    ctx.beginPath();
    ctx.ellipse(cx + 2 * s, cy - 2 * s, 13 * s, 5 * s, -0.4, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalAlpha = 1;
    return;
  }
  // footsteps: a quick lift each stride; a hop (planning feedback) is a squash-and-stretch jump
  const hop = u.hop ?? 1;
  const hopLift = hop < 1 ? Math.sin(Math.PI * Math.min(1, hop / 0.6)) * 9 : 0;
  const bob = (u.moving ? Math.pow(Math.abs(Math.sin(t / 75)), 0.6) * 3 : 0) * s + hopLift * s;
  // selection ring, scaling in with a little overshoot when picked
  if (u.selected) {
    const rk = u.selK === undefined ? 1 : 0.6 + 0.4 * backOut(u.selK, 2.6);
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 2.5 * s;
    ctx.beginPath();
    ctx.ellipse(cx, cy, 20 * s * rk, 10 * s * rk, 0, 0, Math.PI * 2);
    ctx.stroke();
    ctx.strokeStyle = "rgba(255,255,255,.35)";
    ctx.beginPath();
    ctx.ellipse(cx, cy, (24 + 3 * Math.sin(t / 250)) * s, (12 + 1.5 * Math.sin(t / 250)) * s, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
  if (u.tagged) {
    ctx.strokeStyle = "#ff6bd6";
    ctx.lineWidth = 2 * s;
    ctx.setLineDash([4 * s, 3 * s]);
    ctx.beginPath();
    ctx.ellipse(cx, cy, 20 * s, 10 * s, 0, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  if (guard && (u.role === "suppressor" || u.role === "breacher")) {
    ctx.strokeStyle = u.role === "suppressor" ? "rgba(255,158,68,.85)" : "rgba(255,77,136,.85)";
    ctx.lineWidth = 2.2 * s;
    ctx.beginPath();
    ctx.ellipse(cx, cy, 17 * s, 8.5 * s, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.fillStyle = "rgba(0,0,0,.4)";
  ctx.beginPath();
  ctx.ellipse(cx, cy, 12 * s, 6 * s, 0, 0, Math.PI * 2);
  ctx.fill();
  const body = u.body || (guard ? (GUARD_ROLE_BODY[u.role] || GUARD_BODY) : CREW_BODY);
  const by = cy - bob;
  // B1: stance. Crouching squashes the figure; prone lays it flat along the floor.
  const stance = u.stance || "stand";
  let top = 56;
  if (stance === "prone") {
    top = 24;
    const lean = -0.42;
    ctx.save();
    ctx.translate(cx, by - 5 * s);
    ctx.rotate(lean);
    ctx.fillStyle = shade(body, -0.55);
    ctx.fillRect(4 * s, -3 * s, 12 * s, 6 * s); // legs
    ctx.fillStyle = body;
    roundRect(ctx, -10 * s, -5 * s, 16 * s, 10 * s, 4 * s); // torso
    ctx.fill();
    ctx.fillStyle = guard ? "#3a2224" : "#e8d2b8";
    ctx.beginPath();
    ctx.arc(-14 * s, -1 * s, 5.5 * s, 0, Math.PI * 2); // head
    ctx.fill();
    ctx.fillStyle = guard ? "#ff8f6b" : "rgba(160,230,255,.9)";
    ctx.fillRect(-19 * s, -3 * s, 5 * s, 3 * s);
    if (u.status === "wounded") {
      ctx.strokeStyle = `rgba(255,60,60,${0.55 + 0.45 * Math.sin(t / 160)})`;
      ctx.lineWidth = 2 * s;
      roundRect(ctx, -21 * s, -8 * s, 39 * s, 16 * s, 6 * s);
      ctx.stroke();
    }
    if (u.flash) hitFlash(ctx, 0, 0, s, u.flash);
    ctx.restore();
  } else {
    const f = stance === "crouch" ? 0.7 : 1;
    top = 56 * f + (f < 1 ? 4 : 0);
    // squash on landing, stretch at the top of a hop
    let sqx = 1, sqy = 1;
    if (hop < 1) {
      const land = hop > 0.6 ? Math.sin(Math.PI * (hop - 0.6) / 0.4) : 0;
      const air = hop <= 0.6 ? Math.sin(Math.PI * hop / 0.6) : 0;
      sqx = 1 + 0.14 * land - 0.06 * air;
      sqy = 1 - 0.14 * land + 0.08 * air;
    }
    // lean into the direction of travel
    let lean = 0;
    if (u.vel) {
      const [ax] = cam.toScreen(0, 0, 0), [bx] = cam.toScreen(u.vel[0], u.vel[1], 0);
      lean = Math.max(-0.12, Math.min(0.12, (bx - ax) / (TW * s) * 0.9));
    }
    ctx.save();
    ctx.translate(cx, cy);
    if (lean) ctx.transform(1, 0, lean, 1, 0, 0);
    ctx.translate(0, by - cy);
    ctx.scale((f < 1 ? 1.08 : 1) * sqx, f * sqy);
    ctx.translate(-cx, -by);
    // the sprite takes the same squash as the drawn figure
    if (!(look && drawSprite(ctx, cam, look, x, y, { z: bob / s }))) {
      // legs
      ctx.fillStyle = shade(body, -0.55);
      ctx.fillRect(cx - 6 * s, by - 12 * s, 5 * s, 12 * s);
      ctx.fillRect(cx + 1 * s, by - 12 * s, 5 * s, 12 * s);
      // torso
      ctx.fillStyle = body;
      roundRect(ctx, cx - 9 * s, by - 31 * s, 18 * s, 21 * s, 5 * s);
      ctx.fill();
      ctx.fillStyle = shade(body, -0.3);
      ctx.fillRect(cx - 9 * s, by - 16 * s, 18 * s, 3 * s);
      // head / helmet
      ctx.fillStyle = guard ? "#3a2224" : "#e8d2b8";
      ctx.beginPath();
      ctx.arc(cx, by - 37 * s, 7 * s, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = guard ? "#ff8f6b" : "rgba(160,230,255,.9)";
      ctx.fillRect(cx - 5 * s, by - 39 * s, 10 * s, 3.5 * s);
    }
    if (u.status === "wounded") {
      ctx.strokeStyle = `rgba(255,60,60,${0.55 + 0.45 * Math.sin(t / 160)})`;
      ctx.lineWidth = 2 * s;
      roundRect(ctx, cx - 10 * s, by - 46 * s, 20 * s, 46 * s, 7 * s);
      ctx.stroke();
    }
    if (u.flash) hitFlash(ctx, cx, by - 24 * s, s, u.flash);
    ctx.restore();
  }
  // badge above the head
  const gLetter = guard ? (GUARD_ROLE_LETTER[u.role] || "") : "";
  const badge = u.badge ?? (guard ? `${gLetter}${u.label}` : ROLE_LETTER[u.role] || u.glyph);
  const bc = u.badgeColour || (guard ? (GUARD_ROLE_COLOUR[u.role] || "#ffb3b3") : ROLE_COLOUR[u.role] || "#fff");
  const [lx, ly] = [cx, by - top * s];
  const br = (badge.length > 1 ? 10 : 8.5) * Math.max(1, s);
  ctx.fillStyle = "rgba(244,239,227,.95)";
  ctx.beginPath();
  ctx.arc(lx, ly, br, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = bc;
  ctx.lineWidth = 2;
  ctx.stroke();
  label(ctx, lx, ly, badge, bc, (badge.length > 1 ? 9 : 10) * Math.max(1, s));
  // F4: stunned by a flashbang: small stars circle the badge
  if (u.stunned > 0 && u.status !== "dead") {
    for (let i = 0; i < 3; i++) {
      const ang = t / 260 + (i * Math.PI * 2) / 3;
      const sx = lx + Math.cos(ang) * (br + 7 * s), sy = ly - 4 * s + Math.sin(ang) * (br + 7 * s) * 0.45;
      label(ctx, sx, sy, "✺", "#3f8fa1", 9 * Math.max(1, s));
    }
  }
  // health pips (none for colony base people)
  const maxHp = u.max_hp ?? 2;
  const hp = u.hp ?? (u.status === "wounded" ? 1 : maxHp);
  const pipW = Math.min(8, 24 / maxHp) * s;
  const gap = 2 * s;
  const x0 = lx - (maxHp * pipW + (maxHp - 1) * gap) / 2;
  for (let i = 0; i < (u.noPips ? 0 : maxHp); i++) {
    ctx.fillStyle = i < hp ? (hp > 1 ? "#3d7a4f" : "#a3372c") : "rgba(30,32,35,.2)";
    ctx.fillRect(x0 + i * (pipW + gap), ly + 11 * Math.max(1, s), pipW, 3 * s);
  }
  ctx.globalAlpha = 1;
}

// A white burst over a unit that has just been hit.
function hitFlash(ctx, cx, cy, s, k) {
  const prev = ctx.globalCompositeOperation;
  ctx.globalCompositeOperation = "lighter";
  const g = ctx.createRadialGradient(cx, cy, 1, cx, cy, 30 * s);
  g.addColorStop(0, `rgba(255,255,255,${0.95 * k})`);
  g.addColorStop(0.5, `rgba(255,235,220,${0.55 * k})`);
  g.addColorStop(1, "rgba(255,200,200,0)");
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.ellipse(cx, cy, 22 * s, 32 * s, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.globalCompositeOperation = prev;
}

// A killed unit falling: the standing figure tips over about its feet, then the body lands.
function drawTopple(ctx, cam, scene, u, t) {
  const s = cam.zoom;
  const [cx, cy] = cam.toScreen(u.pos[0], u.pos[1], 0);
  const k = u.topple;
  const fall = k * k;                       // accelerates like a fall
  const side = u.side === "guard" ? 1 : -1;
  const a = (u.alpha ?? 1);
  ctx.save();
  ctx.globalAlpha = a * (1 - 0.6 * k);
  ctx.translate(cx, cy);
  ctx.rotate(side * fall * 1.35);
  ctx.translate(-cx, -cy);
  drawUnit(ctx, cam, scene, { ...u, topple: undefined, selected: false, moving: false, vel: null, flash: Math.max(u.flash || 0, 0) }, t);
  ctx.restore();
  // the body fades in underneath as the figure goes down
  ctx.save();
  ctx.globalAlpha = 1;
  drawUnit(ctx, cam, scene, { ...u, topple: undefined, status: "dead", alpha: a * fall, selected: false }, t);
  ctx.restore();
  ctx.globalAlpha = 1;
}

function drawGhost(ctx, cam, g, t) {
  const [cx, cy] = cam.toScreen(g.pos[0], g.pos[1], 0);
  const s = cam.zoom;
  const h = g.stance === "prone" ? 18 * s : g.stance === "crouch" ? 31 * s : 44 * s;
  ctx.globalAlpha = g.alpha ?? 0.45;
  if (g.fill) {
    ctx.fillStyle = g.fill;
    roundRect(ctx, cx - 9 * s, cy - h, 18 * s, h, 7 * s);
    ctx.fill();
  }
  ctx.strokeStyle = g.colour;
  ctx.lineWidth = (g.bold ? 2.6 : 2) * s;
  ctx.setLineDash([4 * s, 3 * s]);
  roundRect(ctx, cx - 9 * s, cy - h, 18 * s, h, 7 * s);
  ctx.stroke();
  ctx.setLineDash([]);
  if (g.text) label(ctx, cx, cy - h * 0.5, g.text, g.colour, 11 * Math.max(1, s));
  if (g.sub) label(ctx, cx, cy - h - 10 * s, g.sub, "#0b1220", 9 * Math.max(1, s), g.colour);
  ctx.globalAlpha = 1;
  void t;
}

function drawLastKnown(ctx, cam, lk, turn) {
  const [cx, cy] = cam.toScreen(lk.pos[0], lk.pos[1], 0);
  const s = cam.zoom;
  const age = Math.max(0, turn - lk.turn);
  ctx.globalAlpha = Math.max(0.25, 0.7 - age * 0.15);
  ctx.strokeStyle = "#a8402f";
  ctx.lineWidth = 2 * s;
  ctx.setLineDash([4 * s, 3 * s]);
  roundRect(ctx, cx - 9 * s, cy - 44 * s, 18 * s, 44 * s, 7 * s);
  ctx.stroke();
  ctx.setLineDash([]);
  label(ctx, cx, cy - 24 * s, "?", "#a8402f", 16 * Math.max(1, s));
  label(ctx, cx, cy - 54 * s, `${lk.id.replace(/^g/, "")} · ${age ? age + "t ago" : "now"}`, "#f4efe3", 9 * Math.max(1, s), "rgba(120,46,34,.88)");
  ctx.globalAlpha = 1;
}

function markSquare(ctx, cam, x, y, fill, stroke, lw = 2) {
  const d = diamond(cam, x, y);
  poly(ctx, d);
  if (fill) { ctx.fillStyle = fill; ctx.fill(); }
  if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw * cam.zoom; ctx.stroke(); }
}

function pathLine(ctx, cam, pts, colour, width, dash, z = 2) {
  if (pts.length < 2) return;
  ctx.strokeStyle = colour;
  ctx.lineWidth = width * cam.zoom;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.setLineDash(dash ? dash.map((d) => d * cam.zoom) : []);
  ctx.beginPath();
  pts.forEach((p, i) => {
    const [sx, sy] = cam.toScreen(p[0], p[1], z);
    i ? ctx.lineTo(sx, sy) : ctx.moveTo(sx, sy);
  });
  ctx.stroke();
  ctx.setLineDash([]);
}

function arrowHead(ctx, cam, from, to, colour, z = 2) {
  const [ax, ay] = cam.toScreen(from[0], from[1], z);
  const [bx, by] = cam.toScreen(to[0], to[1], z);
  const ang = Math.atan2(by - ay, bx - ax);
  const L = 10 * cam.zoom;
  ctx.fillStyle = colour;
  ctx.beginPath();
  ctx.moveTo(bx, by);
  ctx.lineTo(bx - L * Math.cos(ang - 0.45), by - L * Math.sin(ang - 0.45));
  ctx.lineTo(bx - L * Math.cos(ang + 0.45), by - L * Math.sin(ang + 0.45));
  ctx.closePath();
  ctx.fill();
}

export function draw(ctx, cam, scene, w, h, t) {
  const { info, view } = scene;
  ctx.save();
  background(ctx, w, h);
  // camera feel: trauma shake (feel.js) and a brief settle after a rotation, about the centre
  const sx = cam.shakeX || 0, sy = cam.shakeY || 0, sr = cam.shakeRot || 0, sc = cam.settle || 1;
  if (sx || sy || sr || sc !== 1) {
    ctx.translate(w / 2 + sx, h / 2 + sy);
    ctx.rotate(sr);
    ctx.scale(sc, sc);
    ctx.translate(-w / 2, -h / 2);
  }

  // order squares back to front
  const order = [];
  for (let y = 0; y < info.height; y++) for (let x = 0; x < info.width; x++) order.push([x, y, cam.depth(x, y)]);
  order.sort((a, b) => a[2] - b[2] || a[0] - b[0]);

  castShadow(ctx, cam, scene);
  // 1. floors
  for (const [x, y] of order) if (!TALL.has(view.grid[y][x]) || view.grid[y][x] === "X") drawFloor(ctx, cam, scene, x, y);

  // 2. floor overlays: noise, marks, plan paths
  for (const m of view.markers) {
    const [x0, y0, x1, y1] = m.area;
    const fresh = m.turn === view.turn - 1 || m.turn === view.turn;
    const a = fresh ? 0.28 + 0.12 * Math.sin(t / 300) : 0.12;
    for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
      if (x < 0 || y < 0 || x >= info.width || y >= info.height) continue;
      if (TALL.has(view.grid[y][x])) continue;
      markSquare(ctx, cam, x, y, `rgba(255,176,32,${a})`, null);
    }
    const [cx, cy] = cam.toScreen((x0 + x1) / 2, (y0 + y1) / 2, 4);
    label(ctx, cx, cy, `${m.noise}?`, "#2a1800", 10 * Math.max(1, cam.zoom), `rgba(255,190,70,${fresh ? 0.9 : 0.5})`);
  }
  for (const [k, m] of scene.marks) {
    const [x, y] = k.split(",").map(Number);
    markSquare(ctx, cam, x, y, m.fill, m.stroke, m.lw || 2);
  }
  for (const p of scene.paths) {
    pathLine(ctx, cam, p.pts, "rgba(0,0,0,.45)", (p.width || 4) + 3, p.dash);
    pathLine(ctx, cam, p.pts, p.colour, p.width || 4, p.dash);
    if (p.arrow && p.pts.length > 1) arrowHead(ctx, cam, p.pts[p.pts.length - 2], p.pts[p.pts.length - 1], p.colour);
  }

  // 3. tall things back to front
  const items = [];
  for (const [x, y, d] of order) {
    const g = view.grid[y][x];
    if (TALL.has(g) || "'CVPK_^$T".includes(g)) items.push([d, 0, () => drawTile(ctx, cam, scene, x, y, t)]);
    if (view.visible[y][x] === "1" && (g === "%" || g === ",")) {
      items.push([d + 0.4, 2, () => puffs(ctx, cam, x, y, g === "%" ? "rgba(230,240,255,.28)" : "rgba(210,180,130,.30)", t)]);
    }
  }
  for (const o of scene.objects) items.push([cam.depth(o.pos[0], o.pos[1]) + 0.1, 1, () => drawObject(ctx, cam, scene, o, t)]);
  for (const lk of scene.lastKnown) items.push([cam.depth(lk.pos[0], lk.pos[1]) + 0.15, 1, () => drawLastKnown(ctx, cam, lk, view.turn)]);
  for (const g of scene.ghosts) items.push([cam.depth(g.pos[0], g.pos[1]) + 0.18, 1, () => drawGhost(ctx, cam, g, t)]);
  for (const u of scene.units) items.push([cam.depth(u.pos[0], u.pos[1]) + 0.2, 1, () => drawUnit(ctx, cam, scene, u, t)]);
  items.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  for (const [, , f] of items) f();

  // 4. lines in the air: shots, overwatch lanes, throws
  for (const l of scene.lines) {
    pathLine(ctx, cam, l.pts, "rgba(0,0,0,.4)", (l.width || 2.5) + 2, l.dash, l.z ?? 22);
    pathLine(ctx, cam, l.pts, l.colour, l.width || 2.5, l.dash, l.z ?? 22);
    if (l.endMark) {
      const e = l.pts[l.pts.length - 1];
      const [ex, ey] = cam.toScreen(e[0], e[1], l.z ?? 22);
      ctx.strokeStyle = l.colour;
      ctx.lineWidth = 2.5 * cam.zoom;
      const r = 6 * cam.zoom;
      ctx.beginPath();
      ctx.moveTo(ex - r, ey - r); ctx.lineTo(ex + r, ey + r);
      ctx.moveTo(ex + r, ey - r); ctx.lineTo(ex - r, ey + r);
      ctx.stroke();
    }
  }
  for (const b of scene.badges) {
    const [bx, by] = cam.toScreen(b.pos[0], b.pos[1], b.z ?? 6);
    label(ctx, bx, by, b.text, b.ink || "#0b0f18", 10 * Math.max(1, cam.zoom), b.colour);
  }

  // 5. playback effects
  if (scene.fx) drawFx(ctx, cam, scene.fx);

  // 6. planning feedback: ripples where actions were placed
  for (const b of scene.bursts || []) {
    const [cx, cy] = cam.toScreen(b.pos[0], b.pos[1], 1);
    const e = 1 - (1 - b.k) * (1 - b.k);
    ctx.strokeStyle = b.colour;
    ctx.globalAlpha = 1 - b.k;
    ctx.lineWidth = (3 - 2 * b.k) * cam.zoom;
    for (const lag of [0, 0.25]) {
      const r = Math.max(0, e - lag);
      if (r <= 0) continue;
      ctx.beginPath();
      ctx.ellipse(cx, cy, (6 + 34 * r) * cam.zoom, (3 + 17 * r) * cam.zoom, 0, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }

  // 7. hover: the cursor glides between squares; a refused click flashes it red and wobbles it
  const hv = scene.hoverDraw || scene.hover;
  if (hv) {
    const deny = scene.hoverDeny || 0;
    const wob = deny ? Math.sin(deny * Math.PI * 6) * deny * 0.12 : 0;
    const pulse = 2.5 + 0.6 * Math.sin(t / 180);
    markSquare(ctx, cam, hv[0] + wob, hv[1] - wob, deny ? `rgba(255,60,60,${0.18 * deny})` : null,
      deny ? `rgba(255,80,80,${0.5 + 0.5 * deny})` : scene.hoverColour || "rgba(255,255,255,.9)", pulse);
  }
  ctx.restore();
}

function drawFx(ctx, cam, fx) {
  const s = cam.zoom;
  for (const tr of fx.tracers) {
    const a = tr.a;
    if (a <= 0) continue;
    const [x0, y0] = cam.toScreen(tr.from[0], tr.from[1], 24);
    const [x1, y1] = cam.toScreen(tr.to[0], tr.to[1], 22);
    const k = tr.progress;
    const hx = x0 + (x1 - x0) * k, hy = y0 + (y1 - y0) * k;
    ctx.strokeStyle = `rgba(255,${tr.colour === "watch" ? 140 : 235},${tr.colour === "watch" ? 40 : 120},${a})`;
    ctx.lineWidth = 3 * s;
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(hx, hy);
    ctx.stroke();
    ctx.fillStyle = `rgba(255,255,220,${a})`;
    ctx.beginPath();
    ctx.arc(hx, hy, 4 * s, 0, Math.PI * 2);
    ctx.fill();
    if (k > 0.02 && k < 0.3) {   // muzzle flash
      ctx.fillStyle = `rgba(255,220,120,${0.9 - k * 3})`;
      ctx.beginPath();
      ctx.arc(x0, y0, 9 * s, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  for (const b of fx.blasts) {
    if (b.a <= 0) continue;
    for (const p of b.squares) {
      const d = diamond(cam, p[0], p[1]);
      poly(ctx, d);
      ctx.fillStyle = b.flash ? `rgba(235,245,255,${0.7 * b.a})` : `rgba(255,${120 + 100 * (1 - b.k)},40,${0.6 * b.a})`;
      ctx.fill();
    }
    const [cx, cy] = cam.toScreen(b.pos[0], b.pos[1], 14);
    const g = ctx.createRadialGradient(cx, cy, 2, cx, cy, (20 + 60 * b.k) * s);
    g.addColorStop(0, `rgba(255,255,${b.flash ? 255 : 200},${b.a})`);
    g.addColorStop(0.4, b.flash ? `rgba(220,235,255,${0.8 * b.a})` : `rgba(255,150,40,${0.8 * b.a})`);
    g.addColorStop(1, b.flash ? "rgba(200,220,255,0)" : "rgba(255,80,20,0)");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(cx, cy, (20 + 60 * b.k) * s, 0, Math.PI * 2);
    ctx.fill();
    // shockwave along the floor, racing out ahead of the fireball
    const [fx0, fy0] = cam.toScreen(b.pos[0], b.pos[1], 1);
    const rr = (1 - (1 - b.k) * (1 - b.k)) * ((b.r || 1) + 1.2) * (TW / 2) * s;
    ctx.strokeStyle = `rgba(255,230,190,${0.7 * b.a * (1 - b.k * 0.6)})`;
    ctx.lineWidth = 3 * s;
    ctx.beginPath();
    ctx.ellipse(fx0, fy0, rr, rr / 2, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
  for (const b of fx.blasts) {
    if (!b.debris || b.a <= 0) continue;
    // chunks of wall thrown out both sides
    for (let i = 0; i < 14; i++) {
      const h = Math.sin((b.seed + i * 3.7) * 12.9898) * 43758.5453;
      const f = h - Math.floor(h);
      const ang = i * 2.399 + f;
      const dist = (0.3 + 1.2 * f) * b.k;
      const [px, py] = cam.toScreen(b.pos[0] + dist * Math.cos(ang), b.pos[1] + dist * Math.sin(ang), 24 + 50 * Math.sin(Math.PI * b.k) * (0.4 + f) - 20 * b.k);
      ctx.globalAlpha = b.a;
      ctx.fillStyle = i % 3 ? "#8a93a6" : "#5b6274";
      ctx.fillRect(px - 2.5 * s, py - 2.5 * s, (3 + 3 * f) * s, (3 + 2 * f) * s);
    }
    ctx.globalAlpha = 1;
    const [cx, cy] = cam.toScreen(b.pos[0], b.pos[1], 18 + 30 * b.k);
    ctx.fillStyle = `rgba(110,100,90,${0.45 * b.a})`;
    ctx.beginPath();
    ctx.ellipse(cx, cy, (20 + 40 * b.k) * s, (12 + 22 * b.k) * s, 0, 0, Math.PI * 2);
    ctx.fill();
  }
  for (const r of fx.rings) {
    if (r.a <= 0) continue;
    const [cx, cy] = cam.toScreen(r.pos[0], r.pos[1], 2);
    ctx.strokeStyle = r.colour.replace("A", r.a.toFixed(2));
    ctx.lineWidth = 2 * s;
    ctx.beginPath();
    ctx.ellipse(cx, cy, (8 + 40 * r.k) * s, (4 + 20 * r.k) * s, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
  for (const p of fx.particles || []) {
    if (p.a <= 0) continue;
    const [px, py] = cam.toScreen(p.pos[0], p.pos[1], p.z);
    if (p.streak) {
      const [tx, ty] = cam.toScreen(p.streak[0], p.streak[1], p.z);
      ctx.strokeStyle = `rgba(${p.colour},${p.a})`;
      ctx.lineWidth = p.size * s;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(tx, ty);
      ctx.lineTo(px, py);
      ctx.stroke();
    } else {
      ctx.fillStyle = `rgba(${p.colour},${p.a})`;
      ctx.fillRect(px - p.size * s / 2, py - p.size * s / 2, p.size * s, p.size * s);
    }
  }
  for (const f of fx.texts) {
    if (f.a <= 0) continue;
    const [cx, cy] = cam.toScreen(f.pos[0], f.pos[1], 60 + 30 * f.k);
    ctx.globalAlpha = f.a;
    // captions pop in with a little overshoot before they rise
    const pop = f.pop === undefined ? 1 : f.pop >= 1 ? 1 : 0.6 + 0.4 * backOut(f.pop, 2.4);
    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(pop, pop);
    label(ctx, 0, 0, f.text, f.ink || "#fff", 12 * Math.max(1, s), f.bg || "rgba(0,0,0,.7)");
    ctx.restore();
    ctx.globalAlpha = 1;
  }
}

export { label, roundRect };
