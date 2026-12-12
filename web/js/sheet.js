// The concept-sheet look shared by every canvas: warm paper with a faint blueprint grid,
// drafting marks (guide lines, leader lines ending in blank label boxes, measurement marks,
// circular insets) and loose brushwork. Pure drawing helpers; nothing here knows the game.

// Two sheets: dark drafting film (the default) and warm paper. The canvases read these live
// bindings as they draw, so setSheetTheme() swaps every map at its next frame.
const THEMES = {
  dark: {
    PAPER: "#161a1f", PAPER_HI: "#20252b", PAPER_LO: "#0f1216", INK: "#dfe4e2",
    GRID: "92,158,178", SKETCH: "#2c3237", HALO: "18,21,25",
    WASH: ["rgba(70,110,130,.06)", "rgba(0,0,0,.18)"], FIBRE: ["rgba(0,0,0,", "rgba(150,190,205,"], VIGNETTE: "0,0,0", VIGNETTE_A: 0.35,
  },
  light: {
    PAPER: "#ebe5d6", PAPER_HI: "#f4efe3", PAPER_LO: "#d9d2c1", INK: "#1e2023",
    GRID: "70,112,128", SKETCH: "#d6cfbd", HALO: "240,235,222",
    WASH: ["rgba(196,176,140,.05)", "rgba(255,252,244,.14)"], FIBRE: ["rgba(120,104,80,", "rgba(255,255,250,"], VIGNETTE: "90,74,50", VIGNETTE_A: 0.11,
  },
};
export let DARK = true;
export let PAPER, PAPER_HI, PAPER_LO, INK, GRID, SKETCH;
let T = THEMES.dark, INK_RGB = "223,228,226";
export const GUN = "#565c63";      // gunmetal
export const GUN_LT = "#8b9197";
export const GUN_DK = "#33373c";
export const CYAN = "#a6dbe4";     // pale cyan accent
export const CYAN_DK = "#3f8fa1";

// Ink at an opacity, and the sheet's own tone at an opacity (for haloes behind labels).
export const ink = (a) => `rgba(${INK_RGB},${a})`;
export const halo = (a) => `rgba(${T.HALO},${a})`;

const themeListeners = new Set();
export function onSheetTheme(fn) { themeListeners.add(fn); return () => themeListeners.delete(fn); }
export function setSheetTheme(dark) {
  DARK = !!dark;
  T = THEMES[DARK ? "dark" : "light"];
  ({ PAPER, PAPER_HI, PAPER_LO, INK, GRID, SKETCH } = T);
  INK_RGB = hexRgb(INK).join(",");
  paperCache.clear();
  for (const fn of themeListeners) fn(DARK);
}

export const FONT_LABEL = "'Barlow Condensed', 'Arial Narrow', system-ui, sans-serif";
export const FONT_MONO = "'IBM Plex Mono', ui-monospace, monospace";

// A small seeded generator, so brushwork is the same every frame.
export function rng(seed) {
  let s = (seed >>> 0) || 1;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function hexRgb(hex) {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

// A colour made legible as ink on the sheet, keeping its hue: on paper, pale config colours
// (factions, planets, strains) are pulled towards soot; on dark film, dark ones are lifted.
export function inkHex(hex) {
  if (!hex || hex[0] !== "#" || hex.length < 7) return hex;
  const [r, g, b] = hexRgb(hex.slice(0, 7));
  const l = (0.3 * r + 0.59 * g + 0.11 * b) / 255;
  const k = DARK ? Math.max(0, Math.min(0.7, (0.6 - l) * 1.4)) : Math.max(0, Math.min(0.7, (l - 0.36) * 1.4));
  const to = DARK ? 228 : 30;
  const out = [r, g, b].map((v) => Math.round(v + (to - v) * k));
  return "#" + out.map((v) => v.toString(16).padStart(2, "0")).join("");
}

export function mixHex(a, b, t) {
  const A = hexRgb(a), B = hexRgb(b);
  return `rgb(${A.map((v, i) => Math.round(v + (B[i] - v) * t)).join(",")})`;
}

const makeCanvas = (w, h) => {
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(w));
  c.height = Math.max(1, Math.round(h));
  return c;
};

// ---- paper ------------------------------------------------------------------------------------

const paperCache = new Map();

// The sheet itself, cached per size: paper tone, fibres, a few washes, and the grid.
export function paperTexture(w, h, { grid = 24, major = 5, seed = 3, tone = PAPER, gridAlpha = 1, plain = false } = {}) {
  const key = `${DARK}:${w}x${h}:${grid}:${major}:${seed}:${tone}:${gridAlpha}:${plain}`;
  if (paperCache.has(key)) return paperCache.get(key);
  if (paperCache.size > 6) paperCache.clear();
  const c = makeCanvas(w, h);
  const g = c.getContext("2d");
  const r = rng(seed);
  g.fillStyle = tone;
  g.fillRect(0, 0, w, h);
  // broad, uneven washes: the paper took the paint unevenly (none on plain paper)
  for (let i = 0; i < (plain ? 0 : 9); i++) {
    const x = r() * w, y = r() * h, rad = (0.2 + r() * 0.45) * Math.max(w, h);
    const wash = g.createRadialGradient(x, y, 0, x, y, rad);
    const warm = r() < 0.6;
    wash.addColorStop(0, warm ? T.WASH[0] : T.WASH[1]);
    wash.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = wash;
    g.fillRect(0, 0, w, h);
  }
  // fibres
  const n = Math.min(9000, (w * h) / 220);
  for (let i = 0; i < n; i++) {
    const x = r() * w, y = r() * h, l = 2 + r() * 7, a = r() * Math.PI;
    g.strokeStyle = r() < 0.5 ? `${T.FIBRE[0]}${0.03 + r() * 0.05})` : `${T.FIBRE[1]}${0.05 + r() * 0.08})`;
    g.lineWidth = 0.6;
    g.beginPath();
    g.moveTo(x, y);
    g.lineTo(x + Math.cos(a) * l, y + Math.sin(a) * l);
    g.stroke();
  }
  // the blueprint grid underneath the paint
  if (grid > 0) {
    for (let x = 0, i = 0; x <= w; x += grid, i++) {
      g.fillStyle = `rgba(${GRID},${(i % major ? 0.085 : 0.17) * gridAlpha})`;
      g.fillRect(Math.round(x), 0, 1, h);
    }
    for (let y = 0, i = 0; y <= h; y += grid, i++) {
      g.fillStyle = `rgba(${GRID},${(i % major ? 0.085 : 0.17) * gridAlpha})`;
      g.fillRect(0, Math.round(y), w, 1);
    }
  }
  // a soft darkening towards the edges of the sheet
  if (plain) { paperCache.set(key, c); return c; }
  const v = g.createRadialGradient(w / 2, h / 2, Math.min(w, h) * 0.35, w / 2, h / 2, Math.hypot(w, h) * 0.62);
  v.addColorStop(0, `rgba(${T.VIGNETTE},0)`);
  v.addColorStop(1, `rgba(${T.VIGNETTE},${T.VIGNETTE_A})`);
  g.fillStyle = v;
  g.fillRect(0, 0, w, h);
  paperCache.set(key, c);
  return c;
}

export function drawPaper(ctx, w, h, opts) {
  ctx.drawImage(paperTexture(Math.ceil(w), Math.ceil(h), opts), 0, 0);
}

// The drafting border: a ruled frame with zone letters and numbers and ticks along it.
export function sheetFrame(ctx, w, h, { margin = 14, alpha = 1, zones = true, scale = 1 } = {}) {
  ctx.save();
  ctx.globalAlpha = alpha;
  const m = margin;
  ctx.strokeStyle = ink(.5);
  ctx.lineWidth = 1 * scale;
  ctx.strokeRect(m + 0.5, m + 0.5, w - 2 * m - 1, h - 2 * m - 1);
  ctx.strokeStyle = ink(.22);
  ctx.strokeRect(m + 6 * scale + 0.5, m + 6 * scale + 0.5, w - 2 * m - 12 * scale - 1, h - 2 * m - 12 * scale - 1);
  if (zones) {
    ctx.fillStyle = ink(.45);
    ctx.font = `600 ${9 * scale}px ${FONT_MONO}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const nx = Math.max(4, Math.round(w / (180 * scale))), ny = Math.max(3, Math.round(h / (180 * scale)));
    for (let i = 0; i <= nx; i++) {
      const x = m + ((w - 2 * m) * i) / nx;
      tick(ctx, x, m, x, m + 6 * scale);
      tick(ctx, x, h - m, x, h - m - 6 * scale);
      if (i < nx) {
        const cx = m + ((w - 2 * m) * (i + 0.5)) / nx;
        ctx.fillText(String(i + 1), cx, m + 3 * scale);
        ctx.fillText(String(i + 1), cx, h - m - 3 * scale);
      }
    }
    for (let j = 0; j <= ny; j++) {
      const y = m + ((h - 2 * m) * j) / ny;
      tick(ctx, m, y, m + 6 * scale, y);
      tick(ctx, w - m, y, w - m - 6 * scale, y);
      if (j < ny) {
        const cy = m + ((h - 2 * m) * (j + 0.5)) / ny;
        const L = String.fromCharCode(65 + j);
        ctx.fillText(L, m + 3 * scale, cy);
        ctx.fillText(L, w - m - 3 * scale, cy);
      }
    }
  }
  ctx.restore();
}

function tick(ctx, ax, ay, bx, by) {
  ctx.beginPath();
  ctx.moveTo(ax, ay);
  ctx.lineTo(bx, by);
  ctx.stroke();
}

// A registration cross with a circle, as in a sheet's corners.
export function regMark(ctx, x, y, r = 7, colour = ink(.45)) {
  ctx.save();
  ctx.strokeStyle = colour;
  ctx.lineWidth = 0.8;
  ctx.beginPath();
  ctx.arc(x, y, r * 0.6, 0, Math.PI * 2);
  ctx.moveTo(x - r, y); ctx.lineTo(x + r, y);
  ctx.moveTo(x, y - r); ctx.lineTo(x, y + r);
  ctx.stroke();
  ctx.restore();
}

// ---- drafting marks ---------------------------------------------------------------------------

// A dashed guide line, showing where a part fits.
export function guide(ctx, ax, ay, bx, by, { colour = ink(.55), width = 0.9, dash = [5, 4] } = {}) {
  ctx.save();
  ctx.strokeStyle = colour;
  ctx.lineWidth = width;
  ctx.setLineDash(dash);
  ctx.beginPath();
  ctx.moveTo(ax, ay);
  ctx.lineTo(bx, by);
  ctx.stroke();
  ctx.restore();
}

// A callout: a dot on the part, a thin leader (with one elbow) and a small label box at the end.
// With no text the box is left blank, as on a sheet still waiting for its notes.
export function leader(ctx, ax, ay, bx, by, {
  text = "", colour = INK, alpha = 0.8, box = [34, 11], elbow = true, font = `600 9px ${FONT_MONO}`, scale = 1, fill = halo(.85),
} = {}) {
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.strokeStyle = colour;
  ctx.fillStyle = colour;
  ctx.lineWidth = 0.8 * scale;
  ctx.beginPath();
  ctx.arc(ax, ay, 1.8 * scale, 0, Math.PI * 2);
  ctx.fill();
  const ex = elbow ? bx - Math.sign(bx - ax || 1) * 14 * scale : bx;
  ctx.beginPath();
  ctx.moveTo(ax, ay);
  ctx.lineTo(ex, by);
  ctx.lineTo(bx, by);
  ctx.stroke();
  ctx.font = font;
  const bw = text ? Math.max(box[0] * scale, ctx.measureText(text).width + 8 * scale) : box[0] * scale;
  const bh = box[1] * scale;
  const x0 = bx >= ax ? bx : bx - bw;
  ctx.fillStyle = fill;
  ctx.fillRect(x0, by - bh / 2, bw, bh);
  ctx.strokeRect(x0 + 0.5, by - bh / 2 + 0.5, bw - 1, bh - 1);
  if (text) {
    ctx.fillStyle = colour;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(text, x0 + bw / 2, by + 0.5);
  }
  ctx.restore();
  return [x0, by - bh / 2, bw, bh];
}

// A dimension: extension lines from a and b, a measured line offset from them, and end ticks.
export function dimension(ctx, ax, ay, bx, by, off = 12, { text = "", colour = ink(.55), scale = 1 } = {}) {
  const dx = bx - ax, dy = by - ay, L = Math.hypot(dx, dy) || 1;
  const nx = -dy / L, ny = dx / L;
  const pa = [ax + nx * off, ay + ny * off], pb = [bx + nx * off, by + ny * off];
  ctx.save();
  ctx.strokeStyle = colour;
  ctx.fillStyle = colour;
  ctx.lineWidth = 0.7 * scale;
  ctx.beginPath();
  ctx.moveTo(ax + nx * 3 * Math.sign(off), ay + ny * 3 * Math.sign(off)); ctx.lineTo(pa[0] + nx * 4 * Math.sign(off), pa[1] + ny * 4 * Math.sign(off));
  ctx.moveTo(bx + nx * 3 * Math.sign(off), by + ny * 3 * Math.sign(off)); ctx.lineTo(pb[0] + nx * 4 * Math.sign(off), pb[1] + ny * 4 * Math.sign(off));
  ctx.moveTo(pa[0], pa[1]); ctx.lineTo(pb[0], pb[1]);
  ctx.stroke();
  // oblique ticks at each end, as architects draw them
  const t = 3.5 * scale;
  for (const p of [pa, pb]) {
    ctx.beginPath();
    ctx.moveTo(p[0] - (dx / L + nx) * t, p[1] - (dy / L + ny) * t);
    ctx.lineTo(p[0] + (dx / L + nx) * t, p[1] + (dy / L + ny) * t);
    ctx.stroke();
  }
  if (text) {
    ctx.font = `500 ${8.5 * scale}px ${FONT_MONO}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const mx = (pa[0] + pb[0]) / 2 + nx * 7 * scale * Math.sign(off), my = (pa[1] + pb[1]) / 2 + ny * 7 * scale * Math.sign(off);
    ctx.translate(mx, my);
    let ang = Math.atan2(dy, dx);
    if (ang > Math.PI / 2 || ang < -Math.PI / 2) ang += Math.PI;
    ctx.rotate(ang);
    ctx.fillText(text, 0, 0);
  }
  ctx.restore();
}

// A ruler of small measurement marks along a line, every `step` pixels, longer every fifth.
export function ruler(ctx, ax, ay, bx, by, step = 6, { colour = ink(.35), len = 4, scale = 1 } = {}) {
  const dx = bx - ax, dy = by - ay, L = Math.hypot(dx, dy) || 1;
  const nx = -dy / L, ny = dx / L;
  ctx.save();
  ctx.strokeStyle = colour;
  ctx.lineWidth = 0.6 * scale;
  ctx.beginPath();
  for (let d = 0, i = 0; d <= L; d += step, i++) {
    const x = ax + (dx / L) * d, y = ay + (dy / L) * d, l = (i % 5 ? len : len * 2) * scale;
    ctx.moveTo(x, y);
    ctx.lineTo(x + nx * l, y + ny * l);
  }
  ctx.stroke();
  ctx.restore();
}

// A circular close-up: paper inside, the painting from `paint(ctx)` clipped to it, a double
// ring with measurement ticks round it, and a reference letter.
export function inset(ctx, cx, cy, r, paint, { letter = "", scale = 1, tone = PAPER_HI } = {}) {
  ctx.save();
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.fillStyle = tone;
  ctx.fill();
  ctx.clip();
  paint(ctx);
  ctx.restore();
  ctx.save();
  ctx.strokeStyle = INK;
  ctx.lineWidth = 1.6 * scale;
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.stroke();
  ctx.lineWidth = 0.6 * scale;
  ctx.strokeStyle = ink(.55);
  ctx.beginPath();
  ctx.arc(cx, cy, r + 4 * scale, 0, Math.PI * 2);
  ctx.stroke();
  ctx.beginPath();
  for (let i = 0; i < 72; i++) {
    const a = (i / 72) * Math.PI * 2, l = (i % 6 ? 2.5 : 5) * scale;
    ctx.moveTo(cx + Math.cos(a) * (r + 4 * scale), cy + Math.sin(a) * (r + 4 * scale));
    ctx.lineTo(cx + Math.cos(a) * (r + 4 * scale + l), cy + Math.sin(a) * (r + 4 * scale + l));
  }
  ctx.stroke();
  if (letter) {
    const lx = cx + r * 0.74, ly = cy - r * 0.74;
    ctx.fillStyle = PAPER_HI;
    ctx.beginPath();
    ctx.arc(lx, ly, 8.5 * scale, 0, Math.PI * 2);
    ctx.fill();
    ctx.lineWidth = 1 * scale;
    ctx.strokeStyle = INK;
    ctx.stroke();
    ctx.fillStyle = INK;
    ctx.font = `700 ${10 * scale}px ${FONT_LABEL}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(letter, lx, ly + 0.5);
  }
  ctx.restore();
}

// ---- brushwork --------------------------------------------------------------------------------

// Loose strokes laid inside the current clip: `n` strokes of width w, mostly along `angle`,
// picked from `colours`, over the box (x, y, bw, bh).
export function strokes(ctx, r, x, y, bw, bh, { n = 30, angle = 0, spread = 0.25, w = 6, len = 0.5, colours = [GUN], alpha = [0.15, 0.45] } = {}) {
  ctx.save();
  ctx.lineCap = "round";
  for (let i = 0; i < n; i++) {
    const a = angle + (r() - 0.5) * spread;
    const L = (0.25 + r() * len) * Math.max(bw, bh);
    const sx = x + r() * bw, sy = y + r() * bh;
    ctx.strokeStyle = colours[(r() * colours.length) | 0];
    ctx.globalAlpha = alpha[0] + r() * (alpha[1] - alpha[0]);
    ctx.lineWidth = w * (0.5 + r());
    ctx.beginPath();
    ctx.moveTo(sx - Math.cos(a) * L / 2, sy - Math.sin(a) * L / 2);
    const bend = (r() - 0.5) * w * 1.5;
    ctx.quadraticCurveTo(sx - Math.sin(a) * bend, sy + Math.cos(a) * bend, sx + Math.cos(a) * L / 2, sy + Math.sin(a) * L / 2);
    ctx.stroke();
  }
  ctx.restore();
}

// A dry-brush smear with ragged ends: several thin parallel strokes that break up.
export function dryBrush(ctx, r, ax, ay, bx, by, { w = 18, colour = INK, alpha = 0.5, bristles = 9 } = {}) {
  const dx = bx - ax, dy = by - ay, L = Math.hypot(dx, dy) || 1;
  const nx = -dy / L, ny = dx / L;
  ctx.save();
  ctx.strokeStyle = colour;
  ctx.lineCap = "round";
  for (let i = 0; i < bristles; i++) {
    const o = ((i / (bristles - 1)) - 0.5) * w + (r() - 0.5) * 2;
    const s0 = r() * 0.18, s1 = 1 - r() * 0.25;
    ctx.globalAlpha = alpha * (0.35 + r() * 0.65);
    ctx.lineWidth = (w / bristles) * (0.9 + r() * 1.3);
    ctx.beginPath();
    ctx.moveTo(ax + dx * s0 + nx * o, ay + dy * s0 + ny * o);
    ctx.lineTo(ax + dx * s1 + nx * o + (r() - 0.5) * 3, ay + dy * s1 + ny * o + (r() - 0.5) * 3);
    ctx.stroke();
  }
  ctx.restore();
}

// A rough paint patch: overlapping dry-brush strokes filling an area, used behind a subject.
export function paintPatch(ctx, r, x, y, bw, bh, { colours = [GUN_DK, GUN, INK], angle = -0.18, n = 40, w = 40, alpha = 0.5 } = {}) {
  for (let i = 0; i < n; i++) {
    const cx = x + r() * bw, cy = y + r() * bh;
    const L = (0.25 + r() * 0.5) * bw;
    const a = angle + (r() - 0.5) * 0.25;
    dryBrush(ctx, r, cx - Math.cos(a) * L / 2, cy - Math.sin(a) * L / 2, cx + Math.cos(a) * L / 2, cy + Math.sin(a) * L / 2,
      { w: w * (0.6 + r() * 0.8), colour: colours[(r() * colours.length) | 0], alpha: alpha * (0.5 + r() * 0.5), bristles: 7 });
  }
}

// A label in a technical box, square cornered with a hairline rule; `bg` fills it.
export function tagBox(ctx, x, y, text, { ink = INK, bg = PAPER_HI, rule = INK, size = 10, align = "center", font = FONT_LABEL, weight = 600, pad = 0.45 } = {}) {
  ctx.font = `${weight} ${size}px ${font}`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const tw = ctx.measureText(text).width;
  const w = tw + size * pad * 2 + 2, h = size * 1.42;
  const x0 = align === "left" ? x : align === "right" ? x - w : x - w / 2;
  if (bg) {
    ctx.fillStyle = bg;
    ctx.fillRect(x0, y - h / 2, w, h);
  }
  if (rule) {
    ctx.strokeStyle = rule;
    ctx.lineWidth = 1;
    ctx.strokeRect(Math.round(x0) + 0.5, Math.round(y - h / 2) + 0.5, Math.round(w) - 1, Math.round(h) - 1);
  }
  ctx.fillStyle = ink;
  ctx.fillText(text, x0 + w / 2, y + 0.5);
  return w;
}

// Start on the theme the page chose before any script ran (index.html sets it).
setSheetTheme(typeof document === "undefined" || document.documentElement.dataset.theme !== "light");
