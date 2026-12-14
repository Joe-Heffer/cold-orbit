// Ship engagements (campaign rules B1 to B14): tactical canvas theatre,
// procedural placeholder ship graphics, reactive command deck and round playback.
// Presentation only: every number shown comes from the campaign view and events.

import { Trauma, hash01, reducedMotion } from "./feel.js";
import { guideBtn } from "./guide.js";
import { ROLE_NAME } from "./plan.js";
import { esc } from "./util.js";

const TAU = Math.PI * 2;
const CANVAS_W = 760;
const CANVAS_H = 252;
const MANOEUVRE = { close: "Close", hold: "Hold", break: "Break away" };
const ORDER = { fire: "Fire", lock: "Lock", jam: "Jam", brace: "Brace", vent: "Vent" };
const TARGET = { hull: "Hull", drives: "Drives", weapons: "Weapons", radiators: "Radiators" };
const STATION = { helm: "Helm", guns: "Guns", engines: "Engines", sensors: "Sensors" };
const OUTCOME_LABEL = {
  win: "Enemy disabled",
  escape: "Escaped",
  board: "Grappled",
  standoff: "Standoff",
  surrender: "Yielded",
};

const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const mix = (a, b, t) => a + (b - a) * t;
const easeOut = (k) => 1 - (1 - clamp(k, 0, 1)) ** 3;
const pct = (x) => `${Math.round(x * 100)}%`;

function hexRgb(hex) {
  const s = (hex || "#ff7a5c").replace("#", "");
  const n = parseInt(s.length === 3 ? s.replace(/./g, (c) => c + c) : s, 16) || 0xff7a5c;
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function rgba(hex, a) {
  const [r, g, b] = hexRgb(hex);
  return `rgba(${r},${g},${b},${a})`;
}

// ---- procedural placeholder ship graphics ------------------------------------------------
function glowDot(g, x, y, r, inner, outer) {
  const gr = g.createRadialGradient(x, y, 0, x, y, r);
  gr.addColorStop(0, inner);
  gr.addColorStop(0.45, outer);
  gr.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = gr;
  g.beginPath();
  g.arc(x, y, r, 0, TAU);
  g.fill();
}

function drawPlume(g, x, y, len, halfH, t, dir = -1, colour = [90, 220, 255], power = 1) {
  if (power <= 0.02) return;
  const flick = 0.9 + 0.1 * Math.sin(t * 23 + x * 0.1 + y);
  const L = len * power * flick;
  const H = halfH * (0.8 + 0.2 * power);
  g.save();
  g.globalCompositeOperation = "lighter";
  const tipX = x + dir * L;
  const gr = g.createLinearGradient(x, y, tipX, y);
  gr.addColorStop(0, `rgba(240,252,255,${0.92 * power})`);
  gr.addColorStop(0.25, `rgba(${colour[0]},${colour[1]},${colour[2]},${0.62 * power})`);
  gr.addColorStop(1, `rgba(${colour[0]},${colour[1]},${colour[2]},0)`);
  g.fillStyle = gr;
  g.beginPath();
  g.moveTo(x, y - H);
  g.quadraticCurveTo(x + dir * L * 0.45, y - H * 0.65, tipX, y);
  g.quadraticCurveTo(x + dir * L * 0.45, y + H * 0.65, x, y + H);
  g.closePath();
  g.fill();
  g.restore();
}

function drawReticle(g, x, y, r, colour, pulse) {
  g.save();
  g.strokeStyle = colour;
  g.lineWidth = 1.6;
  const s = r * (1 + 0.05 * Math.sin(pulse * 5));
  const c = 8;
  for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
    g.beginPath();
    g.moveTo(x + sx * s, y + sy * (s - c));
    g.lineTo(x + sx * s, y + sy * s);
    g.lineTo(x + sx * (s - c), y + sy * s);
    g.stroke();
  }
  g.restore();
}

function drawBraceShield(g, x, y, rx, ry, dir, alpha = 0.65) {
  g.save();
  g.globalCompositeOperation = "lighter";
  const a0 = dir > 0 ? -0.85 : Math.PI - 0.85;
  const a1 = dir > 0 ? 0.85 : Math.PI + 0.85;
  g.strokeStyle = `rgba(90, 210, 255, ${alpha})`;
  g.lineWidth = 3;
  g.beginPath();
  g.ellipse(x, y, rx, ry, 0, a0, a1);
  g.stroke();
  g.strokeStyle = `rgba(180, 240, 255, ${alpha * 0.45})`;
  g.lineWidth = 7;
  g.beginPath();
  g.ellipse(x, y, rx * 0.96, ry * 0.96, 0, a0 + 0.15, a1 - 0.15);
  g.stroke();
  g.restore();
}

function drawSparks(g, x, y, t, seed) {
  g.save();
  g.globalCompositeOperation = "lighter";
  const phase = Math.floor(t * 9);
  for (let i = 0; i < 4; i++) {
    const a = hash01(seed + phase * 7 + i) * TAU;
    const d = 4 + hash01(seed + phase * 13 + i) * 14;
    g.strokeStyle = i % 2 === 0 ? "rgba(130, 225, 255, 0.85)" : "rgba(255, 210, 110, 0.85)";
    g.lineWidth = 1.4;
    g.beginPath();
    g.moveTo(x, y);
    g.lineTo(x + Math.cos(a) * d, y + Math.sin(a) * d * 0.7);
    g.stroke();
  }
  g.restore();
}

// Player ship (Kittiwake), bow facing right (+x), scaled around origin (0, 0).
function drawKittiwake(g, x, y, scale, t, st) {
  const {
    heatRatio = 0, hullRatio = 1, burn = 0, retro = 0, venting = false,
    scram = false, braced = false, locked = false, upgrades = [],
    disrupt = {},
  } = st;
  const has = (id) => upgrades.includes(id);
  const heatGlow = clamp(heatRatio, 0, 1.3);
  const radCol = heatGlow > 0.85
    ? `rgba(255, ${Math.round(145 - Math.min(1, heatGlow - 0.85) * 100)}, 55, ${0.55 + 0.4 * Math.sin(t * 8)})`
    : `rgba(240, 110, 48, ${0.18 + heatGlow * 0.62})`;

  g.save();
  g.translate(x, y);
  g.scale(scale, scale);

  // Drive plumes (aft at -46, retro nozzles at +32)
  if (!venting && !scram) {
    const pPow = burn > 0 ? 1.35 : 0.45;
    drawPlume(g, -48, -7, 36, 4.2, t, -1, [90, 220, 255], pPow);
    drawPlume(g, -48, 7, 36, 4.2, t, -1, [90, 220, 255], pPow);
    if (retro > 0) {
      drawPlume(g, 28, -11, 24, 3, t, 1, [160, 235, 255], retro);
      drawPlume(g, 28, 11, 24, 3, t, 1, [160, 235, 255], retro);
    }
  }

  // Radiator wings (extended if `radiators` upgrade fitted)
  const radSpan = has("radiators") ? 34 : 26;
  const radW = has("radiators") ? 20 : 14;
  for (const s of [-1, 1]) {
    g.fillStyle = "#161d2b";
    g.beginPath();
    g.moveTo(-14, s * 8);
    g.lineTo(-22 - radW * 0.4, s * radSpan);
    g.lineTo(-22 - radW, s * (radSpan - 2));
    g.lineTo(-28, s * 8);
    g.closePath();
    g.fill();
    g.strokeStyle = "rgba(170, 200, 230, 0.4)";
    g.lineWidth = 0.9;
    g.stroke();
    // Glowing heat pipes
    g.fillStyle = radCol;
    g.beginPath();
    g.moveTo(-17, s * 11);
    g.lineTo(-23 - radW * 0.45, s * (radSpan - 3));
    g.lineTo(-23 - radW * 0.85, s * (radSpan - 4));
    g.lineTo(-25, s * 11);
    g.closePath();
    g.fill();
  }

  // Optional ventral drop tanks
  if (has("tanks") || has("tanks2") || has("tanks3")) {
    g.fillStyle = "#5b6d82";
    g.strokeStyle = "#f2a65a";
    g.lineWidth = 0.9;
    for (const tx of [-12, 2]) {
      g.fillRect(tx, 10, 10, 5.5);
      g.strokeRect(tx + 3, 10, 4, 5.5);
    }
  }

  // Aft engine pods
  g.fillStyle = "#2b374a";
  g.strokeStyle = "rgba(180,210,240,0.4)";
  g.lineWidth = 0.9;
  for (const ey of [-7, 7]) {
    g.beginPath();
    g.moveTo(-48, ey - 4);
    g.lineTo(-32, ey - 5);
    g.lineTo(-32, ey + 5);
    g.lineTo(-48, ey + 4);
    g.closePath();
    g.fill();
    g.stroke();
  }

  // Main hull body: rust-red & cream Union freighter with bow scoop
  const hullG = g.createLinearGradient(0, -14, 0, 14);
  hullG.addColorStop(0, "#d9cfc2");
  hullG.addColorStop(0.42, "#8f4a3c");
  hullG.addColorStop(0.75, "#42272a");
  hullG.addColorStop(1, "#221b24");
  g.fillStyle = hullG;
  g.beginPath();
  g.moveTo(-36, -10);
  g.lineTo(14, -11);
  g.lineTo(34, -12);
  g.lineTo(48, -7);
  g.lineTo(38, -2);
  g.lineTo(38, 2);
  g.lineTo(48, 7);
  g.lineTo(34, 12);
  g.lineTo(14, 11);
  g.lineTo(-36, 10);
  g.closePath();
  g.fill();
  g.strokeStyle = "rgba(225, 240, 255, 0.45)";
  g.lineWidth = 1;
  g.stroke();

  // Optional ablative plating
  if (has("plating")) {
    g.fillStyle = "#5c6778";
    g.fillRect(10, -11.5, 22, 23);
    g.strokeStyle = "#b0c4de";
    g.strokeRect(10, -11.5, 22, 23);
  }

  // Cargo well & dorsal stripe
  g.fillStyle = "#202838";
  g.fillRect(-10, -6.5, 26, 13);
  g.strokeStyle = "rgba(255, 196, 110, 0.55)";
  g.lineWidth = 0.8;
  g.strokeRect(-10, -6.5, 26, 13);

  // Aft raised bridge cab + cyan viewport
  g.fillStyle = "#485b73";
  g.fillRect(-26, -8, 12, 16);
  g.fillStyle = hullRatio < 0.35 ? "#ff6b6b" : "#9cf0ff";
  g.fillRect(-16, -5, 3, 10);

  // Dorsal gun mount (upgraded railgun turret if `turret` fitted)
  g.fillStyle = has("turret") ? "#8bb8d9" : "#6c7b8e";
  g.fillRect(14, -3.5, 7, 7);
  g.strokeStyle = has("turret") ? "#8ee6ff" : "#b8c7d9";
  g.lineWidth = has("turret") ? 2.2 : 1.5;
  g.beginPath();
  g.moveTo(20, 0);
  g.lineTo(has("turret") ? 36 : 30, 0);
  g.stroke();

  // Optional sensor array / jammer mast
  if (has("array") || has("ecm")) {
    g.strokeStyle = has("ecm") ? "#c792ff" : "#7fd8ff";
    g.lineWidth = 1.2;
    g.beginPath();
    g.moveTo(-20, -10);
    g.lineTo(-16, -18);
    g.stroke();
    if (has("ecm")) glowDot(g, -16, -18, 5, "rgba(210,140,255,0.8)", "rgba(150,80,255,0)");
  }

  // Damage state: scorch marks and red beacon when battered
  if (hullRatio < 0.65) {
    g.fillStyle = "rgba(15, 10, 12, 0.65)";
    g.beginPath();
    g.arc(6, 4, 5.5, 0, TAU);
    g.arc(-18, -5, 4, 0, TAU);
    g.fill();
  }
  if (hullRatio < 0.35 && Math.sin(t * 7) > 0) {
    glowDot(g, -22, 0, 10, "rgba(255, 80, 80, 0.9)", "rgba(255, 40, 40, 0)");
  }

  // Subsystem disruption arcs
  if (disrupt.drives > 0) drawSparks(g, -40, 0, t, 11);
  if (disrupt.weapons > 0) drawSparks(g, 24, 0, t, 29);

  // Vent vapour plumes
  if (venting) {
    g.save();
    g.globalCompositeOperation = "lighter";
    for (const s of [-1, 1]) {
      const k = (t * 2.2 + (s > 0 ? 0.5 : 0)) % 1;
      g.fillStyle = `rgba(195, 240, 255, ${(1 - k) * 0.42})`;
      g.beginPath();
      g.ellipse(-26 - k * 10, s * (22 + k * 18), 6 + k * 8, 4 + k * 6, 0, 0, TAU);
      g.fill();
    }
    g.restore();
  }

  if (braced) drawBraceShield(g, 14, 0, 44, 24, 1, 0.72);
  if (scram) {
    g.strokeStyle = `rgba(255, 70, 70, ${0.4 + 0.45 * Math.sin(t * 10)})`;
    g.lineWidth = 2;
    g.beginPath();
    g.arc(-12, 0, 32, 0, TAU);
    g.stroke();
  }
  if (locked) drawReticle(g, 0, 0, 40, "rgba(255, 105, 97, 0.92)", t);

  g.restore();
}

// Enemy ships, bow facing left (-x), drawn from ShipProfile silhouette & accent.
function drawEnemyHull(g, silhouette, accent, heatGlow, hullRatio, t, upgrades = null) {
  const radCol = heatGlow > 0.85
    ? `rgba(255, 95, 55, ${0.65 + 0.3 * Math.sin(t * 8)})`
    : `rgba(255, 115, 50, ${0.15 + heatGlow * 0.6})`;
  const colLight = "#b7c4d6";
  const colMid = "#3b4759";
  const colDark = "#181f2b";

  if (silhouette === "tugs") {
    // Twin staggered converted ore tugs with bow cutters & oversize stern drives
    for (const [ox, oy, sc] of [[-4, -14, 0.86], [6, 13, 0.94]]) {
      g.save();
      g.translate(ox, oy);
      g.scale(sc, sc);
      // Grapple claws
      g.strokeStyle = colLight;
      g.lineWidth = 1.8;
      g.beginPath();
      g.moveTo(-26, -7); g.lineTo(-36, -10); g.lineTo(-39, -4);
      g.moveTo(-26, 7); g.lineTo(-36, 10); g.lineTo(-39, 4);
      g.stroke();
      // Boxy heavy tug hull
      const gr = g.createLinearGradient(0, -12, 0, 12);
      gr.addColorStop(0, "#7f8b9c");
      gr.addColorStop(0.5, colMid);
      gr.addColorStop(1, colDark);
      g.fillStyle = gr;
      g.beginPath();
      g.moveTo(-28, -9); g.lineTo(24, -11); g.lineTo(30, -6);
      g.lineTo(30, 6); g.lineTo(24, 11); g.lineTo(-28, 9);
      g.closePath();
      g.fill();
      g.strokeStyle = "rgba(210,225,245,0.35)";
      g.stroke();
      // Accent hazard stripe
      g.fillStyle = accent;
      g.fillRect(-14, -9, 7, 18);
      // Cutting laser stub
      g.strokeStyle = "#ffd36b";
      g.lineWidth = 1.6;
      g.beginPath(); g.moveTo(-28, 0); g.lineTo(-36, 0); g.stroke();
      // Radiator fins
      g.fillStyle = radCol;
      g.fillRect(10, -14, 10, 3);
      g.fillRect(10, 11, 10, 3);
      g.restore();
    }
    return;
  }

  if (silhouette === "corsair") {
    // Sleek asymmetric refitted courier with swept bow fins & dorsal gun pod
    for (const s of [-1, 1]) {
      g.fillStyle = "#171d29";
      g.beginPath();
      g.moveTo(14, s * 8); g.lineTo(28, s * 25); g.lineTo(36, s * 22); g.lineTo(26, s * 8);
      g.closePath();
      g.fill();
      g.fillStyle = radCol;
      g.fillRect(18, s * (s > 0 ? 12 : 20), 9, 8);
    }
    const gr = g.createLinearGradient(0, -14, 0, 14);
    gr.addColorStop(0, "#aeb8cc");
    gr.addColorStop(0.45, "#424a62");
    gr.addColorStop(1, "#181a28");
    g.fillStyle = gr;
    g.beginPath();
    g.moveTo(-46, 0); g.lineTo(-18, -12); g.lineTo(28, -10);
    g.lineTo(40, -5); g.lineTo(40, 5); g.lineTo(28, 10); g.lineTo(-18, 12);
    g.closePath();
    g.fill();
    g.strokeStyle = "rgba(235, 220, 255, 0.4)";
    g.stroke();
    // Corsair accent stripe & dorsal pod
    g.fillStyle = accent;
    g.beginPath();
    g.moveTo(-26, -6); g.lineTo(-4, -9); g.lineTo(-8, 9); g.lineTo(-26, 6);
    g.closePath();
    g.fill();
    g.fillStyle = "#6c7a94";
    g.fillRect(-16, -4, 12, 8);
    g.strokeStyle = accent;
    g.lineWidth = 2;
    g.beginPath(); g.moveTo(-16, 0); g.lineTo(-34, 0); g.stroke();
    return;
  }

  if (silhouette === "drone") {
    // Geometric Machine-Mind tri-wing interceptor with glowing central eye
    g.fillStyle = "#111924";
    g.strokeStyle = rgba(accent, 0.65);
    g.lineWidth = 1.2;
    for (const s of [-1, 1]) {
      g.beginPath();
      g.moveTo(-12, s * 6);
      g.lineTo(14, s * 27);
      g.lineTo(32, s * 19);
      g.lineTo(18, s * 5);
      g.closePath();
      g.fill();
      g.stroke();
      g.fillStyle = radCol;
      g.fillRect(10, s * (s > 0 ? 11 : 19), 11, 7);
      g.fillStyle = "#111924";
    }
    // Diamond core
    g.beginPath();
    g.moveTo(-44, 0); g.lineTo(0, -13); g.lineTo(36, 0); g.lineTo(0, 13);
    g.closePath();
    g.fill();
    g.stroke();
    // Pulsing machine-mind sensor eye
    glowDot(g, -14, 0, 11, rgba(accent, 0.95), rgba(accent, 0));
    g.fillStyle = "#eafffa";
    g.beginPath();
    g.arc(-14, 0, 3.2, 0, TAU);
    g.fill();
    return;
  }

  // Default: sleek angular Patrol Gunship
  for (const s of [-1, 1]) {
    g.fillStyle = "#141a26";
    g.beginPath();
    g.moveTo(10, s * 9); g.lineTo(22, s * 28); g.lineTo(34, s * 26); g.lineTo(28, s * 9);
    g.closePath();
    g.fill();
    g.fillStyle = radCol;
    g.fillRect(14, s * (s > 0 ? 13 : 22), 12, 9);
  }
  const gr = g.createLinearGradient(0, -15, 0, 15);
  gr.addColorStop(0, "#94a6bd");
  gr.addColorStop(0.45, "#3a485e");
  gr.addColorStop(1, "#161b28");
  g.fillStyle = gr;
  g.beginPath();
  g.moveTo(-48, -2); g.lineTo(-22, -13); g.lineTo(32, -12);
  g.lineTo(42, -7); g.lineTo(42, 7); g.lineTo(32, 12); g.lineTo(-22, 13); g.lineTo(-48, 2);
  g.closePath();
  g.fill();
  g.strokeStyle = "rgba(215, 232, 250, 0.45)";
  g.lineWidth = 1;
  g.stroke();
  // Faction stripe + spinal railgun
  g.fillStyle = accent;
  g.fillRect(4, -11, 8, 22);
  g.strokeStyle = "#cbd8e8";
  g.lineWidth = 2.4;
  g.beginPath();
  g.moveTo(-10, 0); g.lineTo(-50, 0);
  g.stroke();
  // Bridge slit
  g.fillStyle = hullRatio < 0.35 ? "#ff5252" : accent;
  g.fillRect(8, -5, 4, 10);
}

function drawEnemyShip(g, x, y, scale, t, st) {
  const {
    silhouette = "gunship", accent = "#ff7a5c", heatRatio = 0, hullRatio = 1,
    burn = 0, retro = 0, venting = false, scram = false, braced = false,
    locked = false, disrupt = {},
  } = st;
  const plumeCol = silhouette === "drone" ? [95, 255, 215] : hexRgb(accent);

  g.save();
  g.translate(x, y);
  g.scale(scale, scale);

  // Thruster plumes (aft at +40, retro at -30)
  if (!venting && !scram) {
    const pPow = burn > 0 ? 1.3 : 0.42;
    if (silhouette === "tugs") {
      drawPlume(g, 28, -14, 28, 3.8, t, 1, plumeCol, pPow);
      drawPlume(g, 38, 13, 30, 4.0, t, 1, plumeCol, pPow);
    } else {
      drawPlume(g, 40, -5, 34, 3.6, t, 1, plumeCol, pPow);
      drawPlume(g, 40, 5, 34, 3.6, t, 1, plumeCol, pPow);
    }
    if (retro > 0) {
      drawPlume(g, -28, -10, 22, 2.8, t, -1, [200, 230, 255], retro);
      drawPlume(g, -28, 10, 22, 2.8, t, -1, [200, 230, 255], retro);
    }
  }

  drawEnemyHull(g, silhouette, accent, clamp(heatRatio, 0, 1.3), hullRatio, t);

  if (hullRatio < 0.65) {
    g.fillStyle = "rgba(12, 8, 10, 0.7)";
    g.beginPath();
    g.arc(-8, 4, 5, 0, TAU);
    g.arc(14, -4, 4, 0, TAU);
    g.fill();
  }
  if (hullRatio < 0.35 && Math.sin(t * 7 + 1.4) > 0) {
    glowDot(g, 16, 0, 10, "rgba(255, 80, 80, 0.9)", "rgba(255, 40, 40, 0)");
  }
  if (disrupt.drives > 0) drawSparks(g, 32, 0, t, 43);
  if (disrupt.weapons > 0) drawSparks(g, -24, 0, t, 61);

  if (venting) {
    g.save();
    g.globalCompositeOperation = "lighter";
    for (const s of [-1, 1]) {
      const k = (t * 2.2 + (s > 0 ? 0.5 : 0)) % 1;
      g.fillStyle = `rgba(195, 240, 255, ${(1 - k) * 0.4})`;
      g.beginPath();
      g.ellipse(20 + k * 10, s * (20 + k * 16), 6 + k * 7, 4 + k * 5, 0, 0, TAU);
      g.fill();
    }
    g.restore();
  }

  if (braced) drawBraceShield(g, -14, 0, 44, 24, -1, 0.72);
  if (scram) {
    g.strokeStyle = `rgba(255, 70, 70, ${0.4 + 0.45 * Math.sin(t * 10)})`;
    g.lineWidth = 2;
    g.beginPath();
    g.arc(10, 0, 32, 0, TAU);
    g.stroke();
  }
  if (locked) drawReticle(g, 0, 0, 40, "rgba(79, 195, 247, 0.95)", t);

  g.restore();
}

// Small scanner badge drawn in the encounter choice dialog.
export function drawShipBadge(canvas, silhouette = "gunship", accent = "#ff7a5c") {
  if (!canvas) return;
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = canvas.clientWidth || 120;
  const h = canvas.clientHeight || 56;
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const g = canvas.getContext("2d");
  g.scale(dpr, dpr);
  g.fillStyle = "#060b14";
  g.fillRect(0, 0, w, h);
  // Faint scanlines
  g.fillStyle = "rgba(120, 190, 255, 0.05)";
  for (let y = 0; y < h; y += 3) g.fillRect(0, y, w, 1);
  drawEnemyShip(g, w * 0.52, h * 0.5, Math.min(w / 120, h / 56) * 0.9, 1.2, {
    silhouette, accent, heatRatio: 0.25, hullRatio: 1, burn: 0.4,
  });
}

// ---- theatre canvas & animation controller ---------------------------------------------
const STARS = Array.from({ length: 72 }, (_, i) => ({
  x: hash01(i * 17 + 3),
  y: hash01(i * 31 + 7),
  s: hash01(i * 43 + 11) > 0.85 ? 1.8 : 1.1,
  a: 0.25 + hash01(i * 59 + 19) * 0.65,
  sp: 0.008 + hash01(i * 71 + 23) * 0.02,
}));

const RANGE_GAP = [96, 196, 316, 444, 540]; // px between Kittiwake and enemy per band 0..4

function shipsPositions(rangeVal) {
  const r = clamp(rangeVal, 0, 4);
  const lo = Math.floor(r);
  const hi = Math.min(4, lo + 1);
  const gap = mix(RANGE_GAP[lo], RANGE_GAP[hi], r - lo);
  const cx = CANVAS_W * 0.5;
  const xP = clamp(cx - gap * 0.5, 92, cx - 44);
  const xE = clamp(cx + gap * 0.5, cx + 44, CANVAS_W - 92);
  return { xP, xE };
}

function targetOffset(target, side) {
  const dir = side === "enemy" ? -1 : 1;
  if (target === "drives") return [dir * -32, 0];
  if (target === "weapons") return [dir * 16, -2];
  if (target === "radiators") return [dir * -20, -18];
  return [0, 0];
}

function createTheatre(canvas) {
  const g = canvas.getContext("2d");
  const trauma = new Trauma({ maxPx: 9, maxRot: 0.01, decay: 2.2 });
  let raf = 0;
  let lastNow = 0;
  let state = null;   // current battle view
  let pick = null;    // current planning pick
  let anim = null;    // active round playback state
  let particles = []; // sparks, vapour, debris
  let floats = [];    // floating combat captions
  let dirty = true;

  function resize() {
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = Math.round(CANVAS_W * dpr);
    const h = Math.round(CANVAS_H * dpr);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
      dirty = true;
    }
  }

  function spawnParticles(x, y, colour, count = 14, speed = 75) {
    if (reducedMotion()) return;
    for (let i = 0; i < count; i++) {
      const a = Math.random() * TAU;
      const v = (0.35 + Math.random() * 0.85) * speed;
      particles.push({
        x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v,
        life: 0, max: 0.35 + Math.random() * 0.4,
        r: 1.4 + Math.random() * 2.2, colour,
      });
    }
  }

  function spawnFloat(x, y, text, colour = "#eaf2ff") {
    floats.push({ x, y, text, colour, life: 0, max: 1.15 });
  }

  function drawWeaponEffect(x0, y0, x1, y1, style, k, hit) {
    if (k <= 0 || k >= 1) return;
    g.save();
    g.globalCompositeOperation = "lighter";
    const endX = hit ? x1 : x1 + (x1 > x0 ? 60 : -60);
    const endY = hit ? y1 : y1 + (y1 > 120 ? -24 : 24);
    if (style === "laser" || style === "lance") {
      const alpha = Math.sin(k * Math.PI);
      g.strokeStyle = style === "lance" ? `rgba(90, 255, 220, ${alpha})` : `rgba(255, 190, 80, ${alpha})`;
      g.lineWidth = style === "lance" ? 3.5 : 2.2;
      g.beginPath();
      g.moveTo(x0, y0);
      g.lineTo(mix(x0, endX, Math.min(1, k * 2.2)), mix(y0, endY, Math.min(1, k * 2.2)));
      g.stroke();
      g.strokeStyle = `rgba(255, 255, 255, ${alpha * 0.8})`;
      g.lineWidth = 1;
      g.stroke();
    } else if (style === "autocannon") {
      for (let i = 0; i < 3; i++) {
        const u = k * 1.4 - i * 0.18;
        if (u <= 0 || u >= 1) continue;
        const px0 = mix(x0, endX, Math.max(0, u - 0.12));
        const py0 = mix(y0, endY, Math.max(0, u - 0.12)) + (i - 1) * 4;
        const px1 = mix(x0, endX, Math.min(1, u));
        const py1 = mix(y0, endY, Math.min(1, u)) + (i - 1) * 4;
        g.strokeStyle = "rgba(255, 120, 110, 0.95)";
        g.lineWidth = 2;
        g.beginPath(); g.moveTo(px0, py0); g.lineTo(px1, py1); g.stroke();
      }
    } else {
      // Railgun cyan hypersonic slug
      const u = clamp(k * 1.6, 0, 1);
      const px0 = mix(x0, endX, Math.max(0, u - 0.25));
      const py0 = mix(y0, endY, Math.max(0, u - 0.25));
      const px1 = mix(x0, endX, u);
      const py1 = mix(y0, endY, u);
      g.strokeStyle = "rgba(110, 225, 255, 0.95)";
      g.lineWidth = 3;
      g.beginPath(); g.moveTo(px0, py0); g.lineTo(px1, py1); g.stroke();
      g.strokeStyle = "#ffffff";
      g.lineWidth = 1.2;
      g.stroke();
    }
    g.restore();
  }

  function drawFrame(now) {
    resize();
    const dtMs = lastNow ? Math.min(50, now - lastNow) : 16;
    lastNow = now;
    const t = now * 0.001;
    const rm = reducedMotion();

    trauma.update(dtMs, now);

    // Advance particles & floats
    const dt = dtMs * 0.001;
    for (let i = particles.length - 1; i >= 0; i--) {
      const p = particles[i];
      p.life += dt;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      if (p.life >= p.max) particles.splice(i, 1);
    }
    for (let i = floats.length - 1; i >= 0; i--) {
      const f = floats[i];
      f.life += dt;
      f.y -= 16 * dt;
      if (f.life >= f.max) floats.splice(i, 1);
    }

    const dpr = canvas.width / CANVAS_W;
    g.save();
    g.scale(dpr, dpr);

    // Backdrop gradient
    const accent = (state && state.enemy && state.enemy.accent) || "#4fc3f7";
    const bg = g.createLinearGradient(0, 0, 0, CANVAS_H);
    bg.addColorStop(0, "#04070f");
    bg.addColorStop(1, "#0b1322");
    g.fillStyle = bg;
    g.fillRect(0, 0, CANVAS_W, CANVAS_H);

    // Subtle regional/enemy aura glow
    const glow = g.createRadialGradient(CANVAS_W * 0.78, CANVAS_H * 0.3, 10, CANVAS_W * 0.78, CANVAS_H * 0.3, 240);
    glow.addColorStop(0, rgba(accent, 0.12));
    glow.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = glow;
    g.fillRect(0, 0, CANVAS_W, CANVAS_H);

    // Camera shake transform
    g.translate(CANVAS_W * 0.5 + trauma.x, CANVAS_H * 0.5 + trauma.y);
    g.rotate(trauma.rot);
    g.translate(-CANVAS_W * 0.5, -CANVAS_H * 0.5);

    // Starfield
    for (const s of STARS) {
      const drift = rm ? 0 : (t * s.sp) % 1;
      const sx = ((s.x - drift + 1) % 1) * CANVAS_W;
      const sy = s.y * (CANVAS_H - 30);
      g.fillStyle = `rgba(215, 232, 255, ${s.a})`;
      g.fillRect(sx, sy, s.s, s.s);
    }

    // Distant planetary limb at bottom right
    g.save();
    const plG = g.createRadialGradient(CANVAS_W * 0.85, CANVAS_H + 140, 120, CANVAS_W * 0.85, CANVAS_H + 140, 210);
    plG.addColorStop(0, "#101c30");
    plG.addColorStop(0.82, "#192d4a");
    plG.addColorStop(0.95, rgba(accent, 0.25));
    plG.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = plG;
    g.beginPath();
    g.arc(CANVAS_W * 0.85, CANVAS_H + 140, 210, Math.PI, TAU);
    g.fill();
    g.restore();

    let kAnim = 0;
    if (state) {
      const b = state;
      const e = b.enemy;
      let rangeVis = b.range;
      let pMan = pick ? pick.m : "hold";
      let eMan = "hold";
      let pOrd = pick ? pick.o : "fire";
      let eOrd = null;
      let pTgt = pick ? pick.t : "hull";
      let eTgt = "hull";
      let pRecoil = 0;
      let eRecoil = 0;

      if (anim) {
        kAnim = clamp((now - anim.start) / anim.ms, 0, 1);
        const moveK = easeOut(clamp(kAnim / 0.35, 0, 1));
        rangeVis = mix(anim.range0, anim.range1, moveK);
        pMan = anim.pMan;
        eMan = anim.eMan;
        pOrd = anim.pOrd;
        eOrd = anim.eOrd;
        pTgt = anim.pTgt;
        eTgt = anim.eTgt;

        // Trigger timed events once as kAnim crosses thresholds
        for (const cue of anim.cues) {
          if (!cue.done && kAnim >= cue.at) {
            cue.done = true;
            cue.run();
          }
        }
        if (kAnim >= 0.55 && kAnim <= 0.9) {
          const rk = Math.sin(((kAnim - 0.55) / 0.35) * Math.PI);
          if (anim.pShot) pRecoil = -6 * rk;
          if (anim.eShot) eRecoil = 6 * rk;
        }
      }

      const { xP, xE } = shipsPositions(rangeVis);
      const bobP = rm ? 0 : Math.sin(t * 1.9) * 2.2;
      const bobE = rm ? 0 : Math.sin(t * 1.7 + 1.8) * 2.4;
      const shipY = 108;

      // Range ruler at bottom of theatre
      const nBands = b.bands.length;
      const rulerY = CANVAS_H - 22;
      g.strokeStyle = "rgba(255,255,255,0.12)";
      g.lineWidth = 1;
      g.beginPath();
      g.moveTo(46, rulerY);
      g.lineTo(CANVAS_W - 46, rulerY);
      g.stroke();
      for (let i = 0; i <= nBands; i++) {
        const bx = mix(64, CANVAS_W - 64, i / nBands);
        const isHere = Math.round(rangeVis) === i;
        const isPref = i >= e.preferred[0] && i <= e.preferred[1];
        g.fillStyle = isHere ? "#4fc3f7" : isPref ? rgba(e.accent, 0.8) : "rgba(255,255,255,0.28)";
        g.beginPath();
        g.arc(bx, rulerY, isHere ? 4.5 : 2.8, 0, TAU);
        g.fill();
        if (isPref) {
          g.strokeStyle = rgba(e.accent, 0.55);
          g.lineWidth = 1.5;
          g.beginPath();
          g.moveTo(bx - 14, rulerY + 6);
          g.lineTo(bx + 14, rulerY + 6);
          g.stroke();
        }
        g.fillStyle = isHere ? "#ffffff" : "rgba(185,202,228,0.68)";
        g.font = isHere ? "600 10px system-ui, sans-serif" : "10px system-ui, sans-serif";
        g.textAlign = "center";
        g.fillText(i >= nBands ? "CLEAR" : b.bands[i].toUpperCase(), bx, rulerY - 9);
      }

      // Draw Player Ship (left)
      const pShipX = xP + pRecoil;
      const pShipY = shipY + bobP;
      const pHull = anim && kAnim < 0.7 ? anim.pHull0 : b.hull;
      const pHeat = anim && kAnim < 0.5 ? anim.pHeat0 : b.heat;
      const pBurn = pMan === "close" ? 1 : pMan === "hold" ? 0.15 : 0;
      const pRetro = pMan === "break" ? 1 : 0;
      const pVent = anim ? (pOrd === "vent" && kAnim > 0.2 && kAnim < 0.85) : pOrd === "vent";
      drawKittiwake(g, pShipX, pShipY, 1.05, t, {
        heatRatio: pHeat / Math.max(1, b.heat_max),
        hullRatio: pHull / Math.max(1, b.hull_max),
        burn: pBurn,
        retro: pRetro,
        venting: pVent,
        scram: b.scram,
        braced: anim ? (pOrd === "brace" && kAnim > 0.2) : pOrd === "brace",
        locked: false,
        upgrades: b.upgrades || [],
        disrupt: b.disrupt || {},
      });
      // Enemy lock reticle sits over player when enemy has lock on player
      if (e.locked) drawReticle(g, pShipX, pShipY, 44, "rgba(255, 105, 97, 0.85)", t);

      // Draw Enemy Ship (right)
      const eShipX = xE + eRecoil;
      const eShipY = shipY + bobE;
      const eHull = anim && kAnim < 0.7 ? anim.eHull0 : e.hull;
      const eHeatRaw = anim && kAnim < 0.5 ? anim.eHeat0 : e.heat;
      const eHeatRatio = eHeatRaw !== null
        ? eHeatRaw / Math.max(1, e.heat_max || b.heat_max)
        : e.heat_band === "hot" ? 0.95 : e.heat_band === "warm" ? 0.55 : 0.2;
      const eBurn = anim && eMan === "close" ? 1 : 0.15;
      const eRetro = anim && eMan === "break" ? 1 : 0;
      const eVent = anim && eOrd === "vent" && kAnim > 0.2 && kAnim < 0.85;
      drawEnemyShip(g, eShipX, eShipY, 1.05, t, {
        silhouette: e.silhouette,
        accent: e.accent,
        heatRatio: eHeatRatio,
        hullRatio: eHull / Math.max(1, e.hull_max),
        burn: eBurn,
        retro: eRetro,
        venting: eVent,
        scram: e.scram,
        braced: anim && eOrd === "brace" && kAnim > 0.2,
        locked: b.locked,
        disrupt: e.disrupt || {},
      });

      // Planning preview overlays when idle (not animating, not ended)
      if (!anim && pick && !state._ended) {
        if (pick.o === "fire" && b.range > 0 && b.range < nBands) {
          const [ox, oy] = targetOffset(pTgt, "enemy");
          const tx = eShipX + ox;
          const ty = eShipY + oy;
          g.save();
          g.strokeStyle = "rgba(255, 120, 100, 0.55)";
          g.setLineDash([5, 4]);
          g.lineWidth = 1.4;
          g.beginPath();
          g.moveTo(pShipX + 34, pShipY);
          g.lineTo(tx, ty);
          g.stroke();
          g.setLineDash([]);
          g.strokeStyle = "rgba(255, 150, 120, 0.9)";
          g.beginPath();
          g.arc(tx, ty, 9, 0, TAU);
          g.stroke();
          g.restore();
        } else if (pick.o === "lock") {
          g.save();
          g.strokeStyle = "rgba(79, 195, 247, 0.55)";
          g.lineWidth = 1.4;
          const rScan = 24 + ((t * 45) % 40);
          g.beginPath();
          g.arc(pShipX + 20, pShipY, rScan, -0.45, 0.45);
          g.stroke();
          g.restore();
        } else if (pick.o === "jam") {
          g.save();
          g.strokeStyle = `rgba(186, 120, 255, ${0.4 + 0.3 * Math.sin(t * 6)})`;
          g.lineWidth = 1.5;
          for (let r = 24; r <= 48; r += 12) {
            g.beginPath();
            g.arc(pShipX, pShipY, r + ((t * 14) % 12), -0.9, 0.9);
            g.stroke();
          }
          g.restore();
        }
        // Thrust chevron
        if (pMan !== "hold") {
          g.fillStyle = "rgba(120, 225, 255, 0.78)";
          const dir = pMan === "close" ? 1 : -1;
          const ax = pShipX + dir * 58;
          g.beginPath();
          g.moveTo(ax + dir * 10, pShipY);
          g.lineTo(ax - dir * 2, pShipY - 6);
          g.lineTo(ax - dir * 2, pShipY + 6);
          g.closePath();
          g.fill();
        }
      }

      // Active round combat effects
      if (anim) {
        // EW jam rings
        if (kAnim > 0.15 && kAnim < 0.75) {
          const jk = (kAnim - 0.15) / 0.6;
          if (pOrd === "jam") {
            g.strokeStyle = `rgba(190, 130, 255, ${(1 - jk) * 0.7})`;
            g.lineWidth = 2;
            g.beginPath();
            g.arc(pShipX, pShipY, 20 + jk * 85, 0, TAU);
            g.stroke();
          }
          if (eOrd === "jam") {
            g.strokeStyle = `rgba(190, 130, 255, ${(1 - jk) * 0.7})`;
            g.lineWidth = 2;
            g.beginPath();
            g.arc(eShipX, eShipY, 20 + jk * 85, 0, TAU);
            g.stroke();
          }
        }
        // Weapon shots
        if (kAnim >= 0.5 && kAnim <= 0.98) {
          const sk = (kAnim - 0.5) / 0.48;
          if (anim.pShot) {
            const [ox, oy] = targetOffset(anim.pShot.data.target, "enemy");
            drawWeaponEffect(pShipX + 34, pShipY, eShipX + ox, eShipY + oy, state.upgrades && state.upgrades.includes("turret") ? "railgun" : "autocannon", sk, anim.pShot.data.hit);
          }
          if (anim.eShot) {
            const [ox, oy] = targetOffset(anim.eShot.data.target, "player");
            drawWeaponEffect(eShipX - 36, eShipY, pShipX + ox, pShipY + oy, e.weapon_style, sk, anim.eShot.data.hit);
          }
        }
        // Grapple harpoons on board ending
        if (anim.endHow === "board" && kAnim > 0.6) {
          const hk = clamp((kAnim - 0.6) / 0.3, 0, 1);
          g.strokeStyle = "#ffd36b";
          g.lineWidth = 1.6;
          for (const dy of [-10, 10]) {
            g.beginPath();
            g.moveTo(pShipX + 32, pShipY + dy);
            g.lineTo(mix(pShipX + 32, eShipX - 28, hk), pShipY + dy * 0.7);
            g.stroke();
          }
        }
      }

      // Particles
      g.save();
      g.globalCompositeOperation = "lighter";
      for (const p of particles) {
        const a = 1 - p.life / p.max;
        g.fillStyle = `rgba(${p.colour[0]},${p.colour[1]},${p.colour[2]},${a})`;
        g.beginPath();
        g.arc(p.x, p.y, p.r * a, 0, TAU);
        g.fill();
      }
      g.restore();

      // Floating combat callouts
      for (const f of floats) {
        const a = f.life < 0.15 ? f.life / 0.15 : 1 - Math.max(0, (f.life - 0.7) / (f.max - 0.7));
        g.save();
        g.globalAlpha = clamp(a, 0, 1);
        g.font = "700 12px system-ui, sans-serif";
        g.textAlign = "center";
        g.fillStyle = "rgba(4,7,14,0.8)";
        g.fillText(f.text, f.x + 1, f.y + 1);
        g.fillStyle = f.colour;
        g.fillText(f.text, f.x, f.y);
        g.restore();
      }

      // Ship captions in corners
      g.fillStyle = "rgba(220,234,255,0.75)";
      g.font = "600 11px system-ui, sans-serif";
      g.textAlign = "left";
      g.fillText(b._shipName || "Kittiwake", 14, 20);
      g.textAlign = "right";
      g.fillStyle = rgba(e.accent, 0.95);
      g.fillText(b.name, CANVAS_W - 14, 20);
    }

    g.restore();

    if (anim && kAnim >= 1) {
      if (anim.timer) clearTimeout(anim.timer);
      for (const c of anim.cues) {
        if (!c.done) { c.done = true; c.run(); }
      }
      const done = anim.done;
      anim = null;
      done();
    }

    if (!rm || anim || particles.length || floats.length || trauma.level > 0.01) {
      raf = requestAnimationFrame(drawFrame);
    } else {
      raf = 0;
    }
    dirty = false;
  }

  function wake() {
    if (!raf && canvas.isConnected) {
      lastNow = 0;
      raf = requestAnimationFrame(drawFrame);
    }
  }

  return {
    setState(b, p) {
      state = b;
      pick = p;
      dirty = true;
      wake();
      if (reducedMotion()) drawFrame(performance.now());
    },
    playRound(beforeBattle, out, action, sfx, onComplete) {
      const evs = out.events || [];
      const roundEv = evs.find((e) => e.kind === "battle_round");
      const endEv = evs.find((e) => e.kind === "battle_ended");
      const shots = evs.filter((e) => e.kind === "battle_shot");
      const locks = evs.filter((e) => e.kind === "battle_lock");
      const sysHits = evs.filter((e) => e.kind === "battle_system_hit");
      const scrams = evs.filter((e) => e.kind === "battle_scram");

      const pShot = shots.find((e) => e.data.side === "player") || null;
      const eShot = shots.find((e) => e.data.side === "enemy") || null;
      const range0 = roundEv ? roundEv.data.range_before : beforeBattle.range;
      const range1 = roundEv ? roundEv.data.range : beforeBattle.range;
      const [pMan, pOrd, pTgt] = roundEv ? roundEv.data.mine : [action.manoeuvre || "hold", action.order || "hold", action.target || "hull"];
      const [eMan, eOrd, eTgt] = roundEv ? roundEv.data.theirs : ["break", "hold", "hull"];
      const endHow = endEv ? endEv.data.how : null;

      const { xP, xE } = shipsPositions(range1);
      const cues = [];

      // Beat 1: burn / helm contest
      cues.push({
        at: 0.04,
        done: false,
        run: () => {
          if (pMan !== "hold" || eMan !== "hold") sfx.campaign("battle_burn");
          if (roundEv && roundEv.data.contest) {
            const c = roundEv.data.contest;
            const msg = c === "won" ? "HELM CONTEST WON" : c === "lost" ? "OUTMANOEUVRED" : "HELM TIE";
            const col = c === "won" ? "#66d98f" : c === "lost" ? "#ff7a5c" : "#ffd36b";
            spawnFloat(CANVAS_W * 0.5, 42, msg, col);
          }
        },
      });

      // Beat 2: vent / jam / lock / brace
      cues.push({
        at: 0.28,
        done: false,
        run: () => {
          if (pOrd === "vent") { sfx.campaign("battle_vent"); spawnFloat(xP, 62, "VENTING", "#9ce8ff"); }
          if (pOrd === "jam") { sfx.campaign("battle_jam"); spawnFloat(xP, 62, "JAMMING", "#d19cff"); }
          if (pOrd === "brace") { sfx.campaign("battle_brace"); spawnFloat(xP, 62, "BRACED", "#66d98f"); }
          if (pOrd === "lock") { sfx.campaign("battle_lock"); }
          for (const l of locks) {
            const x = l.data.side === "player" ? xE : xP;
            if (l.data.active) spawnFloat(x, 60, "TARGET LOCKED", l.data.side === "player" ? "#4fc3f7" : "#ff6b6b");
            else if (l.data.broken) spawnFloat(x, 60, "LOCK BROKEN", "#d19cff");
            else if (l.data.spoofed) spawnFloat(x, 60, "LOCK SPOOFED", "#ffd36b");
          }
        },
      });

      // Beat 3: weapon shots & impacts
      cues.push({
        at: 0.58,
        done: false,
        run: () => {
          if (pShot || eShot) sfx.campaign("battle_fire");
        },
      });
      cues.push({
        at: 0.78,
        done: false,
        run: () => {
          const hitAny = (pShot && pShot.data.hit) || (eShot && eShot.data.hit);
          if (hitAny) sfx.campaign("battle_hit");
          if (pShot) {
            const [ox, oy] = targetOffset(pShot.data.target, "enemy");
            const hx = xE + ox, hy = 108 + oy;
            if (pShot.data.hit) {
              trauma.add(0.42, [1, 0]);
              spawnParticles(hx, hy, [255, 175, 95], 16, 85);
              const sh = sysHits.find((e) => e.data.side === "enemy");
              let tag = `-${pShot.data.damage}`;
              if (sh && sh.data.blocked) tag += " · BRACED";
              else if (sh && sh.data.system === "radiators") tag += ` · +${sh.data.heat_delta} HEAT`;
              else if (sh) tag += ` · ${sh.data.system.toUpperCase()} −1`;
              spawnFloat(hx, hy - 28, tag, "#ffd36b");
            } else {
              spawnFloat(xE, 78, "MISS", "#9fb2cc");
            }
          }
          if (eShot) {
            const [ox, oy] = targetOffset(eShot.data.target, "player");
            const hx = xP + ox, hy = 108 + oy;
            if (eShot.data.hit) {
              trauma.add(0.5, [-1, 0]);
              spawnParticles(hx, hy, [255, 110, 95], 16, 85);
              const sh = sysHits.find((e) => e.data.side === "player");
              let tag = `-${eShot.data.damage} HULL`;
              if (sh && sh.data.blocked) tag += " · BRACED";
              else if (sh && sh.data.system === "radiators") tag += ` · +${sh.data.heat_delta} HEAT`;
              else if (sh) tag += ` · ${sh.data.system.toUpperCase()} −1`;
              spawnFloat(hx, hy - 28, tag, "#ff7a6b");
            } else {
              spawnFloat(xP, 78, "EVADED", "#88c8ff");
            }
          }
          if (sysHits.some((e) => !e.data.blocked)) sfx.campaign("battle_system_hit");
        },
      });

      // Beat 4: scrams & endings
      cues.push({
        at: 0.92,
        done: false,
        run: () => {
          if (scrams.length) sfx.campaign("battle_scram");
          for (const sc of scrams) {
            const sx = sc.data.side === "player" ? xP : xE;
            trauma.add(0.55);
            spawnParticles(sx, 108, [255, 80, 60], 22, 95);
            spawnFloat(sx, 50, "REACTOR SCRAM", "#ff5252");
          }
          if (endHow === "win") {
            sfx.campaign("battle_win");
            trauma.add(0.7);
            spawnParticles(xE, 108, [255, 165, 80], 32, 115);
            spawnFloat(xE, 52, "TARGET DISABLED", "#66d98f");
          } else if (endHow === "escape") {
            sfx.campaign("battle_escape");
            spawnFloat(xP, 52, "ESCAPED", "#4fc3f7");
          } else if (endHow === "board") {
            spawnFloat(CANVAS_W * 0.5, 52, "GRAPPLES LOCKED", "#ffd36b");
          }
        },
      });

      const eDmg = (pShot && pShot.data.damage ? pShot.data.damage : 0) + (scrams.some((sc) => sc.data.side === "enemy") ? (beforeBattle.scram_hull || 0) : 0);
      const finalEHull = endHow === "win" ? 0 : Math.max(0, beforeBattle.enemy.hull - eDmg);
      const ms = reducedMotion() ? 1 : (roundEv ? 1350 : 450);
      const nextBattle = out.view.battle || {
        ...beforeBattle,
        range: range1,
        hull: out.view.ship.hull,
        enemy: { ...beforeBattle.enemy, hull: finalEHull },
        _ended: true,
      };
      if (reducedMotion()) {
        for (const c of cues) c.run();
        state = nextBattle;
        drawFrame(performance.now());
        onComplete();
        return;
      }

      const finishActiveAnim = (runCues) => {
        if (!anim) return false;
        if (anim.timer) clearTimeout(anim.timer);
        if (runCues) {
          for (const c of anim.cues) {
            if (!c.done) { c.done = true; c.run(); }
          }
        }
        const done = anim.done;
        anim = null;
        dirty = true;
        drawFrame(performance.now());
        done();
        return true;
      };

      if (anim && anim.timer) clearTimeout(anim.timer);
      state = nextBattle;
      const curAnim = {
        start: performance.now(),
        ms,
        range0,
        range1,
        pMan, eMan, pOrd, eOrd, pTgt, eTgt,
        pShot, eShot,
        pHull0: beforeBattle.hull,
        eHull0: beforeBattle.enemy.hull,
        pHeat0: beforeBattle.heat,
        eHeat0: beforeBattle.enemy.heat,
        endHow,
        cues,
        timer: 0,
        done: onComplete,
      };
      curAnim.timer = window.setTimeout(() => {
        if (anim === curAnim) finishActiveAnim(true);
      }, ms + 250);
      anim = curAnim;
      wake();
    },
    skip() {
      if (!anim) return false;
      if (anim.timer) clearTimeout(anim.timer);
      for (const c of anim.cues) {
        if (!c.done) { c.done = true; c.run(); }
      }
      const done = anim.done;
      anim = null;
      dirty = true;
      drawFrame(performance.now());
      done();
      return true;
    },
    stop() {
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
      if (anim && anim.timer) clearTimeout(anim.timer);
      anim = null;
      particles = [];
      floats = [];
      trauma.reset();
    },
  };
}

// ---- battle dialog controller ---------------------------------------------------------
export function initBattleUi({ dialogEl, sfx, onCommit, onYield, getContext }) {
  let built = false;
  let theatre = null;
  let pick = { round: -1, m: "hold", o: "fire", t: "hull" };
  let mode = "idle"; // idle | plan | anim | summary
  let pendingSummary = null; // { out, finish }
  let lastRoundCue = -1;

  function onKey(ev) {
    if (mode === "idle" || !dialogEl.open) return;
    if ([...document.querySelectorAll("dialog[open]")].some((d) => d !== dialogEl)) return;
    if (ev.target && (ev.target.tagName === "INPUT" || ev.target.tagName === "TEXTAREA")) return;
    const k = ev.key.toLowerCase();
    if (mode === "anim") {
      if (k === " " || k === "enter") { ev.preventDefault(); ev.stopPropagation(); theatre && theatre.skip(); }
      return;
    }
    if (mode === "summary") {
      if (k === "enter" || k === " ") {
        ev.preventDefault();
        ev.stopPropagation();
        continueAfterSummary();
      }
      return;
    }
    const b = getContext().view && getContext().view.battle;
    if (!b) return;
    const c = b.heat_costs;
    const noFuel = b.fuel < c.burn_fuel;
    const canBurn = !b.scram && !noFuel && pick.o !== "vent";
    if ((k === "1" || k === "arrowleft") && canBurn) { ev.preventDefault(); ev.stopPropagation(); pick.m = "close"; renderPlan(); }
    else if (k === "2" || k === "arrowdown") { ev.preventDefault(); ev.stopPropagation(); pick.m = "hold"; renderPlan(); }
    else if ((k === "3" || k === "arrowright") && canBurn) { ev.preventDefault(); ev.stopPropagation(); pick.m = "break"; renderPlan(); }
    else if (k === "f" && !b.scram) { ev.preventDefault(); ev.stopPropagation(); pick.o = "fire"; renderPlan(); }
    else if (k === "l" && !b.scram) { ev.preventDefault(); ev.stopPropagation(); pick.o = "lock"; renderPlan(); }
    else if (k === "j" && !b.scram) { ev.preventDefault(); ev.stopPropagation(); pick.o = "jam"; renderPlan(); }
    else if (k === "b" && !b.scram) { ev.preventDefault(); ev.stopPropagation(); pick.o = "brace"; renderPlan(); }
    else if (k === "v") { ev.preventDefault(); ev.stopPropagation(); pick.o = "vent"; pick.m = "hold"; renderPlan(); }
    else if (pick.o === "fire" && !b.scram) {
      if (k === "h") { ev.preventDefault(); ev.stopPropagation(); pick.t = "hull"; renderPlan(); }
      else if (k === "d") { ev.preventDefault(); ev.stopPropagation(); pick.t = "drives"; renderPlan(); }
      else if (k === "w") { ev.preventDefault(); ev.stopPropagation(); pick.t = "weapons"; renderPlan(); }
      else if (k === "r") { ev.preventDefault(); ev.stopPropagation(); pick.t = "radiators"; renderPlan(); }
    }
    if (k === "enter") {
      ev.preventDefault();
      ev.stopPropagation();
      commit();
    }
  }

  function ensureShell() {
    if (built) return;
    built = true;
    dialogEl.classList.add("battle-mode");
    dialogEl.innerHTML = `
      <div class="bt-head">
        <div><div class="k" data-bt-k></div><h2 data-bt-title></h2></div>
        <div class="bt-head-r"><span class="chip" data-bt-fuel></span>${guideBtn("guide-battle", "ship engagements")}</div>
      </div>
      <div class="bt-stage-wrap"><canvas class="bt-stage" width="${CANVAS_W}" height="${CANVAS_H}" aria-label="Ship engagement tactical view"></canvas><div class="bt-skip" data-bt-skip hidden>Click or Space to skip</div></div>
      <p class="small bt-intro" data-bt-intro></p>
      <div class="bt-sides" data-bt-sides></div>
      <div class="bt-scout small" data-bt-scout></div>
      <div class="bt-deck" data-bt-deck></div>
      <div class="bt-forecast small" data-bt-forecast></div>
      <div class="bt-log small" data-bt-log></div>
      <div class="bt-outcome" data-bt-outcome hidden></div>
      <div class="bt-actions" data-bt-actions></div>
    `;
    const canvas = dialogEl.querySelector(".bt-stage");
    theatre = createTheatre(canvas);
    canvas.addEventListener("click", () => { if (mode === "anim") theatre.skip(); });
    window.addEventListener("keydown", onKey, true);
  }

  function commit() {
    if (mode !== "plan") return;
    mode = "anim";
    updateDeckDisabled(true);
    onCommit({ type: "BattleOrder", manoeuvre: pick.m, order: pick.o, target: pick.t });
  }

  function yieldBattle() {
    if (mode !== "plan") return;
    mode = "anim";
    updateDeckDisabled(true);
    onYield({ type: "Yield" });
  }

  function continueAfterSummary() {
    if (mode !== "summary" || !pendingSummary) return;
    const { finish } = pendingSummary;
    pendingSummary = null;
    close();
    finish();
  }

  function updateDeckDisabled(disabled) {
    dialogEl.querySelectorAll("[data-bt-deck] button, [data-bt-actions] button").forEach((b) => {
      if (disabled) b.disabled = true;
    });
  }

  function battleCue(out) {
    const evs = (out && out.events) || [];
    if (evs.some((e) => e.kind === "battle_started")) sfx.campaign("sting", "raiders");
  }

  function forecastHit(b, band, ord, tgt) {
    const n = b.bands.length;
    if (band <= 0 || band >= n) return { p: 0, d: 0 };
    let p = b.your_hit[band] + (b.locked ? b.lock_hit : 0) - (tgt !== "hull" ? b.subsystem_hit_penalty : 0);
    p = clamp(p, 0, 1);
    let d = b.damage[band] + (b.locked ? b.lock_damage : 0);
    if (tgt !== "hull") d = Math.ceil(d * b.subsystem_damage_mult);
    return { p, d };
  }

  function renderPlan() {
    const ctx = getContext();
    const v = ctx.view;
    const b = v && v.battle;
    if (!b) return;
    const e = b.enemy;
    const c = b.heat_costs;
    const n = b.bands.length;
    const noFuel = b.fuel < c.burn_fuel;
    if (b.scram) { pick.m = "hold"; pick.o = "vent"; pick.t = "hull"; }
    if (pick.o === "vent" || noFuel) pick.m = "hold";

    const bar = (val, max, cls, mark, ghost) => {
      const w = Math.min(100, (100 * val) / max);
      const gw = ghost != null ? Math.min(100, (100 * ghost) / max) : 0;
      const gEl = ghost != null && gw !== w ? `<span class="ghost ${gw > w ? "up" : "dn"}" style="left:${Math.min(w, gw)}%;width:${Math.abs(gw - w)}%"></span>` : "";
      return `<div class="bt-bar ${cls}"><i style="width:${w}%"></i>${gEl}${mark ? `<s style="left:${Math.min(100, (100 * mark) / max)}%"></s>` : ""}</div>`;
    };
    const bandName = (i) => (i >= n ? "Clear" : b.bands[i]);
    const shift = { close: -1, hold: 0, break: 1 }[pick.m];
    const next = Math.max(0, b.range + shift);

    // Projected heat (B7)
    const orderHeat = pick.o === "vent" ? -c.vent : pick.o === "fire" ? c.fire : pick.o === "lock" ? c.lock : pick.o === "jam" ? c.jam : 0;
    const addH = (pick.m !== "hold" ? c.burn : 0) + orderHeat;
    const heatAfter = Math.max(0, b.heat + addH - c.passive);
    const willScram = heatAfter > b.heat_max;

    dialogEl.querySelector("[data-bt-k]").textContent = `Engagement · round ${b.round + 1} of ${b.max_rounds} · day ${v.day}`;
    dialogEl.querySelector("[data-bt-title]").textContent = b.name;
    dialogEl.querySelector("[data-bt-fuel]").innerHTML = `Fuel <b>${b.fuel}</b>`;
    const introEl = dialogEl.querySelector("[data-bt-intro]");
    introEl.textContent = b.round === 0 ? b.text : "";
    introEl.hidden = b.round !== 0;

    // Status pills
    const pPills = [
      b.locked ? `<span class="bt-pill lock">LOCK ON ENEMY (+${pct(b.lock_hit)} / +${b.lock_damage})</span>` : "",
      e.locked ? `<span class="bt-pill warn">ENEMY LOCKED</span>` : "",
      b.scram ? `<span class="bt-pill bad">SCRAMMED</span>` : "",
      b.disrupt.drives ? `<span class="bt-pill warn">DRIVES −${b.disrupt_penalty} (${b.disrupt.drives}r)</span>` : "",
      b.disrupt.weapons ? `<span class="bt-pill warn">WEAPONS −${b.disrupt_penalty} (${b.disrupt.weapons}r)</span>` : "",
    ].filter(Boolean).join("");
    const ePills = [
      e.scram ? `<span class="bt-pill bad">SCRAMMED</span>` : "",
      e.disrupt && e.disrupt.drives ? `<span class="bt-pill good">DRIVES −${b.disrupt_penalty} (${e.disrupt.drives}r)</span>` : "",
      e.disrupt && e.disrupt.weapons ? `<span class="bt-pill good">WEAPONS −${b.disrupt_penalty} (${e.disrupt.weapons}r)</span>` : "",
    ].filter(Boolean).join("");

    const vetBonus = ctx.info.veteran ? ctx.info.veteran.station_bonus : 1;
    const stations = Object.entries(b.stations).map(([st, x]) => {
      const tip = `${x.name || (ROLE_NAME[x.role] || x.role)} (${ROLE_NAME[x.role] || x.role})${x.veteran ? ` · veteran +${vetBonus}` : ""}${x.disrupted ? ` · disrupted ${x.disrupted}r` : ""}`;
      const cls = !x.rating ? "off" : x.disrupted ? "warn" : x.veteran ? "good" : "";
      return `<span class="chip ${cls}" title="${esc(tip)}">${STATION[st]} ${x.rating}${x.disrupted ? " ⚠" : ""}${x.veteran ? " ★" : ""}</span>`;
    }).join("");
    const eStations = Object.entries(e.stations || {}).map(([st, val]) => {
      const base = (e.base_stations && e.base_stations[st]) ?? val;
      const hurt = val < base;
      return `<span class="chip ${hurt ? "good" : ""}">${STATION[st]} ${val}</span>`;
    }).join("");

    const theirHeat = e.heat !== null ? `${e.heat}/${e.heat_max || b.heat_max}` : e.heat_band;
    const lastSeen = e.last_order ? `Last: ${MANOEUVRE[e.last_manoeuvre]} · ${ORDER[e.last_order]}` : e.last_manoeuvre ? `Last move: ${MANOEUVRE[e.last_manoeuvre]}` : "";

    dialogEl.querySelector("[data-bt-sides]").innerHTML = `
      <div class="bt-card">
        <div class="bt-card-top"><b>${esc(v.ship.name)}</b><span class="small muted">Helm ${b.helm}</span></div>
        <div class="small">Hull ${b.hull}/${b.hull_max}</div>${bar(b.hull, b.hull_max, "hull")}
        <div class="small">Heat ${b.heat}/${b.heat_max} → <b class="${willScram ? "bad" : ""}">${heatAfter}</b></div>${bar(b.heat, b.heat_max + 2, "heat", b.heat_max, heatAfter)}
        <div class="bt-pills">${pPills}</div>
        <div class="bt-stations">${stations}</div>
      </div>
      <div class="bt-card">
        <div class="bt-card-top"><b>${esc(b.name)}</b><span class="small muted">Helm ${b.their_helm}</span></div>
        <div class="small">Hull ${e.hull}/${e.hull_max}</div>${bar(e.hull, e.hull_max, "hull them")}
        <div class="small">Heat ${theirHeat}${b.sensed ? "" : " <span class='muted'>(no fit scout)</span>"}</div>${e.heat !== null ? bar(e.heat, (e.heat_max || b.heat_max) + 2, "heat", e.heat_max || b.heat_max) : ""}
        <div class="bt-pills">${ePills}</div>
        <div class="bt-stations">${eStations}</div>
        ${lastSeen ? `<div class="small muted" style="margin-top:4px">${esc(lastSeen)}</div>` : ""}
      </div>
    `;

    // Scout tactical read (strictly derived from visible telemetry)
    let scoutHint = "";
    const prefText = e.preferred[0] === e.preferred[1] ? bandName(e.preferred[0]) : `${bandName(e.preferred[0])}–${bandName(e.preferred[1])}`;
    if (b.sensed) {
      const notes = [];
      if (e.scram) notes.push("Reactor scrammed: they must Hold and Vent.");
      else if (e.heat !== null && e.heat >= (e.heat_max || b.heat_max) - 2) notes.push("Their heat is critical — expect a Vent soon (or strike Radiators).");
      if (e.locked) notes.push("They hold a target lock — Jam breaks it before they fire.");
      if (b.range > e.preferred[1]) notes.push(`They prefer ${prefText} and will likely Close.`);
      else if (b.range < e.preferred[0]) notes.push(`They prefer ${prefText} and will likely Break away.`);
      else notes.push(`In their preferred band (${prefText}).`);
      scoutHint = `<b>Scout read:</b> ${esc(notes.join(" "))}`;
    } else {
      scoutHint = `<span class="muted">Sensors blind (no fit scout): exact enemy heat and last order hidden. Preferred band: ${esc(prefText)}.</span>`;
    }
    dialogEl.querySelector("[data-bt-scout]").innerHTML = scoutHint;

    // Command Deck
    const mKey = { close: "1", hold: "2", break: "3" };
    const mBtn = (k) => {
      const off = b.scram || noFuel || pick.o === "vent" ? k !== "hold" : false;
      const sub = k === "hold" ? "0 fuel · 0 heat" : `${c.burn_fuel} fuel · +${c.burn} heat`;
      return `<button type="button" data-man="${k}" class="${pick.m === k ? "on" : ""}" ${off ? "disabled" : ""}>${MANOEUVRE[k]} <kbd>${mKey[k]}</kbd><span class="pct">${sub}</span></button>`;
    };
    const fBase = forecastHit(b, next, "fire", pick.t);
    const oKey = { fire: "F", lock: "L", jam: "J", brace: "B", vent: "V" };
    const oNote = {
      fire: next > 0 && next < n ? `${pct(fBase.p)} · ${fBase.d} dmg (+${c.fire} heat)` : `no shot (+${c.fire} heat)`,
      lock: `next shot +${pct(b.lock_hit)} / +${b.lock_damage} (+${c.lock} heat)`,
      jam: `breaks lock · −${pct(b.your_jam)} (+${c.jam} heat)`,
      brace: `half dmg · blocks sys (+0 heat)`,
      vent: `−${c.vent} heat · holds`,
    };
    const oBtn = (k) => `<button type="button" data-ord="${k}" class="${pick.o === k ? "on" : ""}" ${b.scram && k !== "vent" ? "disabled" : ""}>${ORDER[k]} <kbd>${oKey[k]}</kbd><span class="pct">${oNote[k]}</span></button>`;

    const tKey = { hull: "H", drives: "D", weapons: "W", radiators: "R" };
    const tNote = {
      hull: (x) => `${pct(x.p)} · ${x.d} dmg`,
      drives: (x) => `${pct(x.p)} · ${x.d} dmg · −${b.disrupt_penalty} helm`,
      weapons: (x) => `${pct(x.p)} · ${x.d} dmg · −${b.disrupt_penalty} guns`,
      radiators: (x) => `${pct(x.p)} · ${x.d} dmg · +${b.radiator_heat} heat`,
    };
    const tBtn = (k) => {
      const x = forecastHit(b, next, "fire", k);
      return `<button type="button" data-tgt="${k}" class="${pick.t === k ? "on" : ""}">${TARGET[k]} <kbd>${tKey[k]}</kbd><span class="pct">${tNote[k](x)}</span></button>`;
    };

    const deckEl = dialogEl.querySelector("[data-bt-deck]");
    deckEl.innerHTML = `
      <div class="k">Manoeuvre</div><div class="bt-row">${["close", "hold", "break"].map(mBtn).join("")}</div>
      <div class="k">Order</div><div class="bt-row bt-orders">${["fire", "lock", "jam", "brace", "vent"].map(oBtn).join("")}</div>
      ${pick.o === "fire" && !b.scram ? `<div class="k">Target</div><div class="bt-row bt-targets">${["hull", "drives", "weapons", "radiators"].map(tBtn).join("")}</div>` : ""}
    `;
    deckEl.querySelectorAll("[data-man]").forEach((el) => (el.onclick = () => { pick.m = el.dataset.man; renderPlan(); }));
    deckEl.querySelectorAll("[data-ord]").forEach((el) => (el.onclick = () => { pick.o = el.dataset.ord; renderPlan(); }));
    deckEl.querySelectorAll("[data-tgt]").forEach((el) => (el.onclick = () => { pick.t = el.dataset.tgt; renderPlan(); }));

    // 3-case Range & Incoming Fire Forecast
    const resolveR = (em) => {
      if ((pick.m === "close" && em === "break") || (pick.m === "break" && em === "close")) {
        const d = b.helm > b.their_helm ? (pick.m === "close" ? -1 : 1) : b.their_helm > b.helm ? (em === "close" ? -1 : 1) : 0;
        return Math.max(0, b.range + d);
      }
      const sMap = { close: -1, hold: 0, break: 1 };
      return Math.max(0, b.range + sMap[pick.m] + sMap[em]);
    };
    const rClose = resolveR("close"), rHold = resolveR("hold"), rBreak = resolveR("break");
    const eLockEff = e.locked && pick.o !== "jam";
    let theirs = next > 0 && next < n ? b.their_hit[next] + (eLockEff ? b.lock_hit : 0) : 0;
    if (pick.o === "jam") theirs -= b.your_jam;
    if (pick.o === "vent") theirs += b.vent_exposure;
    theirs = clamp(theirs, 0, 1);
    const dmgIn = next > 0 && next < n
      ? Math.ceil((b.damage[next] + (eLockEff ? b.lock_damage : 0)) * (pick.o === "brace" ? b.brace : 1))
      : 0;

    dialogEl.querySelector("[data-bt-forecast]").innerHTML = `
      <div><b>If they Close:</b> ${esc(bandName(rClose))} · <b>Hold:</b> ${esc(bandName(rHold))} · <b>Break:</b> ${esc(bandName(rBreak))}</div>
      <div>Incoming at ${esc(bandName(next))}: ${next === 0 ? "<b>Grapple → boarding</b>" : next >= n ? "<b>Out of range</b>" : `${pct(theirs)} for ${dmgIn} dmg`}${willScram ? ` · <b class="bad">SCRAM (−${b.scram_hull} hull, forced Vent)</b>` : ""}</div>
    `;

    // Combat log
    const logEl = dialogEl.querySelector("[data-bt-log]");
    if (b.log.length) {
      logEl.hidden = false;
      logEl.innerHTML = b.log.slice(-6).map((l) => {
        const cls = /hit you|scrams|breaks your/i.test(l) ? "bad" : /hit them|breaks their|lock onto/i.test(l) ? "good" : "";
        return `<div class="${cls}">${esc(l)}</div>`;
      }).join("");
    } else {
      logEl.hidden = true;
    }

    dialogEl.querySelector("[data-bt-outcome]").hidden = true;
    const actEl = dialogEl.querySelector("[data-bt-actions]");
    actEl.innerHTML = `
      <button type="button" class="primary" data-bt-commit>Commit orders <kbd>Enter</kbd></button>
      <button type="button" data-bt-yield>Yield <span class="pct">${esc(b.outcomes.surrender)}</span></button>
    `;
    actEl.querySelector("[data-bt-commit]").onclick = commit;
    actEl.querySelector("[data-bt-yield]").onclick = yieldBattle;

    if (theatre) theatre.setState({ ...b, _shipName: v.ship.name }, pick);
  }

  function showSummary(beforeBattle, out) {
    mode = "summary";
    const skipEl = dialogEl.querySelector("[data-bt-skip]");
    if (skipEl) skipEl.hidden = true;
    const evs = out.events || [];
    const endEv = evs.find((e) => e.kind === "battle_ended");
    const how = endEv ? endEv.data.how : (out.view.outcome ? "lost" : "win");
    const title = out.view.outcome ? "Ship lost" : (OUTCOME_LABEL[how] || "Engagement ended");
    const texts = evs.filter((e) => e.kind === "choice_made" && e.data.outcome && e.text).map((e) => esc(e.text));
    if (!texts.length && out.view.outcome_reason) texts.push(esc(out.view.outcome_reason));
    const chips = [];
    if (endEv) {
      chips.push(`<span class="chip">Rounds <b>${endEv.data.rounds}</b></span>`);
      chips.push(`<span class="chip ${endEv.data.hull_lost ? "warn" : ""}">Hull lost <b>${endEv.data.hull_lost}</b></span>`);
    } else if (out.view.outcome) {
      chips.push(`<span class="chip warn">Hull <b>0/${out.view.ship.hull_max}</b></span>`);
    }
    for (const ev of evs) {
      if (ev.kind === "credits_changed") chips.push(`<span class="chip ${ev.data.delta >= 0 ? "good" : "bad"}">${ev.data.delta >= 0 ? "+" : ""}${ev.data.delta} cr</span>`);
      else if (ev.kind === "cargo_changed") chips.push(`<span class="chip">${esc(ev.text)}</span>`);
      else if (ev.kind === "rep_changed") chips.push(`<span class="chip">${esc(ev.text)}</span>`);
    }

    // Refresh hull bars and final round log lines so the outcome state reads cleanly.
    const pHull = out.view.ship.hull;
    const pHullMax = out.view.ship.hull_max;
    const pShot = evs.find((e) => e.kind === "battle_shot" && e.data.side === "player");
    const eScram = evs.some((e) => e.kind === "battle_scram" && e.data.side === "enemy");
    const eDmg = (pShot && pShot.data.damage ? pShot.data.damage : 0) + (eScram ? (beforeBattle.scram_hull || 0) : 0);
    const eHull = how === "win" ? 0 : Math.max(0, beforeBattle.enemy.hull - eDmg);
    const eHullMax = beforeBattle.enemy.hull_max;
    const cards = dialogEl.querySelectorAll("[data-bt-sides] .bt-card");
    if (cards.length >= 2) {
      const pBar = cards[0].querySelector(".bt-bar.hull i");
      const pLbl = cards[0].querySelectorAll(".small");
      if (pBar) pBar.style.width = `${Math.min(100, (100 * pHull) / Math.max(1, pHullMax))}%`;
      if (pLbl[1]) pLbl[1].textContent = `Hull ${pHull}/${pHullMax}`;
      const eBar = cards[1].querySelector(".bt-bar.hull i");
      const eLbl = cards[1].querySelectorAll(".small");
      if (eBar) eBar.style.width = `${Math.min(100, (100 * eHull) / Math.max(1, eHullMax))}%`;
      if (eLbl[1]) eLbl[1].textContent = `Hull ${eHull}/${eHullMax}`;
    }
    const roundLines = evs
      .filter((e) => ["battle_round", "battle_lock", "battle_shot", "battle_system_hit", "battle_scram"].includes(e.kind) && e.text)
      .map((e) => e.text);
    const logEl = dialogEl.querySelector("[data-bt-log]");
    if (logEl && roundLines.length) {
      logEl.hidden = false;
      logEl.innerHTML = roundLines.slice(-6).map((l) => {
        const cls = /hit you|scrams|breaks your/i.test(l) ? "bad" : /hit them|breaks their|lock onto/i.test(l) ? "good" : "";
        return `<div class="${cls}">${esc(l)}</div>`;
      }).join("");
    }

    dialogEl.querySelector("[data-bt-deck]").innerHTML = "";
    dialogEl.querySelector("[data-bt-forecast]").innerHTML = "";
    dialogEl.querySelector("[data-bt-scout]").innerHTML = "";
    const outEl = dialogEl.querySelector("[data-bt-outcome]");
    outEl.hidden = false;
    outEl.innerHTML = `<div class="k">Outcome</div><h3>${esc(title)}</h3>${texts.map((t) => `<p class="outcome">${t}</p>`).join("")}<div class="bt-pills">${chips.join("")}</div>`;

    const actEl = dialogEl.querySelector("[data-bt-actions]");
    actEl.innerHTML = `<button type="button" class="primary" data-bt-continue>Continue ▶ <kbd>Enter</kbd></button>`;
    const contBtn = actEl.querySelector("[data-bt-continue]");
    contBtn.onclick = continueAfterSummary;
    contBtn.focus({ preventScroll: true });
  }

  function show(out) {
    ensureShell();
    const skipEl = dialogEl.querySelector("[data-bt-skip]");
    if (skipEl) skipEl.hidden = true;
    const b = getContext().view && getContext().view.battle;
    if (!b) return;
    if (b.round !== lastRoundCue || (out && out.events && out.events.some((e) => e.kind === "battle_started"))) {
      battleCue(out);
      lastRoundCue = b.round;
    }
    if (pick.round !== b.round) {
      pick = { round: b.round, m: "hold", o: "fire", t: "hull" };
    }
    mode = "plan";
    if (!dialogEl.open) dialogEl.showModal();
    dialogEl.oncancel = (ev) => ev.preventDefault();
    renderPlan();
    const commitBtn = dialogEl.querySelector("[data-bt-commit]");
    if (commitBtn) commitBtn.focus({ preventScroll: true });
  }

  function resolve(before, out, action, finish) {
    ensureShell();
    mode = "anim";
    const skipEl = dialogEl.querySelector("[data-bt-skip]");
    if (skipEl) skipEl.hidden = reducedMotion();
    const beforeBattle = { ...before.battle, _shipName: before.ship.name };
    theatre.playRound(beforeBattle, out, action, sfx, () => {
      if (skipEl) skipEl.hidden = true;
      if (out.view.battle) {
        finish();
      } else {
        pendingSummary = { out, finish };
        showSummary(beforeBattle, out);
      }
    });
  }

  function close() {
    mode = "idle";
    built = false;
    lastRoundCue = -1;
    pendingSummary = null;
    pick = { round: -1, m: "hold", o: "fire", t: "hull" };
    if (theatre) { theatre.stop(); theatre = null; }
    window.removeEventListener("keydown", onKey, true);
    dialogEl.classList.remove("battle-mode");
    if (dialogEl.open) dialogEl.close();
  }

  return {
    show,
    resolve,
    close,
    isBusy: () => mode === "anim" || mode === "summary",
  };
}
