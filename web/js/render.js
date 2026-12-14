// Draws the station in isometric view on a 2D canvas. Pure drawing: it reads a scene
// object built by main.js and never changes game state.

import { TW, TH, WALL_H, LOW_WALL_H, diamond } from "./iso.js";
import { drawSprite } from "./sprites.js";
import { backOut } from "./feel.js";

export const ROLE_COLOUR = { engineer: "#f2a541", gunner: "#b18cff", scout: "#5fe0a0", leader: "#ffd84d" };
export const ROLE_LETTER = { engineer: "E", gunner: "G", scout: "S", leader: "L" };
export const GUARD_ROLE_COLOUR = { patroller: "#ffb3b3", guard: "#ffb3b3", suppressor: "#ffd28a", breacher: "#ff8fb8" };
export const GUARD_ROLE_LETTER = { patroller: "P", guard: "", suppressor: "S", breacher: "B" };
const GUARD_ROLE_BODY = { patroller: "#e5484d", guard: "#e5484d", suppressor: "#d97724", breacher: "#c92a5e" };
const CREW_BODY = "#3fb6d6";
const GUARD_BODY = "#e5484d";
const ROOM_TINTS = ["#4a5566", "#4d5a58", "#55505f", "#4f5866", "#5a5550", "#4b5a66", "#565a4c", "#5b4f58"];

const TALL = new Set(["#", "+", "W", "X", "=", "~"]);
const TALL_OR_DETAIL = new Set(["#", "+", "W", "X", "=", "~", "'", "C", "V", "P", "K", "_", "^", "$", "T"]);

let stars = null;
const shadeCache = new Map();
const infoCache = new WeakMap();
const orderCache = new Map();
const bgGradCache = new WeakMap();
const labelWidthCache = new Map();
const glowSpriteCache = new Map();
const itemPool = [];
const activeItems = [];
const ITEM_TILE = 0, ITEM_PUFF = 1, ITEM_OBJECT = 2, ITEM_LAST_KNOWN = 3, ITEM_GHOST = 4, ITEM_UNIT = 5;
const cmpItems = (a, b) => a.d - b.d || a.p - b.p;

function pushItem(n, d, p, kind, x, y, ref) {
  let it = itemPool[n];
  if (!it) {
    it = { d: 0, p: 0, kind: 0, x: 0, y: 0, ref: null };
    itemPool[n] = it;
  }
  it.d = d; it.p = p; it.kind = kind; it.x = x; it.y = y; it.ref = ref;
  activeItems[n] = it;
  return n + 1;
}

function getInfoMeta(info) {
  let meta = infoCache.get(info);
  if (!meta) {
    const roomIndex = new Map();
    const rooms = info.rooms || [];
    for (let i = 0; i < rooms.length; i++) roomIndex.set(rooms[i], i);
    meta = { roomIndex, wallH: [null, null, null, null] };
    infoCache.set(info, meta);
  }
  return meta;
}

function tileOrder(cam, w, h) {
  const key = `${w}x${h}x${cam.rot & 3}`;
  let ord = orderCache.get(key);
  if (!ord) {
    ord = [];
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) ord.push([x, y, cam.depth(x, y)]);
    ord.sort((a, b) => a[2] - b[2] || a[0] - b[0]);
    if (orderCache.size >= 32) orderCache.clear();
    orderCache.set(key, ord);
  }
  return ord;
}

function glowSprite(col, alphaHex) {
  const key = `${col}|${alphaHex}`;
  let c = glowSpriteCache.get(key);
  if (!c) {
    const sz = 64, half = 32;
    c = typeof OffscreenCanvas !== "undefined" ? new OffscreenCanvas(sz, sz) : document.createElement("canvas");
    c.width = sz; c.height = sz;
    const g = c.getContext("2d");
    const grad = g.createRadialGradient(half, half, 1, half, half, half);
    grad.addColorStop(0, col + alphaHex);
    grad.addColorStop(1, col + "00");
    g.fillStyle = grad;
    g.fillRect(0, 0, sz, sz);
    if (glowSpriteCache.size >= 64) glowSpriteCache.clear();
    glowSpriteCache.set(key, c);
  }
  return c;
}

// shade() runs for most faces drawn each frame with a handful of distinct inputs: keep the answers.
const shadeMemo = new Map();
function shade(hex, f) {
  const k = hex + f;
  let out = shadeMemo.get(k);
  if (out === undefined) {
    if (shadeMemo.size > 4096) shadeMemo.clear();
    out = shadeRaw(hex, f);
    shadeMemo.set(k, out);
  }
  return out;
}

function shadeRaw(hex, f) {
  f = Math.max(-0.95, Math.min(0.95, f));
  const key = `${hex}|${f}`;
  let out = shadeCache.get(key);
  if (out !== undefined) return out;
  const n = parseInt(hex.slice(1), 16);
  let r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
  if (f < 0) { r *= 1 + f; g *= 1 + f; b *= 1 + f; }
  else { r += (255 - r) * f; g += (255 - g) * f; b += (255 - b) * f; }
  out = `rgb(${r | 0},${g | 0},${b | 0})`;
  if (shadeCache.size >= 2048) shadeCache.clear();
  shadeCache.set(key, out);
  return out;
}

function poly(ctx, pts) {
  ctx.beginPath();
  ctx.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
  ctx.closePath();
}

// Stars twinkle in STAR_GROUPS phase groups, one fill per group, instead of one fill per star.
const STAR_GROUPS = 16;

function background(ctx, w, h, t) {
  if (!stars || stars.w !== w || stars.h !== h) {
    const sky = ctx.createLinearGradient(0, 0, 0, h);
    sky.addColorStop(0, "#070b18");
    sky.addColorStop(1, "#111a30");
    stars = { w, h, sky, groups: Array.from({ length: STAR_GROUPS }, () => []) };
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < (w * h) / 2600; i++) {
      const x = rnd() * w, y = rnd() * h, r = rnd() * 1.4 + 0.2, ph = rnd() * 6;
      stars.groups[Math.min(STAR_GROUPS - 1, Math.floor((ph / 6) * STAR_GROUPS))].push([x, y, r]);
    }
  }
  ctx.fillStyle = stars.sky;
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = "#cfe3ff";
  for (let i = 0; i < STAR_GROUPS; i++) {
    const ph = ((i + 0.5) / STAR_GROUPS) * 6;
    ctx.globalAlpha = 0.35 + 0.35 * Math.sin(t / 900 + ph);
    ctx.beginPath();
    for (const [x, y, r] of stars.groups[i]) ctx.rect(x, y, r, r);
    ctx.fill();
  }
  ctx.globalAlpha = 1;
}

// Squares in back-to-front order for the camera's rotation; the same for every frame until it turns.
let orderMemo = { key: null, order: null };
function depthOrder(cam, info) {
  const key = `${info.width},${info.height},${cam.rot & 3}`;
  if (orderMemo.key !== key) {
    const order = [];
    for (let y = 0; y < info.height; y++) for (let x = 0; x < info.width; x++) order.push([x, y, cam.depth(x, y)]);
    order.sort((a, b) => a[2] - b[2] || a[0] - b[0]);
    orderMemo = { key, order };
  }
  return orderMemo.order;
}

// The floor layer changes only when the camera or what the crew sees changes, so once it has
// held still for a few frames it is drawn once into an offscreen canvas and copied each frame after.
// While the camera moves it is drawn directly, as before. The cache covers the map's floor
// on screen plus a margin for screen shake, so its size stays bounded at any zoom.
const FLOOR_MARGIN = 96;
const FLOOR_SETTLE = 3; // frames the floor must hold still before it is cached
const floorCache = { key: null, seen: null, still: 0, canvas: null, x: 0, y: 0, w: 0, h: 0 };

// A number per briefing object, so a new mission or colony base never reuses another's floor.
const infoIds = new WeakMap();
let nextInfoId = 1;
function infoId(info) {
  let id = infoIds.get(info);
  if (id === undefined) infoIds.set(info, (id = nextInfoId++));
  return id;
}

function floorKey(cam, scene, w, h, dpr) {
  const v = scene.view;
  return [infoId(scene.info), cam.rot & 3, cam.zoom, cam.panX, cam.panY, w, h, dpr,
    v.grid.join("|"), v.visible.join("|"), v.dark.join("|")].join("/");
}

function drawFloorsDirect(ctx, cam, scene, order) {
  const grid = scene.view.grid;
  for (const [x, y] of order) if (!TALL.has(grid[y][x]) || grid[y][x] === "X") drawFloor(ctx, cam, scene, x, y);
}

function drawFloors(ctx, cam, scene, order, w, h) {
  const dpr = window.devicePixelRatio || 1;
  const key = floorKey(cam, scene, w, h, dpr);
  const fc = floorCache;
  if (fc.key !== key) {
    fc.still = fc.seen === key ? fc.still + 1 : 0;
    fc.seen = key;
    if (fc.still < FLOOR_SETTLE) {
      drawFloorsDirect(ctx, cam, scene, order);
      return;
    }
    // the screen box of the whole floor, clipped to the viewport plus a margin
    const { width: mw, height: mh } = scene.info;
    let bx0 = Infinity, by0 = Infinity, bx1 = -Infinity, by1 = -Infinity;
    for (const [cx, cy] of [[0, 0], [mw - 1, 0], [0, mh - 1], [mw - 1, mh - 1]]) {
      for (const [px, py] of diamond(cam, cx, cy)) {
        bx0 = Math.min(bx0, px); by0 = Math.min(by0, py); bx1 = Math.max(bx1, px); by1 = Math.max(by1, py);
      }
    }
    const x0 = Math.floor(Math.max(bx0 - 4, -FLOOR_MARGIN) * dpr) / dpr;
    const y0 = Math.floor(Math.max(by0 - 4, -FLOOR_MARGIN) * dpr) / dpr;
    const pw = Math.ceil((Math.min(bx1 + 4, w + FLOOR_MARGIN) - x0) * dpr);
    const ph = Math.ceil((Math.min(by1 + 4, h + FLOOR_MARGIN) - y0) * dpr);
    fc.key = key;
    fc.x = x0; fc.y = y0; fc.w = Math.max(0, pw); fc.h = Math.max(0, ph);
    if (fc.w === 0 || fc.h === 0) return;
    if (!fc.canvas) fc.canvas = document.createElement("canvas");
    const g = fc.canvas.getContext("2d");
    if (fc.canvas.width !== fc.w || fc.canvas.height !== fc.h) {
      fc.canvas.width = fc.w;
      fc.canvas.height = fc.h;
    } else {
      g.setTransform(1, 0, 0, 1, 0, 0);
      g.clearRect(0, 0, fc.w, fc.h);
    }
    g.setTransform(dpr, 0, 0, dpr, -x0 * dpr, -y0 * dpr);
    drawFloorsDirect(g, cam, scene, order);
  }
  if (fc.w && fc.h) ctx.drawImage(fc.canvas, fc.x, fc.y, fc.w / dpr, fc.h / dpr);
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
  ctx.strokeStyle = "rgba(0,0,0,.35)";
  ctx.lineWidth = Math.max(1, s);
  poly(ctx, t);
  ctx.stroke();
  ctx.globalAlpha = 1;
  return t;
}

function wallHeight(scene, cam, x, y) {
  // Cut-away: a wall with open floor behind it (towards the back of the screen) is drawn low,
  // so it never hides a room. Walls at the back of rooms stay full height.
  const { info } = scene;
  const rot = cam.rot & 3;
  const meta = getInfoMeta(info);
  let table = meta.wallH[rot];
  if (!table) {
    const w = info.width, h = info.height;
    table = new Uint8Array(w * h);
    for (let ty = 0; ty < h; ty++) {
      for (let tx = 0; tx < w; tx++) {
        const [rx, ry] = cam.rotate(tx, ty);
        let val = WALL_H;
        for (const [dx, dy] of [[-1, 0], [0, -1], [-1, -1]]) {
          const [bx, by] = cam.unrotate(rx + dx, ry + dy);
          if (bx >= 0 && by >= 0 && bx < w && by < h && info.room_grid[by][bx]) {
            val = LOW_WALL_H;
            break;
          }
        }
        table[ty * w + tx] = val;
      }
    }
    meta.wallH[rot] = table;
  }
  return table[y * info.width + x];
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
  const { info } = scene;
  const room = info.room_grid[y][x];
  if (!room) return "#3a4150";
  if (room === info.extraction_room) return "#2f5d63";
  const i = getInfoMeta(info).roomIndex.get(room);
  return ROOM_TINTS[(i === undefined ? 0 : i) % ROOM_TINTS.length];
}

function drawFloor(ctx, cam, scene, x, y) {
  const g = scene.view.grid[y][x];
  const seen = scene.view.visible[y][x] === "1";
  const dark = scene.view.dark[y][x] === "1";
  const d = diamond(cam, x, y);
  const c = floorColour(scene, x, y);
  const chk = (x + y) % 2 ? 0.05 : 0;
  ctx.fillStyle = seen ? shade(c, dark ? -0.45 : chk) : shade(c, -0.5 + chk / 2);
  poly(ctx, d);
  ctx.fill();
  ctx.strokeStyle = seen ? "rgba(255,255,255,.07)" : "rgba(160,180,220,.07)";
  ctx.lineWidth = 1;
  ctx.stroke();
  if (seen && dark) {
    ctx.fillStyle = "rgba(20,30,90,.25)";
    poly(ctx, d);
    ctx.fill();
  }
  const room = scene.info.room_grid[y][x];
  if (room === scene.info.extraction_room) {
    // hazard chevrons on the dock floor
    ctx.save();
    poly(ctx, d);
    ctx.clip();
    ctx.strokeStyle = seen ? "rgba(120,230,230,.22)" : "rgba(120,230,230,.08)";
    ctx.lineWidth = 3 * cam.zoom;
    ctx.beginPath();
    for (let k = -2; k <= 2; k++) {
      ctx.moveTo(d[3][0] + k * 12 * cam.zoom, d[3][1] + 20 * cam.zoom);
      ctx.lineTo(d[0][0] + k * 12 * cam.zoom, d[0][1] + 20 * cam.zoom);
    }
    ctx.stroke();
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
      ctx.fillStyle = shade("#8a93a6", seen ? -0.1 - fx * 0.3 : -0.6);
      ctx.fillRect(px - 2 * cam.zoom, py - 1.5 * cam.zoom, (2 + 3 * fy) * cam.zoom, (2 + 2 * fx) * cam.zoom);
    }
  }
  if (!seen) return;
  if (g === ":") {               // ice
    ctx.fillStyle = "rgba(190,240,255,.55)";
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

function label(ctx, x, y, text, colour, size, bg) {
  ctx.font = `600 ${size}px system-ui, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  if (bg) {
    const k = `${size}|${text}`;
    let tw = labelWidthCache.get(k);
    if (tw === undefined) {
      tw = ctx.measureText(text).width;
      if (labelWidthCache.size >= 1024) labelWidthCache.clear();
      labelWidthCache.set(k, tw);
    }
    const w = tw + size * 0.8;
    ctx.fillStyle = bg;
    roundRect(ctx, x - w / 2, y - size * 0.72, w, size * 1.44, size * 0.4);
    ctx.fill();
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
  C: { name: "DRILL", colour: "#46e08a", sprite: "console_drill" },
  V: { name: "GRAVITY", colour: "#7ab8ff", sprite: "console_gravity" },
  P: { name: "POWER", colour: "#ffcc4d", sprite: "console_power" },
  K: { name: "DOORS", colour: "#ff9b54", sprite: "console_doors" },
  $: { name: "SALVAGE", colour: "#ffd54f", sprite: "console_cache" }, // O3: optional, pays if carried out
  T: { name: "TRANSMITTER", colour: "#e57bff", sprite: "console_transmitter" }, // O4: one crew member's side job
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
    block(ctx, cam, x, y, h, shade("#8a93a6", dim), shade("#5b6274", dim), shade("#454b5b", dim));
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
      ctx.strokeStyle = shade("#e0a64a", dim);
      ctx.lineWidth = 3 * s;
      poly(ctx, d);
      ctx.stroke();
      block(ctx, cam, x - 0.0, y - 0.0, 3, shade("#c48a3a", dim), shade("#8f6326", dim), shade("#7a5420", dim), 0.6);
    } else {
      const top = block(ctx, cam, x, y, h, shade("#e0a64a", dim), shade("#a0702c", dim), shade("#7f5822", dim));
      if (h === WALL_H) {
        // hazard stripe across the panel
        const b = diamond(cam, x, y, h * 0.45);
        ctx.strokeStyle = shade("#2b2b2b", dim);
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
      label(ctx, cx, cy, `${id}${known && known.open === null ? "?" : ""}`, "#ffe2b0", 10 * Math.max(1, s), "rgba(20,20,30,.75)");
    }
  } else if (g === "W" || g === "=") {
    const h = wallHeight(scene, cam, x, y);
    const name = (g === "=" ? "window_sealed" : "window") + (h === WALL_H ? "" : "_low");
    if (drawSprite(ctx, cam, name, x, y, { orient: runsAlong(scene, x, y), dim: dark })) return;
    if (g === "=") block(ctx, cam, x, y, h, shade("#9aa7b4", dim), shade("#6c7884", dim), shade("#5a646e", dim));
    else block(ctx, cam, x, y, h, shade("#9fe6ff", dim), shade("#3d9fc9", dim), shade("#2a7aa0", dim), 0.75);
  } else if (g === "^") {
    // X5: jagged stubs of the blown wall on either side of the gap
    const along = runsAlong(scene, x, y);
    const h = wallHeight(scene, cam, x, y) === WALL_H ? 26 : 12;
    for (const sgn of [-1, 1]) {
      const sx = x + (along === 0 ? sgn * 0.38 : 0), sy = y + (along === 1 ? sgn * 0.38 : 0);
      blockAt(ctx, cam, sx, sy, 0.22, h * (sgn < 0 ? 1 : 0.7), shade("#8a93a6", dim), shade("#5b6274", dim), shade("#454b5b", dim));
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
        ctx.fillStyle = shade("#8a93a6", dim - 0.15);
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
    block(ctx, cam, x, y, h, shade("#8a93a6", dim), shade("#5b6274", dim), shade("#454b5b", dim));
    const a = cam.toScreen(x - 0.5, y, h * 0.55);
    const b2 = cam.toScreen(x, y + 0.5, h * 0.55);
    const c = cam.toScreen(x + 0.5, y, h * 0.55);
    ctx.strokeStyle = shade(broken ? "#5aa0b0" : "#5fd3e6", dim);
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
    block(ctx, cam, x, y, 12, shade("#7b8496", dim), shade("#596173", dim), shade("#464c5b", dim));
  } else if (CONSOLE_INFO[g]) {
    const ci = CONSOLE_INFO[g];
    const defend = g === "C" && !!scene.view.env.defend;  // O8: the console is the crew's own helm
    const done = (g === "C" && (defend ? scene.view.env.helm_taken : scene.view.env.objective_done)) || sideJobDone(scene, g, x, y);
    const col = done ? "#7d8a8f" : ci.colour;
    const sprite = ci.sprite + (done ? "_done" : "");
    if (!drawSprite(ctx, cam, sprite, x, y, { dim: dark })) {
      block(ctx, cam, x, y, 14, shade(col, dim - 0.1), shade(col, dim - 0.45), shade(col, dim - 0.6));
    }
    if (seen || g === "C") {
      const [cx, cy] = cam.toScreen(x, y, 14);
      const gr = 26 * s;
      ctx.drawImage(glowSprite(col, "aa"), cx - gr, cy - gr, gr * 2, gr * 2);
    }
    if (g === "C" && !done) {
      // objective beacon
      const [cx, cy] = cam.toScreen(x, y, 14);
      const pulse = (t / 1400) % 1;
      ctx.strokeStyle = `rgba(70,224,138,${1 - pulse})`;
      ctx.lineWidth = 2 * s;
      ctx.beginPath();
      ctx.ellipse(cx, cy + 8 * s, (10 + 30 * pulse) * s, (5 + 15 * pulse) * s, 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = "rgba(70,224,138,.18)";
      ctx.fillRect(cx - 3 * s, cy - 90 * s, 6 * s, 90 * s);
    }
    const [lx, ly] = cam.toScreen(x, y, 14 + (g === "C" && !done ? 100 : 22));
    const name = defend ? (done ? "HELM LOST" : "HOLD THE HELM") : g === "C" && !done ? "OBJECTIVE: DRILL" : ci.name;
    label(ctx, lx, ly, name, "#101418", 9.5 * Math.max(1, s), col);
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
    blockAt(ctx, cam, x, y, 0.4, 18, shade("#6b7588", dim), shade("#4a5263", dim), shade("#3b4150", dim));
    const [cx, cy] = cam.toScreen(x, y, 26);
    const gr = 20 * s;
    ctx.drawImage(glowSprite(col, "cc"), cx - gr, cy - gr, gr * 2, gr * 2);
    ctx.fillStyle = col;
    ctx.fillRect(cx - 7 * s, cy - 5 * s, 14 * s, 8 * s);
  } else if (o.kind === "crate") {
    blockAt(ctx, cam, x, y, 0.36, 16, shade("#c99a5b", dim), shade("#8c6634", dim), shade("#70512a", dim));
  } else if (o.kind === "canister") {
    const [cx, cy] = cam.toScreen(x, y, 0);
    ctx.fillStyle = shade("#e9f4ff", dim);
    roundRect(ctx, cx - 7 * s, cy - 22 * s, 14 * s, 22 * s, 6 * s);
    ctx.fill();
    ctx.fillStyle = shade("#ffb020", dim);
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
    ctx.fillStyle = guard ? "#7a3436" : "#2f6676";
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
    if (look && drawSprite(ctx, cam, `${look}_prone`, x, y, { z: bob / s })) {
      if (u.status === "wounded") {
        ctx.strokeStyle = `rgba(255,60,60,${0.55 + 0.45 * Math.sin(t / 160)})`;
        ctx.lineWidth = 2 * s;
        ctx.beginPath();
        ctx.ellipse(cx, by - 4 * s, 18 * s, 9 * s, 0, 0, Math.PI * 2);
        ctx.stroke();
      }
      if (u.flash) hitFlash(ctx, cx, by - 8 * s, s, u.flash);
    } else {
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
    }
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
  ctx.fillStyle = "rgba(10,14,24,.85)";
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
      label(ctx, sx, sy, "✺", "#e3f2fd", 9 * Math.max(1, s));
    }
  }
  // health pips (none for colony base people)
  const maxHp = u.max_hp ?? 2;
  const hp = u.hp ?? (u.status === "wounded" ? 1 : maxHp);
  const pipW = Math.min(8, 24 / maxHp) * s;
  const gap = 2 * s;
  const x0 = lx - (maxHp * pipW + (maxHp - 1) * gap) / 2;
  for (let i = 0; i < (u.noPips ? 0 : maxHp); i++) {
    ctx.fillStyle = i < hp ? (hp > 1 ? "#5fe08a" : "#ff5a5a") : "rgba(255,255,255,.18)";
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
  ctx.strokeStyle = "#ff7a7a";
  ctx.lineWidth = 2 * s;
  ctx.setLineDash([4 * s, 3 * s]);
  roundRect(ctx, cx - 9 * s, cy - 44 * s, 18 * s, 44 * s, 7 * s);
  ctx.stroke();
  ctx.setLineDash([]);
  label(ctx, cx, cy - 24 * s, "?", "#ff9a9a", 16 * Math.max(1, s));
  label(ctx, cx, cy - 54 * s, `${lk.id.replace(/^g/, "")} · ${age ? age + "t ago" : "now"}`, "#ffd0d0", 9 * Math.max(1, s), "rgba(30,10,10,.7)");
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
  background(ctx, w, h, t);
  // camera feel: trauma shake (feel.js) and a brief settle after a rotation, about the centre
  const sx = cam.shakeX || 0, sy = cam.shakeY || 0, sr = cam.shakeRot || 0, sc = cam.settle || 1;
  if (sx || sy || sr || sc !== 1) {
    ctx.translate(w / 2 + sx, h / 2 + sy);
    ctx.rotate(sr);
    ctx.scale(sc, sc);
    ctx.translate(-w / 2, -h / 2);
  }

  // order squares back to front
  const order = depthOrder(cam, info);

  // 1. floors
  drawFloors(ctx, cam, scene, order, w, h);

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
    let x, y;
    if (m.x !== undefined) { x = m.x; y = m.y; }
    else { const c = k.indexOf(","); x = +k.slice(0, c); y = +k.slice(c + 1); }
    markSquare(ctx, cam, x, y, m.fill, m.stroke, m.lw || 2);
  }
  for (const p of scene.paths) {
    pathLine(ctx, cam, p.pts, "rgba(0,0,0,.45)", (p.width || 4) + 3, p.dash);
    pathLine(ctx, cam, p.pts, p.colour, p.width || 4, p.dash);
    if (p.arrow && p.pts.length > 1) arrowHead(ctx, cam, p.pts[p.pts.length - 2], p.pts[p.pts.length - 1], p.colour);
  }

  // 3. tall things back to front
  let nItems = 0;
  for (let i = 0; i < order.length; i++) {
    const [x, y, d] = order[i];
    const g = view.grid[y][x];
    if (TALL_OR_DETAIL.has(g)) nItems = pushItem(nItems, d, 0, ITEM_TILE, x, y, null);
    if (view.visible[y][x] === "1" && (g === "%" || g === ",")) {
      nItems = pushItem(nItems, d + 0.4, 2, ITEM_PUFF, x, y, g === "%" ? "rgba(230,240,255,.28)" : "rgba(210,180,130,.30)");
    }
  }
  for (let i = 0; i < scene.objects.length; i++) {
    const o = scene.objects[i];
    nItems = pushItem(nItems, cam.depth(o.pos[0], o.pos[1]) + 0.1, 1, ITEM_OBJECT, 0, 0, o);
  }
  for (let i = 0; i < scene.lastKnown.length; i++) {
    const lk = scene.lastKnown[i];
    nItems = pushItem(nItems, cam.depth(lk.pos[0], lk.pos[1]) + 0.15, 1, ITEM_LAST_KNOWN, 0, 0, lk);
  }
  for (let i = 0; i < scene.ghosts.length; i++) {
    const g = scene.ghosts[i];
    nItems = pushItem(nItems, cam.depth(g.pos[0], g.pos[1]) + 0.18, 1, ITEM_GHOST, 0, 0, g);
  }
  for (let i = 0; i < scene.units.length; i++) {
    const u = scene.units[i];
    nItems = pushItem(nItems, cam.depth(u.pos[0], u.pos[1]) + 0.2, 1, ITEM_UNIT, 0, 0, u);
  }
  activeItems.length = nItems;
  activeItems.sort(cmpItems);
  for (let i = 0; i < nItems; i++) {
    const it = activeItems[i];
    switch (it.kind) {
      case ITEM_TILE: drawTile(ctx, cam, scene, it.x, it.y, t); break;
      case ITEM_PUFF: puffs(ctx, cam, it.x, it.y, it.ref, t); break;
      case ITEM_OBJECT: drawObject(ctx, cam, scene, it.ref, t); break;
      case ITEM_LAST_KNOWN: drawLastKnown(ctx, cam, it.ref, view.turn); break;
      case ITEM_GHOST: drawGhost(ctx, cam, it.ref, t); break;
      case ITEM_UNIT: drawUnit(ctx, cam, scene, it.ref, t); break;
    }
    it.ref = null;
  }
  activeItems.length = 0;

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
