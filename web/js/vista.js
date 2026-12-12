// The title screen's backdrop: a painted technical concept sheet for the Kittiwake, the
// player's freighter. Presentation only; nothing here touches the engine.
//
// The main view is the ship in three-quarter view, painted with hard sunlight and loose
// brushwork, with its reactor, drive, fuel tanks, radiators, crew module and cargo pulled
// apart along their assembly axes and dashed guide lines back to where each fits. Round it
// sit orthographic side and top views, circular close-ups of mechanical details, callouts
// ending in blank label boxes, measurement marks and a title block, on warm paper over a
// blueprint grid.
//
// The ship is a handful of boxes, cylinders and spheres in ship space (x forward, y to port,
// z up), projected orthographically. Each part is painted once per size into its own
// offscreen canvas; a frame only moves those canvases, so the parts can drift slowly in and
// out along their axes. Under reduced motion the sheet is still.
//
// web/art/title-sheet.jpg, a painted sheet made outside the game, is shown in place of the
// procedural painting when it loads; the procedural sheet is the fallback.

import { reducedMotion } from "./feel.js";
import {
  INK, GUN, GUN_DK, CYAN, FONT_LABEL, FONT_MONO,
  rng, drawPaper, sheetFrame, regMark, guide, leader, dimension, ruler, inset, strokes, dryBrush, paintPatch, mixHex,
} from "./sheet.js";

const MAX_PIXELS = 4.2e6;
const ART_URL = "art/title-sheet.jpg";
const clamp = (x, a = 0, b = 1) => (x < a ? a : x > b ? b : x);
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };

// ---- materials ---------------------------------------------------------------------------------
// Hard sunlight: each material has a lit, a turning and a shadow tone, and little in between.
const MAT = {
  hull: { lit: "#e4ddcd", mid: "#8d9296", dark: "#2a2d31" },
  plate: { lit: "#c9c6bd", mid: "#6d7278", dark: "#24272b" },
  dark: { lit: "#9ca1a6", mid: "#4f545a", dark: "#1a1c1f" },
  cyan: { lit: "#cdebf0", mid: "#79aeb9", dark: "#2b4a53" },
  cargo: { lit: "#d7d0bd", mid: "#7f8387", dark: "#272a2e" },
};

// ---- the Kittiwake ------------------------------------------------------------------------------
// Ship units: about 115 long. explode is the direction and distance each part is pulled out.
const box = (c, s, mat = "hull", extra = {}) => ({ t: "box", c, s, mat, ...extra });
const cyl = (x0, x1, r0, r1, y = 0, z = 0, mat = "hull", n = 22, extra = {}) => ({ t: "cyl", x0, x1, r0, r1, y, z, mat, n, ...extra });
const sph = (c, r, mat = "hull") => ({ t: "sph", c, r, mat });

const PARTS = [
  {
    id: "spine", explode: [0, 0, 0],
    prims: [
      box([-6, 0, 0], [76, 4.4, 4.4], "plate", { truss: true }),
      cyl(-4.5, -3.5, 9.5, 9.5, 0, 0, "dark", 26),   // cargo clamp rings
      cyl(20.5, 21.5, 9.5, 9.5, 0, 0, "dark", 26),
      cyl(-27, -25, 5, 5, 0, 0, "plate", 16),         // radiator mount collar
    ],
  },
  {
    id: "crew", explode: [16, 0, 0], anchors: [[31, 0, 0], [31, 0, 6.5]],
    prims: [
      cyl(30, 47, 7.2, 7.2, 0, 0, "hull", 26, { windows: true }),
      cyl(47, 55, 7.2, 3.6, 0, 0, "hull", 26),
      cyl(55, 57, 3.6, 2.2, 0, 0, "dark", 18),
      box([38, 0, 8.2], [6, 3, 2.2], "plate"),
    ],
  },
  {
    id: "cargo_top", explode: [0, 0, 15], anchors: [[-2, 0, 4], [18, 0, 4]],
    prims: [box([8, 0, 7.4], [28, 8.6, 6.4], "cargo", { ribs: true })],
  },
  {
    id: "cargo_low", explode: [0, 0, -15], anchors: [[-2, 0, -4], [18, 0, -4]],
    prims: [box([8, 0, -7.4], [28, 8.6, 6.4], "cargo", { ribs: true })],
  },
  {
    id: "tank_port", explode: [0, 14, 0], anchors: [[-15, 2.2, 0]],
    prims: [sph([-15, 9, 0], 6.2, "hull"), cyl(-15.6, -14.4, 1, 1, 3.2, 0, "dark", 10)],
  },
  {
    id: "tank_star", explode: [0, -14, 0], anchors: [[-15, -2.2, 0]],
    prims: [sph([-15, -9, 0], 6.2, "hull")],
  },
  {
    id: "rad_top", explode: [0, 0, 13], anchors: [[-26, 0, 5]],
    prims: [box([-26, 0, 6.5], [3, 2, 3], "dark"), box([-26, 0, 19], [16, 0.8, 22], "cyan", { fins: true })],
  },
  {
    id: "rad_low", explode: [0, 0, -13], anchors: [[-26, 0, -5]],
    prims: [box([-26, 0, -6.5], [3, 2, 3], "dark"), box([-26, 0, -19], [16, 0.8, 22], "cyan", { fins: true })],
  },
  {
    id: "reactor", explode: [-13, 0, 0], anchors: [[-44, 0, 0], [-44, 0, 4]],
    prims: [cyl(-53, -45, 6, 6, 0, 0, "plate", 22, { bands: true }), cyl(-45, -43.5, 8.2, 8.2, 0, 0, "dark", 24)],
  },
  {
    id: "drive", explode: [-26, 0, 0], anchors: [[-53, 0, 0]],
    prims: [cyl(-56, -53, 2.6, 3.2, 0, 0, "dark", 18), cyl(-64, -56, 6.8, 3, 0, 0, "dark", 24, { bell: true })],
  },
];

// ---- projection ---------------------------------------------------------------------------------
const YAW = -0.5, PITCH = 0.36;
const CY_ = Math.cos(YAW), SY_ = Math.sin(YAW), CP = Math.cos(PITCH), SP = Math.sin(PITCH);
// camera space: [right, up, towards the viewer]
function cam([x, y, z]) {
  const x1 = x * CY_ - y * SY_, y1 = x * SY_ + y * CY_;
  return [x1, z * CP + y1 * SP, -y1 * CP + z * SP];
}
const LIGHT = (() => { const v = [-0.52, 0.68, 0.52]; const l = Math.hypot(...v); return v.map((a) => a / l); })();
const dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

function toneFor(mat, nl) {
  const m = MAT[mat];
  if (nl > 0.42) return mixHex(m.lit, "#fbf7ee", clamp((nl - 0.75) * 1.2));
  if (nl > 0.12) return mixHex(m.mid, m.lit, smooth(0.12, 0.42, nl));
  if (nl > -0.15) return mixHex(m.dark, m.mid, smooth(-0.15, 0.12, nl));
  return m.dark;
}

// Paints one face: flat tone, brush strokes along its long edge, a soot edge.
function paintFace(g, pts, n, mat, r, s) {
  const nc = cam(n);
  if (nc[2] <= 0.01) return;
  const nl = dot3(nc, LIGHT);
  const tone = toneFor(mat, nl);
  g.save();
  g.beginPath();
  g.moveTo(pts[0][0], pts[0][1]);
  for (const p of pts.slice(1)) g.lineTo(p[0], p[1]);
  g.closePath();
  g.fillStyle = tone;
  g.fill();
  g.clip();
  let xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const x0 = Math.min(...xs), y0 = Math.min(...ys), bw = Math.max(...xs) - x0, bh = Math.max(...ys) - y0;
  let best = 0, ang = 0;
  for (let i = 0; i < pts.length; i++) {
    const a = pts[i], b = pts[(i + 1) % pts.length];
    const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (L > best) { best = L; ang = Math.atan2(b[1] - a[1], b[0] - a[0]); }
  }
  const m = MAT[mat];
  const lit = nl > 0.3;
  strokes(g, r, x0, y0, bw, bh, {
    n: 3 + Math.min(14, (bw * bh) / (220 * s * s)), angle: ang, spread: 0.18, w: 3.2 * s, len: 0.7,
    colours: lit ? ["#fbf7ee", m.lit, m.mid] : [m.dark, m.mid, "#101113"], alpha: lit ? [0.12, 0.42] : [0.12, 0.38],
  });
  g.restore();
  g.strokeStyle = "rgba(20,21,23,.55)";
  g.lineWidth = 0.7 * s;
  g.stroke();
}

function boxFaces(p) {
  const [cx, cy, cz] = p.c, [sx, sy, sz] = p.s.map((v) => v / 2);
  const v = (a, b, c) => [cx + a * sx, cy + b * sy, cz + c * sz];
  return [
    { n: [1, 0, 0], q: [v(1, -1, -1), v(1, 1, -1), v(1, 1, 1), v(1, -1, 1)] },
    { n: [-1, 0, 0], q: [v(-1, -1, -1), v(-1, -1, 1), v(-1, 1, 1), v(-1, 1, -1)] },
    { n: [0, 1, 0], q: [v(-1, 1, -1), v(-1, 1, 1), v(1, 1, 1), v(1, 1, -1)] },
    { n: [0, -1, 0], q: [v(-1, -1, -1), v(1, -1, -1), v(1, -1, 1), v(-1, -1, 1)] },
    { n: [0, 0, 1], q: [v(-1, -1, 1), v(1, -1, 1), v(1, 1, 1), v(-1, 1, 1)] },
    { n: [0, 0, -1], q: [v(-1, -1, -1), v(-1, 1, -1), v(1, 1, -1), v(1, -1, -1)] },
  ];
}

function primPoints(p) {
  if (p.t === "box") return boxFaces(p).flatMap((f) => f.q);
  if (p.t === "sph") return [-1, 1].flatMap((a) => [[p.c[0] + a * p.r, p.c[1], p.c[2]], [p.c[0], p.c[1] + a * p.r, p.c[2]], [p.c[0], p.c[1], p.c[2] + a * p.r]]);
  const out = [];
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * Math.PI * 2;
    out.push([p.x0, p.y + p.r0 * Math.cos(a), p.z + p.r0 * Math.sin(a)], [p.x1, p.y + p.r1 * Math.cos(a), p.z + p.r1 * Math.sin(a)]);
  }
  return out;
}

function primCentre(p) {
  if (p.t === "box" || p.t === "sph") return p.c;
  return [(p.x0 + p.x1) / 2, p.y, p.z];
}

// Draws one primitive with project(p3) -> [sx, sy] at scale s (pixels per ship unit).
function paintPrim(g, p, project, s, r) {
  if (p.t === "box") {
    const faces = boxFaces(p).filter((f) => cam(f.n)[2] > 0.01);
    for (const f of faces) {
      const pts = f.q.map(project);
      paintFace(g, pts, f.n, p.mat, r, s);
      const nl = dot3(cam(f.n), LIGHT);
      if (p.truss && Math.abs(f.n[2]) < 0.5) {
        // diagonal bracing on the spine's sides
        g.save();
        g.strokeStyle = nl > 0.2 ? "rgba(30,32,35,.55)" : "rgba(200,196,186,.28)";
        g.lineWidth = 0.8 * s;
        const [a, b, c, d] = f.q;
        const steps = 14;
        g.beginPath();
        for (let i = 0; i < steps; i++) {
          const k0 = i / steps, k1 = (i + 1) / steps;
          const lerp = (P, Q, k) => [P[0] + (Q[0] - P[0]) * k, P[1] + (Q[1] - P[1]) * k, P[2] + (Q[2] - P[2]) * k];
          const lo0 = project(lerp(a, b, k0)), hi1 = project(lerp(d, c, k1));
          const top = f.n[0] !== 0 ? null : (i % 2 ? [lo0, hi1] : [project(lerp(d, c, k0)), project(lerp(a, b, k1))]);
          if (top) { g.moveTo(top[0][0], top[0][1]); g.lineTo(top[1][0], top[1][1]); }
        }
        g.stroke();
        g.restore();
      }
      if (p.ribs && Math.abs(f.n[0]) < 0.5) {
        g.save();
        g.strokeStyle = nl > 0.2 ? "rgba(30,32,35,.35)" : "rgba(210,205,192,.22)";
        g.lineWidth = 0.7 * s;
        const [a, b, c, d] = f.q;
        const along = f.n[2] !== 0 ? [a, b, d, c] : [a, b, d, c];
        g.beginPath();
        for (let i = 1; i < 7; i++) {
          const k = i / 7;
          const P = project([along[0][0] + (along[1][0] - along[0][0]) * k, along[0][1] + (along[1][1] - along[0][1]) * k, along[0][2] + (along[1][2] - along[0][2]) * k]);
          const Q = project([along[2][0] + (along[3][0] - along[2][0]) * k, along[2][1] + (along[3][1] - along[2][1]) * k, along[2][2] + (along[3][2] - along[2][2]) * k]);
          g.moveTo(P[0], P[1]); g.lineTo(Q[0], Q[1]);
        }
        g.stroke();
        g.restore();
      }
      if (p.fins && Math.abs(f.n[1]) > 0.5) {
        // radiator fins: fine lines across the panel, and a pale cyan gleam where it is lit
        g.save();
        g.strokeStyle = nl > 0.2 ? "rgba(43,74,83,.45)" : "rgba(205,235,240,.22)";
        g.lineWidth = 0.6 * s;
        const [a, b, c, d] = f.q;
        g.beginPath();
        for (let i = 1; i < 16; i++) {
          const k = i / 16;
          const P = project([a[0] + (d[0] - a[0]) * k, a[1] + (d[1] - a[1]) * k, a[2] + (d[2] - a[2]) * k]);
          const Q = project([b[0] + (c[0] - b[0]) * k, b[1] + (c[1] - b[1]) * k, b[2] + (c[2] - b[2]) * k]);
          g.moveTo(P[0], P[1]); g.lineTo(Q[0], Q[1]);
        }
        g.stroke();
        g.restore();
      }
    }
  } else if (p.t === "cyl") {
    const ring = (x, rad, a) => [x, p.y + rad * Math.cos(a), p.z + rad * Math.sin(a)];
    const slope = (p.r0 - p.r1) / Math.max(0.001, p.x1 - p.x0);
    for (let i = 0; i < p.n; i++) {
      const a0 = (i / p.n) * Math.PI * 2, a1 = ((i + 1) / p.n) * Math.PI * 2, am = (a0 + a1) / 2;
      const nrm = [slope, Math.cos(am), Math.sin(am)];
      const l = Math.hypot(...nrm);
      const n = nrm.map((v) => v / l);
      if (cam(n)[2] <= 0) continue;
      const q = [ring(p.x0, p.r0, a0), ring(p.x1, p.r1, a0), ring(p.x1, p.r1, a1), ring(p.x0, p.r0, a1)].map(project);
      paintFace(g, q, n, p.mat, r, s);
    }
    for (const [x, rad, sgn] of [[p.x1, p.r1, 1], [p.x0, p.r0, -1]]) {
      const n = [sgn, 0, 0];
      if (cam(n)[2] <= 0.01) continue;
      const pts = [];
      for (let i = 0; i < p.n; i++) pts.push(project(ring(x, rad, (i / p.n) * Math.PI * 2)));
      paintFace(g, pts, n, p.mat, r, s);
      if (p.bell && sgn < 0) {
        // the drive bell's dark throat with a pale cyan glow at its heart
        const c = project([x, p.y, p.z]);
        const inner = [];
        for (let i = 0; i < p.n; i++) inner.push(project(ring(x, rad * 0.8, (i / p.n) * Math.PI * 2)));
        g.beginPath(); inner.forEach((q, i) => (i ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1]))); g.closePath();
        g.fillStyle = "#121315"; g.fill();
        const glow = g.createRadialGradient(c[0], c[1], 0, c[0], c[1], rad * 0.6 * s);
        glow.addColorStop(0, "rgba(214,244,248,.95)"); glow.addColorStop(0.45, "rgba(166,219,228,.55)"); glow.addColorStop(1, "rgba(166,219,228,0)");
        g.fillStyle = glow; g.fill();
      }
    }
    if (p.windows) {
      // a row of lit ports along the crew drum's sunward side
      g.save();
      for (let i = 0; i < 6; i++) {
        const x = p.x0 + 2.4 + i * 2.6;
        const q = project(ring(x, p.r0 + 0.05, 1.7));
        g.fillStyle = "#17191b";
        g.fillRect(q[0] - 0.9 * s, q[1] - 0.7 * s, 1.8 * s, 1.4 * s);
        g.fillStyle = "rgba(166,219,228,.9)";
        g.fillRect(q[0] - 0.55 * s, q[1] - 0.4 * s, 1.1 * s, 0.8 * s);
      }
      g.restore();
    }
    if (p.bands) {
      g.save();
      g.strokeStyle = "rgba(20,21,23,.6)";
      g.lineWidth = 0.9 * s;
      for (const x of [p.x0 + 2, p.x0 + 4, p.x0 + 6]) {
        g.beginPath();
        let first = true;
        for (let i = 0; i <= 24; i++) {
          const a = (i / 24) * Math.PI * 2;
          if (cam([0, Math.cos(a), Math.sin(a)])[2] < 0) { first = true; continue; }
          const q = project(ring(x, p.r0 + 0.1, a));
          first ? g.moveTo(q[0], q[1]) : g.lineTo(q[0], q[1]);
          first = false;
        }
        g.stroke();
      }
      g.restore();
    }
  } else if (p.t === "sph") {
    const c = project(p.c), R = p.r * s;
    const m = MAT[p.mat];
    g.save();
    g.beginPath(); g.arc(c[0], c[1], R, 0, Math.PI * 2);
    g.fillStyle = m.dark; g.fill();
    g.clip();
    const hx = c[0] + LIGHT[0] * R * 0.55, hy = c[1] - LIGHT[1] * R * 0.55;
    const gr = g.createRadialGradient(hx, hy, 0, hx, hy, R * 1.5);
    gr.addColorStop(0, "#fbf7ee"); gr.addColorStop(0.28, m.lit); gr.addColorStop(0.52, m.lit); gr.addColorStop(0.6, m.mid); gr.addColorStop(0.7, m.dark); gr.addColorStop(1, m.dark);
    g.fillStyle = gr; g.fillRect(c[0] - R, c[1] - R, 2 * R, 2 * R);
    // curved strokes following the form
    g.lineCap = "round";
    for (let i = 0; i < 16; i++) {
      const a0 = r() * Math.PI * 2, span = 0.6 + r() * 1.2, rr = R * (0.3 + r() * 0.65);
      g.strokeStyle = r() < 0.5 ? m.lit : m.dark;
      g.globalAlpha = 0.18 + r() * 0.3;
      g.lineWidth = (2 + r() * 3) * s;
      g.beginPath(); g.arc(c[0], c[1], rr, a0, a0 + span); g.stroke();
    }
    g.globalAlpha = 1;
    // a weld seam round the middle
    g.strokeStyle = "rgba(20,21,23,.45)"; g.lineWidth = 0.7 * s;
    g.beginPath(); g.ellipse(c[0], c[1], R, R * SP, 0, 0, Math.PI); g.stroke();
    g.restore();
    g.strokeStyle = "rgba(20,21,23,.6)"; g.lineWidth = 0.8 * s;
    g.beginPath(); g.arc(c[0], c[1], R, 0, Math.PI * 2); g.stroke();
  }
}

// ---- close-up insets ---------------------------------------------------------------------------

function paintNozzle(g, cx, cy, R, r) {
  paintPatch(g, r, cx - R, cy - R, 2 * R, 2 * R, { colours: ["#3a3e43", "#2a2d31", "#5c6167"], n: 16, w: R * 0.5, alpha: 0.55 });
  const rings = [[0.86, "#9ca1a6"], [0.74, "#5a5f65"], [0.62, "#2a2d31"], [0.5, "#16171a"]];
  for (const [k, c] of rings) { g.fillStyle = c; g.beginPath(); g.arc(cx, cy, R * k, 0, Math.PI * 2); g.fill(); }
  // sunlit rim
  g.strokeStyle = "#e9e3d4"; g.lineWidth = R * 0.07; g.lineCap = "round";
  g.beginPath(); g.arc(cx, cy, R * 0.8, Math.PI * 0.85, Math.PI * 1.55); g.stroke();
  const glow = g.createRadialGradient(cx, cy, 0, cx, cy, R * 0.5);
  glow.addColorStop(0, "rgba(230,250,252,1)"); glow.addColorStop(0.4, "rgba(166,219,228,.75)"); glow.addColorStop(1, "rgba(166,219,228,0)");
  g.fillStyle = glow; g.beginPath(); g.arc(cx, cy, R * 0.5, 0, Math.PI * 2); g.fill();
  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2, x = cx + Math.cos(a) * R * 0.8, y = cy + Math.sin(a) * R * 0.8;
    g.fillStyle = Math.cos(a - 3.8) > 0 ? "#e9e3d4" : "#16171a";
    g.beginPath(); g.arc(x, y, R * 0.035, 0, Math.PI * 2); g.fill();
  }
  strokes(g, r, cx - R, cy - R, 2 * R, 2 * R, { n: 10, angle: -0.6, w: R * 0.05, colours: ["#e9e3d4", "#1a1c1f"], alpha: [0.08, 0.22] });
}

function shadedBlock(g, x, y, w, h, d, r, mat = "plate") {
  const m = MAT[mat];
  g.fillStyle = m.lit;
  g.beginPath(); g.moveTo(x, y); g.lineTo(x + d, y - d * 0.6); g.lineTo(x + w + d, y - d * 0.6); g.lineTo(x + w, y); g.closePath(); g.fill();
  g.fillStyle = m.mid; g.fillRect(x, y, w, h);
  g.fillStyle = m.dark;
  g.beginPath(); g.moveTo(x + w, y); g.lineTo(x + w + d, y - d * 0.6); g.lineTo(x + w + d, y + h - d * 0.6); g.lineTo(x + w, y + h); g.closePath(); g.fill();
  g.save(); g.beginPath(); g.rect(x, y, w, h); g.clip();
  strokes(g, r, x, y, w, h, { n: 6, angle: 0, w: h * 0.12, colours: [m.lit, m.dark], alpha: [0.1, 0.3] });
  g.restore();
  g.strokeStyle = "rgba(20,21,23,.6)"; g.lineWidth = 1;
  g.strokeRect(x, y, w, h);
}

function paintClamp(g, cx, cy, R, r) {
  paintPatch(g, r, cx - R, cy - R, 2 * R, 2 * R, { colours: ["#c9c3b3", "#b3ad9e", "#d8d2c3"], n: 14, w: R * 0.6, alpha: 0.5 });
  // the container corner the jaw grips
  shadedBlock(g, cx - R * 0.95, cy + R * 0.05, R * 1.1, R * 0.9, R * 0.4, r, "cargo");
  // the jaw: two arms on a hinge pin
  shadedBlock(g, cx - R * 0.2, cy - R * 0.38, R * 0.9, R * 0.3, R * 0.25, r, "dark");
  shadedBlock(g, cx + R * 0.1, cy - R * 0.08, R * 0.24, R * 0.7, R * 0.2, r, "dark");
  g.fillStyle = "#e4ddcd"; g.beginPath(); g.arc(cx + R * 0.55, cy - R * 0.25, R * 0.12, 0, Math.PI * 2); g.fill();
  g.strokeStyle = INK; g.lineWidth = 1.2; g.stroke();
  g.fillStyle = "#1a1c1f"; g.beginPath(); g.arc(cx + R * 0.55, cy - R * 0.25, R * 0.04, 0, Math.PI * 2); g.fill();
  // hydraulic ram
  g.strokeStyle = "#5a5f65"; g.lineWidth = R * 0.1; g.lineCap = "round";
  g.beginPath(); g.moveTo(cx + R * 0.6, cy - R * 0.2); g.lineTo(cx + R * 0.85, cy + R * 0.55); g.stroke();
  g.strokeStyle = "#cdebf0"; g.lineWidth = R * 0.04;
  g.beginPath(); g.moveTo(cx + R * 0.62, cy - R * 0.12); g.lineTo(cx + R * 0.75, cy + R * 0.25); g.stroke();
  guide(g, cx - R * 0.2, cy - R * 0.62, cx + R * 0.9, cy - R * 0.62, { dash: [3, 3] });
}

function paintHinge(g, cx, cy, R, r) {
  paintPatch(g, r, cx - R, cy - R, 2 * R, 2 * R, { colours: ["#2f3337", "#44494e", "#25282b"], n: 14, w: R * 0.6, alpha: 0.6 });
  // radiator panel rising from the hinge
  g.fillStyle = MAT.cyan.lit;
  g.beginPath(); g.moveTo(cx - R * 0.55, cy - R * 0.05); g.lineTo(cx - R * 0.25, cy - R * 0.95); g.lineTo(cx + R * 0.65, cy - R * 0.95); g.lineTo(cx + R * 0.35, cy - R * 0.05); g.closePath(); g.fill();
  g.save(); g.clip();
  g.strokeStyle = "rgba(43,74,83,.5)"; g.lineWidth = 1;
  for (let i = 1; i < 10; i++) { const k = i / 10; g.beginPath(); g.moveTo(cx - R * 0.55 + R * 0.3 * k, cy - R * 0.05 - R * 0.9 * k); g.lineTo(cx + R * 0.35 + R * 0.3 * k, cy - R * 0.05 - R * 0.9 * k); g.stroke(); }
  strokes(g, r, cx - R, cy - R, 2 * R, R, { n: 8, angle: -1.25, w: R * 0.06, colours: ["#f4fbfc", "#79aeb9"], alpha: [0.15, 0.4] });
  g.restore();
  // knuckles on the pin
  for (let i = 0; i < 4; i++) {
    const x = cx - R * 0.6 + i * R * 0.3;
    const gr = g.createLinearGradient(0, cy - R * 0.12, 0, cy + R * 0.12);
    gr.addColorStop(0, "#e9e3d4"); gr.addColorStop(0.45, "#8d9296"); gr.addColorStop(1, "#1a1c1f");
    g.fillStyle = gr;
    g.fillRect(x, cy - R * 0.12, R * 0.26, R * 0.26);
    g.strokeStyle = "rgba(20,21,23,.7)"; g.lineWidth = 1; g.strokeRect(x, cy - R * 0.12, R * 0.26, R * 0.26);
  }
  // mount plate below
  shadedBlock(g, cx - R * 0.7, cy + R * 0.18, R * 1.3, R * 0.32, R * 0.22, r, "plate");
  guide(g, cx - R * 0.95, cy + 0.5, cx + R * 0.95, cy + 0.5, { colour: "rgba(166,219,228,.8)", dash: [6, 2, 1, 2] });
}

// ---- driver ----------------------------------------------------------------------------------------
export function initVista(canvas) {
  const ctx = canvas.getContext("2d");
  let W = 0, H = 0, dpr = 1, running = false, raf = 0, last = 0, clock = 0;
  let base = null, parts = [], L = null, built = 0, buildMs = 0;
  let prologue = false, mx = 0, my = 0, px = 0, py = 0;
  let art = null;

  const img = new Image();
  img.onload = () => { art = img; size(); };
  img.onerror = () => {};
  img.src = ART_URL;

  function layout(w, h) {
    const wide = w / h > 1.15;
    const u = Math.min(w, h * 1.7);
    // pixels per ship unit for the main view
    const s = wide ? Math.min(w * 0.0048, h * 0.0078) : Math.min(w * 0.0062, h * 0.0046);
    return {
      wide, u, s,
      main: wide ? [w * 0.66, h * 0.43] : [w * 0.5, h * 0.62],
      ortho: wide ? [w * 0.47, h * 0.8, w * 0.24] : [w * 0.08, h * 0.86, w * 0.36],
      insets: wide
        ? [[w * 0.9, h * 0.17, h * 0.085], [w * 0.92, h * 0.43, h * 0.07], [w * 0.885, h * 0.67, h * 0.075]]
        : [[w * 0.84, h * 0.4, w * 0.075], [w * 0.16, h * 0.42, w * 0.065], [w * 0.86, h * 0.78, w * 0.065]],
      block: wide ? [w - 18 * dpr - 250 * dpr, h - 18 * dpr - 64 * dpr, 250 * dpr, 64 * dpr] : null,
    };
  }

  function size() {
    const w = canvas.clientWidth || innerWidth, h = canvas.clientHeight || innerHeight;
    dpr = Math.min(devicePixelRatio || 1, 2, Math.sqrt(MAX_PIXELS / (w * h)));
    W = Math.round(w * dpr); H = Math.round(h * dpr);
    canvas.width = W; canvas.height = H;
    build();
    if (!running) paint(performance.now());
  }

  function project(L, off = [0, 0]) {
    const [ox, oy] = L.main, s = L.s;
    return (p) => { const c = cam(p); return [ox + c[0] * s - off[0], oy - c[1] * s - off[1]]; };
  }

  function build() {
    const began = performance.now();
    L = layout(W, H);
    const r = rng(11);
    // the sheet: paper, grid, frame
    base = document.createElement("canvas");
    base.width = W; base.height = H;
    const g = base.getContext("2d");
    if (art) {
      // paper matching the painting's own, with its grid at the same pitch
      const k = artBox()[4];
      drawPaper(g, W, H, { grid: 22.4 * k, seed: 5, tone: artTone.cached || (artTone.cached = artTone()), gridAlpha: 0.8, plain: true });
      parts = [];
    } else {
      drawPaper(g, W, H, { grid: Math.round(22 * dpr), seed: 5 });
      sheetFrame(g, W, H, { margin: 12 * dpr, scale: dpr });
      for (const [x, y] of [[30, 30], [W / dpr - 30, 30], [30, H / dpr - 30], [W / dpr - 30, H / dpr - 30]]) regMark(g, x * dpr, y * dpr, 7 * dpr);
      buildSheet(g, r);
      buildParts(r);
    }
    built = performance.now();
    buildMs = built - began;
  }

  function buildSheet(g, r) {
    const s = L.s, [mx0, my0] = L.main;
    // faint construction lines across the sheet: the ship's axis and the horizon
    const P = project(L);
    const a = P([-90, 0, 0]), b = P([80, 0, 0]);
    guide(g, a[0], a[1], b[0], b[1], { colour: "rgba(63,143,161,.45)", dash: [18 * dpr, 4 * dpr, 2 * dpr, 4 * dpr], width: 0.8 * dpr });
    guide(g, 0, my0 + 30 * s, W, my0 + 30 * s, { colour: "rgba(30,32,35,.14)", dash: [], width: 0.7 * dpr });
    for (const ang of [0.32, -0.32, 0.9]) {
      g.save(); g.strokeStyle = "rgba(30,32,35,.09)"; g.lineWidth = 0.7 * dpr;
      g.beginPath(); g.moveTo(mx0 - Math.cos(ang) * W, my0 - Math.sin(ang) * W); g.lineTo(mx0 + Math.cos(ang) * W, my0 + Math.sin(ang) * W); g.stroke(); g.restore();
    }
    // the concept painting's backdrop: loose dark paint behind the ship, ragged at the edges
    const bw = 150 * s, bh = 78 * s;
    g.save();
    paintPatch(g, r, mx0 - bw * 0.52, my0 - bh * 0.5, bw, bh, { colours: [GUN_DK, "#2a2d31", GUN, "#41474d"], n: 26, w: 22 * s, alpha: 0.4, angle: -0.12 });
    paintPatch(g, r, mx0 - bw * 0.35, my0 - bh * 0.32, bw * 0.7, bh * 0.62, { colours: ["#1e2023", "#2a2d31"], n: 12, w: 20 * s, alpha: 0.35, angle: -0.1 });
    // a pale cyan wash of reflected light, and a hard sunlit slash from the upper left
    paintPatch(g, r, mx0 + bw * 0.05, my0 + bh * 0.02, bw * 0.42, bh * 0.38, { colours: [CYAN, "#8fc9d4"], n: 10, w: 22 * s, alpha: 0.32, angle: -0.15 });
    for (let i = 0; i < 5; i++) dryBrush(g, r, mx0 - bw * 0.48 + i * 8 * s, my0 - bh * 0.42 + i * 3 * s, mx0 - bw * 0.05 + i * 10 * s, my0 - bh * 0.5 + i * 4 * s, { w: 6 * s, colour: "#f4efe3", alpha: 0.35 });
    // a few far stars scratched into the paint
    for (let i = 0; i < 30; i++) {
      const x = mx0 - bw * 0.45 + r() * bw * 0.9, y = my0 - bh * 0.42 + r() * bh * 0.84;
      g.fillStyle = `rgba(244,239,227,${0.25 + r() * 0.5})`;
      g.fillRect(x, y, (0.8 + r() * 1.2) * dpr, (0.8 + r() * 1.2) * dpr);
    }
    g.restore();

    // ghosted outlines of where each pulled part belongs, in pencil
    for (const part of PARTS) {
      if (!part.explode.some((v) => v)) continue;
      for (const p of part.prims) {
        const pts = primPoints(p).map(P);
        const xs = pts.map((q) => q[0]), ys = pts.map((q) => q[1]);
        g.save(); g.strokeStyle = "rgba(166,219,228,.4)"; g.lineWidth = 0.7 * dpr; g.setLineDash([3 * dpr, 3 * dpr]);
        g.strokeRect(Math.min(...xs), Math.min(...ys), Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
        g.restore();
      }
    }

    // orthographic side and top views
    drawOrtho(g, r);
    // close-ups
    const paints = [paintNozzle, paintClamp, paintHinge];
    L.insets.forEach(([x, y, R], i) => inset(g, x, y, R, (c) => paints[i](c, x, y, R, rng(40 + i)), { letter: "ABC"[i], scale: dpr }));
    // the title block
    if (L.block) titleBlock(g, ...L.block);
    // measurement marks along the top and right of the painting
    ruler(g, mx0 - bw * 0.5, my0 - bh * 0.56, mx0 + bw * 0.5, my0 - bh * 0.56, 6 * dpr, { scale: dpr });
    ruler(g, mx0 + bw * 0.56, my0 - bh * 0.5, mx0 + bw * 0.56, my0 + bh * 0.5, 6 * dpr, { scale: dpr });
  }

  function drawOrtho(g, r) {
    const [x0, y0, span] = L.ortho;
    const k = span / 122; // pixels per ship unit
    const ink = "rgba(30,32,35,.8)";
    const views = [
      { y: y0 - 18 * k, f: (p) => [p[0], -p[2]], name: "SIDE" },
      { y: y0 + 22 * k, f: (p) => [p[0], -p[1]], name: "TOP" },
    ];
    const cx = x0 + span / 2 + 4 * k;
    for (const v of views) {
      const T = ([a, b]) => [cx + a * k, v.y + b * k];
      g.save();
      g.lineWidth = 0.9 * dpr;
      g.strokeStyle = ink;
      for (const part of PARTS) for (const p of part.prims) {
        g.fillStyle = p.mat === "cyan" ? "rgba(166,219,228,.55)" : p.mat === "dark" ? "rgba(86,92,99,.45)" : "rgba(139,145,151,.22)";
        if (p.t === "box") {
          const pts = boxFaces(p).flatMap((f) => f.q).map((q) => T(v.f(q)));
          const xs = pts.map((q) => q[0]), ys = pts.map((q) => q[1]);
          const rx = Math.min(...xs), ry = Math.min(...ys), rw = Math.max(...xs) - rx, rh = Math.max(...ys) - ry;
          g.fillRect(rx, ry, rw, rh); g.strokeRect(rx, ry, rw, rh);
        } else if (p.t === "sph") {
          const c = T(v.f(p.c));
          g.beginPath(); g.arc(c[0], c[1], p.r * k, 0, Math.PI * 2); g.fill(); g.stroke();
        } else {
          const lat = v.name === "SIDE" ? p.z : p.y;
          const A = T([p.x0, -lat - p.r0]), B = T([p.x1, -lat - p.r1]), C = T([p.x1, -lat + p.r1]), D = T([p.x0, -lat + p.r0]);
          g.beginPath(); g.moveTo(...A); g.lineTo(...B); g.lineTo(...C); g.lineTo(...D); g.closePath(); g.fill(); g.stroke();
        }
      }
      // centre line, dash-dot
      guide(g, cx - 68 * k, v.y, cx + 62 * k, v.y, { colour: "rgba(63,143,161,.8)", dash: [10 * dpr, 3 * dpr, 2 * dpr, 3 * dpr], width: 0.7 * dpr });
      g.restore();
      // a little brushed shadow under each view, as if the draughtsman tinted it
      g.save(); g.globalAlpha = 0.35;
      dryBrush(g, r, cx - 60 * k, v.y + 11 * k, cx + 50 * k, v.y + 11 * k, { w: 3 * k, colour: GUN, alpha: 0.5 });
      g.restore();
      g.font = `600 ${10 * dpr}px ${FONT_LABEL}`;
      g.fillStyle = INK; g.textAlign = "left"; g.textBaseline = "middle";
      g.fillText(v.name, cx - 70 * k - 28 * dpr, v.y);
    }
    const top = views[0].y, bot = views[1].y;
    dimension(g, cx - 64 * k, top - 10 * k, cx + 57 * k, top - 10 * k, -8 * dpr, { text: "121.0", scale: dpr });
    dimension(g, cx + 63 * k, top - 11 * k, cx + 63 * k, top + 11 * k, -8 * dpr, { text: "", scale: dpr });
    dimension(g, cx - 64 * k, bot + 16 * k, cx - 15 * k, bot + 16 * k, 8 * dpr, { text: "", scale: dpr });
    leader(g, cx - 15 * k, bot - 9 * k, cx + 20 * k, bot - 22 * k + 0, { scale: dpr, alpha: 0.6 });
  }

  function titleBlock(g, x, y, w, h) {
    g.save();
    g.fillStyle = "rgba(244,239,227,.9)";
    g.fillRect(x, y, w, h);
    g.strokeStyle = INK; g.lineWidth = 1.2 * dpr; g.strokeRect(x, y, w, h);
    g.lineWidth = 0.6 * dpr;
    const rows = [0.42, 0.72];
    for (const k of rows) { g.beginPath(); g.moveTo(x, y + h * k); g.lineTo(x + w, y + h * k); g.stroke(); }
    for (const k of [0.4, 0.7]) { g.beginPath(); g.moveTo(x + w * k, y + h * rows[0]); g.lineTo(x + w * k, y + h); g.stroke(); }
    g.fillStyle = INK; g.textBaseline = "middle"; g.textAlign = "left";
    g.font = `700 ${14 * dpr}px ${FONT_LABEL}`;
    g.fillText("KITTIWAKE · LIGHT FREIGHTER", x + 8 * dpr, y + h * 0.21);
    g.font = `500 ${8 * dpr}px ${FONT_MONO}`;
    g.fillStyle = "rgba(30,32,35,.75)";
    const cell = (t, kx, ky) => g.fillText(t, x + w * kx + 6 * dpr, y + h * ky);
    cell("GENERAL ARRANGEMENT", 0, 0.57); cell("SCALE 1:200", 0.4, 0.57); cell("SHEET 1/4", 0.7, 0.57);
    cell("DRAWN", 0, 0.86); cell("CHECKED", 0.4, 0.86); cell("REV C", 0.7, 0.86);
    g.restore();
  }

  function buildParts(r) {
    const P = project(L);
    parts = PARTS.map((part, i) => {
      const pts = part.prims.flatMap(primPoints).map(P);
      const pad = 10 * dpr;
      const x0 = Math.floor(Math.min(...pts.map((q) => q[0])) - pad), y0 = Math.floor(Math.min(...pts.map((q) => q[1])) - pad);
      const x1 = Math.ceil(Math.max(...pts.map((q) => q[0])) + pad), y1 = Math.ceil(Math.max(...pts.map((q) => q[1])) + pad);
      const c = document.createElement("canvas");
      c.width = Math.max(1, x1 - x0); c.height = Math.max(1, y1 - y0);
      const g = c.getContext("2d");
      const proj = project(L, [x0, y0]);
      const rr = rng(100 + i);
      const prims = [...part.prims].sort((a, b) => cam(primCentre(a))[2] - cam(primCentre(b))[2]);
      for (const p of prims) paintPrim(g, p, proj, L.s, rr);
      const ec = cam(part.explode);
      const depth = cam(part.prims.map(primCentre).reduce((a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]]).map((v) => v / part.prims.length))[2] + ec[2] * 0.5;
      return { part, canvas: c, x0, y0, depth, shift: [ec[0] * L.s, -ec[1] * L.s], phase: i * 0.7 };
    }).sort((a, b) => a.depth - b.depth);
    void r;
  }

  // How far apart the parts are now: they breathe slowly in and out along their axes.
  function explodeK(t, ph) {
    if (reducedMotion()) return 1;
    return 0.82 + 0.18 * (0.5 + 0.5 * Math.sin(t * 0.32 + ph));
  }

  function paint(now) {
    const t = now / 1000;
    const dt = last ? Math.min(0.1, t - last) : 0; last = t;
    if (running && !reducedMotion()) clock += dt;
    if (!base) return;
    px += (mx - px) * Math.min(1, dt * 2); py += (my - py) * Math.min(1, dt * 2);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.save();
    if (prologue && L && !art) {
      // the prologue moves slowly over the sheet, as a camera over a drawing board
      const k = reducedMotion() ? 0.5 : (Math.sin(clock * 0.05) + 1) / 2;
      const z = 1.18 + 0.06 * Math.sin(clock * 0.07);
      const fx = L.main[0] + (k - 0.5) * W * 0.12, fy = L.main[1] - H * 0.04;
      ctx.translate(W / 2, H * 0.42);
      ctx.scale(z, z);
      ctx.translate(-fx, -fy);
    }
    ctx.drawImage(base, 0, 0);
    if (art) drawArt();
    const P = L && project(L);
    const lift = reducedMotion() ? 0 : 1;
    for (const p of parts) {
      const k = explodeK(clock, p.phase);
      const par = [px * 6 * dpr * lift * (p.depth > 0 ? 1 : 0.6), py * 4 * dpr * lift];
      const dx = p.shift[0] * k + par[0], dy = p.shift[1] * k + par[1];
      // dashed guide lines from where the part fits to where it is now
      for (const a of p.part.anchors || []) {
        const q = P(a);
        guide(ctx, q[0] + par[0] * 0.3, q[1] + par[1] * 0.3, q[0] + dx, q[1] + dy, { colour: "rgba(30,32,35,.6)", width: 0.9 * dpr, dash: [5 * dpr, 4 * dpr] });
        ctx.fillStyle = INK; ctx.beginPath(); ctx.arc(q[0] + par[0] * 0.3, q[1] + par[1] * 0.3, 1.6 * dpr, 0, Math.PI * 2); ctx.fill();
      }
      // a soft cast shadow on the paint below, then the part
      ctx.drawImage(p.canvas, p.x0 + dx, p.y0 + dy);
    }
    if (parts.length) callouts(P);
    ctx.restore();
  }

  // Where the painted sheet goes: on wide screens it fits the height and sits right, leaving
  // the menu its empty left third; on tall ones it sits at the bottom, below the menu. Any gap
  // is paper of the same tone and grid, blended into the painting's edge.
  function artBox() {
    const ar = art.width / art.height;
    let k, ax, ay;
    if (W / H > 1.15) {
      // cover the screen, but no wider than keeps the ship (from a third of the way across the
      // painting) clear of the menu
      k = Math.min(Math.max(W / art.width, H / art.height) * 1.02, (0.87 * W) / art.width);
      ax = W - art.width * k; ay = (H - art.height * k) / 2;
    } else {
      k = W / 0.78 / art.width;
      ax = W - art.width * k; ay = H - art.height * k;
    }
    return [ax, ay, art.width * k, art.height * k, k];
  }

  // The sheet's paper tone, sampled from its empty left margin.
  function artTone() {
    const c = document.createElement("canvas");
    c.width = 8; c.height = 8;
    const g = c.getContext("2d");
    g.drawImage(art, art.width * 0.02, art.height * 0.3, art.width * 0.03, art.height * 0.4, 0, 0, 8, 8);
    const d = g.getImageData(0, 0, 8, 8).data;
    let r = 0, gg = 0, b = 0;
    for (let i = 0; i < d.length; i += 4) { r += d[i]; gg += d[i + 1]; b += d[i + 2]; }
    const n = d.length / 4, hex = (v) => Math.round(v / n).toString(16).padStart(2, "0");
    return `#${hex(r)}${hex(gg)}${hex(b)}`;
  }

  function drawArt() {
    const still = reducedMotion();
    const [ax, ay, dw, dh] = artBox();
    const dx = still ? 0 : Math.sin(clock * 0.045) * dw * 0.006 - px * 6 * dpr;
    const dy = still ? 0 : Math.cos(clock * 0.037) * dh * 0.004 - py * 4 * dpr;
    ctx.save();
    if (prologue) {
      // the prologue pushes in on the main view of the ship
      const fx = ax + dw * 0.62, fy = ay + dh * 0.42;
      ctx.translate(W * 0.5, H * 0.4);
      ctx.scale(1.12, 1.12);
      ctx.translate(-fx, -fy);
    }
    const x = ax + dx, y = ay + dy;
    ctx.drawImage(art, x, y, dw, dh);
    // blend the seams into the paper round it
    const tone = artTone.cached || (artTone.cached = artTone());
    const fade = 48 * dpr;
    const seam = (x0, y0, x1, y1) => {
      const g = ctx.createLinearGradient(x0, y0, x1, y1);
      g.addColorStop(0, tone); g.addColorStop(1, tone + "00");
      ctx.fillStyle = g;
      ctx.fillRect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0) || W, Math.abs(y1 - y0) || H);
    };
    if (x > 0) seam(x, 0, x + fade, 0);
    if (y > 0) seam(0, y, 0, y + fade);
    if (y + dh < H) seam(0, y + dh, 0, y + dh - fade);
    ctx.restore();
  }

  // Callouts from the parts to blank label boxes at the edge of the painting.
  function callouts(P) {
    const s = L.s, [mx0, my0] = L.main;
    const at = (id, p3) => {
      const pp = parts.find((q) => q.part.id === id);
      const k = explodeK(clock, pp.phase);
      const q = P(p3);
      return [q[0] + pp.shift[0] * k, q[1] + pp.shift[1] * k];
    };
    const notes = [
      ["crew", [50, 0, 6], [mx0 + 70 * s, my0 - 40 * s]],
      ["rad_top", [-26, 0, 26], [mx0 - 48 * s, my0 - 50 * s]],
      ["tank_star", [-15, -9, 5], [mx0 + 18 * s, my0 + 44 * s]],
      ["drive", [-62, 0, 5], [mx0 - 86 * s, my0 - 18 * s]],
      ["cargo_low", [14, -4.3, -9], [mx0 + 52 * s, my0 + 30 * s]],
      ["reactor", [-50, -5, 3], [mx0 - 70 * s, my0 + 34 * s]],
    ];
    for (const [id, p3, box] of notes) {
      const a = at(id, p3);
      leader(ctx, a[0], a[1], box[0], box[1], { scale: dpr, alpha: 0.85, box: [30, 10] });
    }
    // dashed leaders from the close-ups to what they show
    const links = [["drive", [-64, 0, 0], 0], ["cargo_top", [20, 4.3, 10.6], 1], ["rad_low", [-26, 0, -8], 2]];
    for (const [id, p3, i] of links) {
      const [x, y, R] = L.insets[i];
      const a = at(id, p3);
      const ang = Math.atan2(a[1] - y, a[0] - x);
      guide(ctx, x + Math.cos(ang) * (R + 4 * dpr), y + Math.sin(ang) * (R + 4 * dpr), a[0], a[1], { colour: "rgba(63,143,161,.75)", width: 0.8 * dpr, dash: [2 * dpr, 3 * dpr] });
      ctx.strokeStyle = "rgba(63,143,161,.9)"; ctx.lineWidth = 0.9 * dpr;
      ctx.beginPath(); ctx.arc(a[0], a[1], 5 * dpr, 0, Math.PI * 2); ctx.stroke();
    }
  }

  const loop = (now) => { if (!running) return; paint(now); raf = requestAnimationFrame(loop); };
  addEventListener("resize", () => { clearTimeout(size.t); size.t = setTimeout(size, 150); });
  addEventListener("pointermove", (e) => { mx = e.clientX / innerWidth - 0.5; my = e.clientY / innerHeight - 0.5; });
  // the label font must be ready before the sheet is painted into its cache
  (document.fonts ? document.fonts.load(`600 10px ${FONT_LABEL}`).then(() => document.fonts.load(`500 8px ${FONT_MONO}`)).catch(() => {}) : Promise.resolve()).then(size);
  size();

  return {
    start() { if (running) return; running = true; last = 0; raf = requestAnimationFrame(loop); },
    stop() { running = false; cancelAnimationFrame(raf); },
    setPrologue(active) {
      prologue = !!active;
      if (!running && base) paint(performance.now());
    },
    get prologue() { return prologue; },
    get scene() { return L; },
    get buildMs() { return buildMs; },
    get art() { return !!art; },
  };
}
