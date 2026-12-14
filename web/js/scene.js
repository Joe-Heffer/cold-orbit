// Painted, layered scenes at the top of the campaign screens and in the Codex
// (docs/scenes-and-lore.md). Presentation only: nothing here touches the engine.
//
// A scene is a stack of transparent layers, back to front. Each layer moves with the pointer
// (or the device's tilt) and a slow drift in proportion to its depth, which gives a sense of
// depth without a 3D engine. Painted layers come from web/scenes/<id>/ (listed in
// data/scenes.json by scripts/build_web.py); until a scene is painted, a procedural stand-in
// is drawn from the catalogue's placeholder motif and palette. Under reduced motion the layers
// hold still.
//
// Panels put `sceneHtml(id)` in their markup and call `mountScenes(root)` after setting it.

import { reducedMotion } from "./feel.js";

const PH_W = 480, PH_H = 206; // placeholder layer size (21:9, painted art is 1280 × 548)
const PH_DEPTHS = [0, 0.25, 0.55, 1]; // sky, far, mid, near
const SHIFT = 16; // largest layer shift in pixels at depth 1, for a 350-pixel-wide scene

let table = null; // data/scenes.json once loaded
let ready = null; // the promise of loading it
const placeholderCache = new Map(); // id -> [data URL per layer]
const mounted = new Set(); // .scene elements with layers
const visible = new Set();
const pointer = { x: 0, y: 0, tx: 0, ty: 0 }; // smoothed and target offsets, -1 to 1
let raf = 0;

// ---- data -------------------------------------------------------------------------------------
export function loadScenes(url = "data/scenes.json") {
  if (!ready) ready = fetchTable(url);
  return ready;
}
async function fetchTable(url) {
  try {
    const res = await fetch(url);
    if (!res.ok) return;
    table = await res.json();
  } catch { return; }
  // Rebuild anything mounted before the table arrived (it was drawn from a guess).
  for (const el of [...mounted]) { if (el.isConnected) build(el); else forget(el); }
}

// Codex entries from config/campaign/lore.toml, keyed by id.
export const loreTable = () => (table && table.lore) || {};

const entry = (id) => (table && table.scenes && table.scenes[id]) || null;
export const sceneTitle = (id) => (entry(id) && entry(id).title) || "";

// A guess at a placeholder for an id not (yet) in the table.
function fallback(id) {
  const [kind] = id.split(".");
  const motif = { map: "corridor", encounter: "hull", station: "outpost", faction: "planet", outcome: "dock", campaign: "ring", battle: "hull", transit: "hull", codex: "flare" }[kind] || "planet";
  return { motif, palette: ["#03050c", "#101a2c", "#4fc3f7", "#05070c"] };
}

// ---- markup and mounting ---------------------------------------------------------------------
export function sceneHtml(id, { cls = "", caption = "" } = {}) {
  const cap = caption ? `<div class="scene-cap">${caption}</div>` : "";
  return `<div class="scene ${cls}" data-scene="${id}" aria-hidden="${caption ? "false" : "true"}">${cap}</div>`;
}

export function mountScenes(root = document) {
  root.querySelectorAll(".scene[data-scene]").forEach((el) => {
    if (el.dataset.built === el.dataset.scene) return;
    build(el);
  });
  prune();
}

let ro = null;
function sizeObserver() {
  if (ro || typeof ResizeObserver === "undefined") return ro;
  ro = new ResizeObserver((entries) => {
    for (const en of entries) {
      if (en.contentRect.width > 0) en.target._w = en.contentRect.width;
    }
  });
  return ro;
}

function build(el) {
  const id = el.dataset.scene;
  el.querySelectorAll(".scene-layer").forEach((l) => l.remove());
  const e = entry(id);
  let layers;
  if (e && e.layers && e.layers.length) {
    layers = e.layers.map((l) => ({ url: l.src, depth: l.depth }));
    el.dataset.kind = "art";
  } else {
    const urls = placeholder(id, (e && e.placeholder) || fallback(id));
    layers = urls.map((url, i) => ({ url, depth: PH_DEPTHS[i] }));
    el.dataset.kind = "placeholder";
  }
  const cap = el.querySelector(".scene-cap");
  const layerRefs = [];
  for (const l of layers) {
    const d = document.createElement("div");
    d.className = "scene-layer";
    d.style.backgroundImage = `url("${l.url}")`;
    d.dataset.depth = l.depth;
    el.insertBefore(d, cap);
    layerRefs.push({ node: d, k: +l.depth, s: (1 + 0.06 * +l.depth).toFixed(3) });
  }
  el._layers = layerRefs;
  el._w = el.clientWidth || 350;
  el._ph = (id.length * 0.61) % 6.28;
  el.dataset.built = id;
  if (!mounted.has(el)) {
    mounted.add(el);
    observer().observe(el);
    const sObs = sizeObserver();
    if (sObs) sObs.observe(el);
  }
  place(el, performance.now());
}

function forget(el) {
  mounted.delete(el);
  visible.delete(el);
  if (io) io.unobserve(el);
  if (ro) ro.unobserve(el);
}
function prune() { for (const el of mounted) if (!el.isConnected) forget(el); }

// What is on screen, for automated checks (window.__cold_orbit.scenes).
export function sceneState() {
  prune();
  return [...mounted].map((el) => ({ id: el.dataset.scene, kind: el.dataset.kind, visible: visible.has(el), layers: el._layers ? el._layers.length : el.querySelectorAll(".scene-layer").length }));
}

// ---- motion -----------------------------------------------------------------------------------
let io = null;
function observer() {
  if (io) return io;
  io = typeof IntersectionObserver === "undefined"
    ? { observe: (el) => { visible.add(el); wake(); }, unobserve: () => {} }
    : new IntersectionObserver((list) => {
      for (const it of list) { if (it.isIntersecting) visible.add(it.target); else visible.delete(it.target); }
      wake();
    });
  return io;
}

function place(el, t) {
  const still = reducedMotion();
  const w = el._w || 350;
  const amp = SHIFT * Math.max(0.6, Math.min(2.2, w / 350));
  // A slow figure-of-eight drift, different for each scene, plus the pointer.
  const ph = el._ph ?? (el.dataset.scene.length * 0.61) % 6.28;
  const dx = still ? 0 : Math.sin(t / 5200 + ph) * 0.45 + pointer.x * 0.8;
  const dy = still ? 0 : Math.sin(t / 3700 + ph * 1.7) * 0.25 + pointer.y * 0.5;
  const layers = el._layers;
  if (!layers) return;
  for (let i = 0; i < layers.length; i++) {
    const l = layers[i];
    const k = l.k;
    l.node.style.transform = `translate3d(${(-dx * amp * k).toFixed(2)}px, ${(-dy * amp * k * 0.6).toFixed(2)}px, 0) scale(${l.s})`;
  }
}

function frame(t) {
  raf = 0;
  if (document.hidden || reducedMotion()) return;
  prune();
  if (!visible.size) return;
  pointer.x += (pointer.tx - pointer.x) * 0.06;
  pointer.y += (pointer.ty - pointer.y) * 0.06;
  for (const el of visible) place(el, t);
  raf = requestAnimationFrame(frame);
}
function wake() { if (!raf && visible.size && !document.hidden && !reducedMotion()) raf = requestAnimationFrame(frame); }

if (typeof window !== "undefined") {
  window.addEventListener("pointermove", (ev) => {
    if (ev.pointerType === "touch") return;
    pointer.tx = Math.max(-1, Math.min(1, (ev.clientX / window.innerWidth) * 2 - 1));
    pointer.ty = Math.max(-1, Math.min(1, (ev.clientY / window.innerHeight) * 2 - 1));
    wake();
  }, { passive: true });
  // On a phone or tablet, tilt where the browser gives orientation without asking.
  window.addEventListener("deviceorientation", (ev) => {
    if (ev.gamma == null || ev.beta == null) return;
    pointer.tx = Math.max(-1, Math.min(1, ev.gamma / 25));
    pointer.ty = Math.max(-1, Math.min(1, (ev.beta - 45) / 25));
    wake();
  }, { passive: true });
  window.addEventListener("resize", () => {
    if (ro) return;
    for (const el of mounted) if (el.isConnected) el._w = el.clientWidth || 350;
  });
  document.addEventListener("visibilitychange", wake);
}

// ---- placeholders -----------------------------------------------------------------------------
function rng(seed) {
  let a = seed >>> 0;
  return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
function hash(text) { let h = 2166136261; for (const c of String(text)) h = Math.imul(h ^ c.codePointAt(0), 16777619); return h >>> 0; }
function rgb(hex) { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
function rgba(hex, a = 1) { const [r, g, b] = rgb(hex); return `rgba(${r},${g},${b},${a})`; }
function mixHex(a, b, t) { const x = rgb(a), y = rgb(b); return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * t)).join(",")})`; }

function placeholder(id, ph) {
  const key = `${id}|${ph.motif}|${ph.palette.join(",")}`;
  if (placeholderCache.has(key)) return placeholderCache.get(key);
  const urls = ["sky", "far", "mid", "near"].map((layer, i) => {
    const c = document.createElement("canvas");
    c.width = PH_W; c.height = PH_H;
    const g = c.getContext("2d");
    const r = rng(hash(`${id}:${layer}`));
    PAINT[layer](g, PH_W, PH_H, ph.palette, ph.motif, r, i);
    return c.toDataURL("image/webp", 0.85);
  });
  placeholderCache.set(key, urls);
  return urls;
}

const INSIDE = new Set(["corridor", "cavern"]);
const GROUND = new Set(["crater", "outpost"]);

function disc(g, x, y, rad, col, dark, lightFrom = -0.6) {
  const gr = g.createRadialGradient(x + rad * lightFrom, y + rad * lightFrom * 0.6, rad * 0.1, x, y, rad);
  gr.addColorStop(0, col); gr.addColorStop(0.75, mixHex(col, dark, 0.65)); gr.addColorStop(1, dark);
  g.fillStyle = gr; g.beginPath(); g.arc(x, y, rad, 0, Math.PI * 2); g.fill();
}
function ridge(g, W, H, base, rough, col, r) {
  g.fillStyle = col; g.beginPath(); g.moveTo(0, H);
  let y = base;
  for (let x = 0; x <= W; x += 8) { y += (r() - 0.5) * rough; y = Math.max(base - rough * 3, Math.min(base + rough * 2, y)); g.lineTo(x, y); }
  g.lineTo(W, H); g.closePath(); g.fill();
}
function lights(g, n, box, col, r) {
  g.fillStyle = col;
  for (let i = 0; i < n; i++) { const x = box[0] + r() * box[2], y = box[1] + r() * box[3]; g.globalAlpha = 0.5 + r() * 0.5; g.fillRect(x, y, 2, 2); }
  g.globalAlpha = 1;
}
function ship(g, x, y, len, col, glow, r) {
  g.save(); g.translate(x, y); g.rotate((r() - 0.5) * 0.3);
  g.fillStyle = col; g.beginPath();
  g.moveTo(-len / 2, -len * 0.08); g.lineTo(len * 0.3, -len * 0.12); g.lineTo(len / 2, 0); g.lineTo(len * 0.3, len * 0.12); g.lineTo(-len / 2, len * 0.1); g.closePath(); g.fill();
  g.fillRect(-len * 0.2, -len * 0.2, len * 0.25, len * 0.4);
  const gl = g.createRadialGradient(-len / 2, 0, 0, -len / 2, 0, len * 0.35);
  gl.addColorStop(0, rgba(glow, 0.9)); gl.addColorStop(1, rgba(glow, 0));
  g.fillStyle = gl; g.beginPath(); g.arc(-len / 2, 0, len * 0.35, 0, Math.PI * 2); g.fill();
  g.restore();
}
function shard(g, x, y, s, col, r) {
  g.fillStyle = col; g.beginPath();
  const n = 4 + Math.floor(r() * 3);
  for (let i = 0; i < n; i++) { const a = (i / n) * Math.PI * 2 + r() * 0.6, d = s * (0.5 + r() * 0.6); g.lineTo(x + Math.cos(a) * d, y + Math.sin(a) * d * 0.7); }
  g.closePath(); g.fill();
}

const PAINT = {
  sky(g, W, H, [top, bottom, accent], motif, r) {
    const gr = g.createLinearGradient(0, 0, 0, H);
    gr.addColorStop(0, top); gr.addColorStop(1, bottom);
    g.fillStyle = gr; g.fillRect(0, 0, W, H);
    if (INSIDE.has(motif)) {
      // The far wall of a room or cavern: a glow where the light comes from.
      const gl = g.createRadialGradient(W * 0.5, H * 0.45, 4, W * 0.5, H * 0.45, H * 0.7);
      gl.addColorStop(0, rgba(accent, 0.55)); gl.addColorStop(1, rgba(accent, 0));
      g.fillStyle = gl; g.fillRect(0, 0, W, H);
      return;
    }
    const stars = motif === "cloud" ? 0 : 170;
    for (let i = 0; i < stars; i++) {
      g.fillStyle = `rgba(255,255,255,${(0.25 + r() * 0.75).toFixed(2)})`;
      const s = r() < 0.08 ? 1.6 : 0.9;
      g.fillRect(r() * W, r() * H, s, s);
    }
    if (motif === "flare" || motif === "cloud") {
      const gl = g.createRadialGradient(W * 0.15, H * 0.3, 4, W * 0.15, H * 0.3, H * 1.1);
      gl.addColorStop(0, rgba(accent, 0.7)); gl.addColorStop(1, rgba(accent, 0));
      g.fillStyle = gl; g.fillRect(0, 0, W, H);
    }
  },
  far(g, W, H, [, bottom, accent, sil], motif, r) {
    if (motif === "corridor") {
      g.strokeStyle = rgba(accent, 0.35); g.lineWidth = 2;
      for (let i = 1; i <= 5; i++) { const k = i / 6, w = W * 0.18 + W * 0.5 * k * k, h = H * 0.3 + H * 0.6 * k * k; g.strokeRect(W / 2 - w / 2, H * 0.45 - h / 2, w, h); }
      return;
    }
    if (motif === "cavern") { lights(g, 140, [W * 0.05, H * 0.15, W * 0.9, H * 0.6], accent, r); return; }
    if (motif === "cloud") {
      g.fillStyle = mixHex(bottom, "#ffffff", 0.15);
      for (let i = 0; i < 14; i++) { g.beginPath(); g.arc(r() * W, H * (0.6 + r() * 0.25), H * (0.12 + r() * 0.15), 0, Math.PI * 2); g.fill(); }
      g.fillRect(0, H * 0.78, W, H);
      return;
    }
    if (GROUND.has(motif)) {
      // A world over the horizon: a giant from an outer moon, a small bright one from a crater.
      if (motif === "outpost") disc(g, W * 0.7, H * 0.2, H * 0.32, accent, sil);
      else disc(g, W * 0.76, H * 0.24, H * 0.11, accent, sil);
      ridge(g, W, H, H * 0.66, 10, mixHex(bottom, "#8a93a6", 0.25), r);
      return;
    }
    if (motif === "flare") {
      g.strokeStyle = rgba(accent, 0.3); g.lineWidth = 3;
      for (let i = 0; i < 6; i++) { g.beginPath(); g.arc(W * 0.1, H * 0.3, H * (0.5 + i * 0.22 + r() * 0.1), -0.6, 0.9); g.stroke(); }
      return;
    }
    if (motif === "ring") {
      disc(g, W * 0.68, H * 0.32, H * 0.3, mixHex(accent, "#e8d8b0", 0.6), sil);
      g.strokeStyle = rgba("#e8dcc0", 0.55); g.lineWidth = 7;
      g.beginPath(); g.ellipse(W * 0.68, H * 0.32, H * 0.62, H * 0.1, -0.2, 0, Math.PI * 2); g.stroke();
      return;
    }
    // planet, hull, dock, debris: a world in the distance.
    const big = motif === "planet" || motif === "dock";
    disc(g, big ? W * 0.62 : W * 0.78, big ? H * 0.95 : H * 0.28, big ? H * 0.75 : H * 0.14, accent, sil);
  },
  mid(g, W, H, [, , accent, sil], motif, r) {
    if (motif === "corridor") {
      g.fillStyle = sil;
      for (let i = 0; i < 5; i++) { const x = W * (0.02 + i * 0.07); g.fillRect(x, 0, 10 + i * 3, H); g.fillRect(W - x - 10 - i * 3, 0, 10 + i * 3, H); }
      lights(g, 12, [W * 0.1, H * 0.1, W * 0.8, H * 0.1], accent, r);
      return;
    }
    if (motif === "cavern") {
      g.fillStyle = sil;
      for (let i = 0; i < 9; i++) { const x = r() * W, w = 30 + r() * 50; g.fillRect(x, H * 0.35 + r() * H * 0.3, w, 16 + r() * 22); }
      ship(g, W * 0.3, H * 0.2, 70, sil, accent, r); ship(g, W * 0.72, H * 0.16, 50, sil, accent, r);
      return;
    }
    if (motif === "cloud") {
      g.fillStyle = sil;
      for (let i = 0; i < 4; i++) { g.beginPath(); g.ellipse(W * (0.4 + i * 0.07), H * 0.55, 42, 22, 0, 0, Math.PI * 2); g.fill(); }
      g.fillRect(W * 0.49, H * 0.12, 4, H * 0.45);
      lights(g, 25, [W * 0.36, H * 0.5, W * 0.3, H * 0.12], accent, r);
      return;
    }
    if (GROUND.has(motif)) {
      g.fillStyle = sil;
      for (let i = 0; i < 6; i++) { const x = W * (0.2 + r() * 0.6), rad = 14 + r() * 22; g.beginPath(); g.arc(x, H * 0.78, rad, Math.PI, 0); g.fill(); }
      for (let i = 0; i < 4; i++) g.fillRect(W * (0.25 + r() * 0.5), H * (0.45 + r() * 0.15), 5, H * 0.4);
      g.fillRect(0, H * 0.78, W, H);
      lights(g, 40, [W * 0.2, H * 0.6, W * 0.6, H * 0.18], accent, r);
      return;
    }
    if (motif === "dock") {
      g.strokeStyle = sil; g.lineWidth = 6;
      g.beginPath(); g.ellipse(W * 0.4, H * 0.45, W * 0.3, H * 0.14, -0.08, 0, Math.PI * 2); g.stroke();
      g.lineWidth = 2;
      for (let i = 0; i < 16; i++) { const a = (i / 16) * Math.PI * 2; g.beginPath(); g.moveTo(W * 0.4, H * 0.45); g.lineTo(W * 0.4 + Math.cos(a) * W * 0.3, H * 0.45 + Math.sin(a) * H * 0.14); g.stroke(); }
      lights(g, 30, [W * 0.1, H * 0.3, W * 0.6, H * 0.3], accent, r);
      return;
    }
    if (motif === "debris") { for (let i = 0; i < 18; i++) shard(g, r() * W, r() * H, 6 + r() * 14, sil, r); return; }
    // hull, planet, ring, flare: a ship.
    const len = motif === "hull" ? W * 0.42 : W * 0.12;
    ship(g, W * (0.42 + r() * 0.1), H * (0.45 + r() * 0.1), len, sil, accent, r);
    if (motif === "hull") lights(g, 16, [W * 0.3, H * 0.4, W * 0.3, H * 0.15], accent, r);
  },
  near(g, W, H, [, , accent, sil], motif, r) {
    g.fillStyle = sil;
    if (INSIDE.has(motif)) {
      g.fillRect(0, 0, W * 0.05, H); g.fillRect(W * 0.95, 0, W * 0.05, H); g.fillRect(0, 0, W, H * 0.06);
      g.fillRect(0, H * 0.9, W, H * 0.1);
      return;
    }
    if (GROUND.has(motif)) {
      ridge(g, W, H, H * 0.93, 4, sil, r);
      for (let i = 0; i < 5; i++) shard(g, r() * W, H * 0.95, 8 + r() * 12, sil, r);
      return;
    }
    if (motif === "cloud") {
      g.fillStyle = rgba("#ffffff", 0.08);
      for (let i = 0; i < 6; i++) { g.beginPath(); g.ellipse(r() * W, H * (0.7 + r() * 0.3), W * 0.2, H * 0.05, 0, 0, Math.PI * 2); g.fill(); }
      return;
    }
    if (motif === "flare" || motif === "ring" || motif === "planet") {
      for (let i = 0; i < 30; i++) { g.fillStyle = rgba(accent, 0.15 + r() * 0.3); g.fillRect(r() * W, r() * H, 2, 2); }
      return;
    }
    // Ships and docks: a viewport frame, or big fragments for debris.
    if (motif === "debris") { for (let i = 0; i < 4; i++) shard(g, r() < 0.5 ? r() * W * 0.2 : W - r() * W * 0.2, r() * H, 26 + r() * 20, sil, r); return; }
    g.beginPath(); g.moveTo(0, 0); g.lineTo(W * 0.08, 0); g.lineTo(W * 0.02, H); g.lineTo(0, H); g.closePath(); g.fill();
    g.beginPath(); g.moveTo(W, 0); g.lineTo(W * 0.92, 0); g.lineTo(W * 0.98, H); g.lineTo(W, H); g.closePath(); g.fill();
    g.fillRect(0, H * 0.92, W, H * 0.08);
  },
};
