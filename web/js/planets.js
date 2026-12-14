// Planet, moon and Sun drawing for the campaign map (web/js/system.js). Presentation only.
//
// Each body gets a procedural surface (bands, continents, caps, craters, storms) ray-cast once
// onto a sphere and cached at a few power-of-two sizes, so zooming only rescales a sprite. A
// shared shading sprite (terminator, limb darkening) is drawn over it, turned so the lit side
// faces the Sun; an atmosphere rim glows on the lit limb of worlds that have air.

const TAU = Math.PI * 2;
const SIZES = [16, 32, 64, 128, 256]; // sprite diameters in device pixels
const canvasOf = (n) => {
  if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(n, n);
  const c = document.createElement("canvas"); c.width = n; c.height = n; return c;
};
const clamp = (x, a = 0, b = 1) => (x < a ? a : x > b ? b : x);
const mix = (a, b, t) => a + (b - a) * t;
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };
function rgb(hex) {
  const h = hex.replace("#", "");
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}
const mixC = (a, b, t) => [mix(a[0], b[0], t), mix(a[1], b[1], t), mix(a[2], b[2], t)];

// ---- 3D value noise on the unit sphere (seeded per body, so every world differs) --------
function hash3(x, y, z, s) {
  let h = (x * 374761393 + y * 668265263 + z * 2147483647 + s * 1274126177) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
}
function noise3(x, y, z, s) {
  const xi = Math.floor(x), yi = Math.floor(y), zi = Math.floor(z);
  const xf = x - xi, yf = y - yi, zf = z - zi;
  const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf), w = zf * zf * (3 - 2 * zf);
  const c = (dx, dy, dz) => hash3(xi + dx, yi + dy, zi + dz, s);
  const x00 = mix(c(0, 0, 0), c(1, 0, 0), u), x10 = mix(c(0, 1, 0), c(1, 1, 0), u);
  const x01 = mix(c(0, 0, 1), c(1, 0, 1), u), x11 = mix(c(0, 1, 1), c(1, 1, 1), u);
  return mix(mix(x00, x10, v), mix(x01, x11, v), w);
}
function fbm(x, y, z, s, oct = 4) {
  let a = 0, amp = 0.5, f = 1;
  for (let i = 0; i < oct; i++) { a += amp * noise3(x * f, y * f, z * f, s + i * 17); f *= 2.03; amp *= 0.5; }
  return a / (1 - Math.pow(0.5, oct));
}
const seedOf = (id) => { let h = 7; for (const ch of id) h = (h * 31 + ch.charCodeAt(0)) | 0; return Math.abs(h) % 9973; };

// ---- surfaces: colour at a point (x right, y down, z towards the viewer) on the sphere ----
// `oct` drops with sprite size, so small sprites stay cheap.
function surfaceFn(b) {
  const base = rgb(b.colour);
  const s = seedOf(b.id);
  const id = b.id;
  const bands = (palette, freq, warp, sharp = 1) => (x, y, z, oct) => {
    const t = fbm(x * 2.2, y * 2.2, z * 2.2, s, oct);
    const lat = y + (t - 0.5) * warp;
    const k = (Math.sin(lat * freq) * 0.5 + 0.5) ** sharp;
    const fine = Math.sin(lat * freq * 2.7 + t * 3) * 0.5 + 0.5;
    const c = mixC(palette[0], palette[1], k);
    return mixC(c, palette[2], fine * 0.25);
  };
  switch (id) {
    case "jupiter": {
      const f = bands([[214, 170, 120], [240, 222, 190], [160, 98, 62]], 15, 0.22, 1.3);
      return (x, y, z, oct) => {
        let c = f(x, y, z, oct);
        // the Great Red Spot, southern hemisphere
        const dx = (x - 0.28) / 0.2, dy = (y - 0.3) / 0.1;
        const d = dx * dx + dy * dy;
        if (z > 0 && d < 1.4) c = mixC(c, [196, 98, 66], smooth(1.4, 0.4, d) * 0.85);
        return c;
      };
    }
    case "saturn": return bands([[222, 196, 140], [244, 228, 186], [190, 160, 108]], 11, 0.1, 1.1);
    case "uranus": return bands([[160, 220, 228], [182, 234, 238], [140, 200, 214]], 6, 0.06, 1);
    case "neptune": {
      const f = bands([[56, 98, 212], [84, 132, 236], [40, 72, 170]], 8, 0.18, 1.2);
      return (x, y, z, oct) => {
        let c = f(x, y, z, oct);
        const dx = (x + 0.25) / 0.16, dy = (y - 0.18) / 0.09;
        const d = dx * dx + dy * dy;
        if (z > 0 && d < 1.2) c = mixC(c, [22, 36, 96], smooth(1.2, 0.3, d) * 0.8);
        return c;
      };
    }
    case "venus": return (x, y, z, oct) => {
      const t = fbm(x * 1.6 + y * 0.8, y * 3.2, z * 1.6, s, oct);
      return mixC([214, 180, 120], [250, 232, 190], smooth(0.3, 0.75, t));
    };
    case "earth": return (x, y, z, oct) => {
      const h = fbm(x * 1.8, y * 1.8, z * 1.8, s, oct);
      const land = smooth(0.58, 0.61, h);
      const green = smooth(0.7, 0.6, h + Math.abs(y) * 0.1);
      let c = mixC([28, 78, 168], [42, 110, 196], smooth(0.2, 0.5, h));
      c = mixC(c, mixC([170, 140, 92], [70, 124, 62], green), land);
      const cl = fbm(x * 3 + 7, y * 5, z * 3, s + 40, oct);
      c = mixC(c, [240, 246, 255], smooth(0.56, 0.72, cl) * 0.85);
      return mixC(c, [240, 248, 255], smooth(0.78, 0.9, Math.abs(y)));
    };
    case "mars": return (x, y, z, oct) => {
      const h = fbm(x * 2.2, y * 2.2, z * 2.2, s, oct);
      let c = mixC([150, 66, 38], [226, 124, 78], smooth(0.3, 0.7, h));
      return mixC(c, [246, 236, 226], smooth(0.84, 0.93, Math.abs(y)));
    };
    case "titan": return (x, y, z, oct) => {
      const t = fbm(x * 1.4, y * 4, z * 1.4, s, oct);
      return mixC([200, 136, 58], [232, 182, 96], t);
    };
    case "io": return (x, y, z, oct) => {
      const t = fbm(x * 4, y * 4, z * 4, s, oct);
      const c = mixC([214, 190, 70], [246, 230, 130], t);
      return mixC(c, [150, 70, 30], smooth(0.68, 0.74, t));
    };
    case "europa": return (x, y, z, oct) => {
      const t = fbm(x * 3, y * 3, z * 3, s, oct);
      const crack = Math.abs(Math.sin((x * 9 + y * 5 + t * 6) * 1.3)) < 0.08 ? 0.55 : 0;
      return mixC(mixC([214, 206, 188], [236, 230, 216], t), [150, 96, 70], crack);
    };
    case "enceladus": case "drill9": return (x, y, z, oct) => mixC([210, 228, 240], [246, 250, 255], fbm(x * 3, y * 3, z * 3, s, oct));
    default: {
      // rocky moons, dwarfs and Mercury: the body's colour with maria and craters
      const dark = base.map((v) => v * 0.62), light = base.map((v) => Math.min(255, v * 1.16));
      return (x, y, z, oct) => {
        const t = fbm(x * 2.6, y * 2.6, z * 2.6, s, oct);
        let c = mixC(dark, light, smooth(0.25, 0.75, t));
        const cr = noise3(x * 9, y * 9, z * 9, s + 90);
        if (cr > 0.82) c = mixC(c, dark, (cr - 0.82) * 3);
        return c;
      };
    }
  }
}

// ---- sprites ---------------------------------------------------------------------------
const surfaces = new Map(); // `${id}|${n}` -> canvas
const shades = new Map(); // n -> canvas
const fnCache = new Map();

function surfaceSprite(b, n) {
  const key = `${b.id}|${n}`;
  let c = surfaces.get(key);
  if (c) return c;
  let fn = fnCache.get(b.id);
  if (!fn) { fn = surfaceFn(b); fnCache.set(b.id, fn); }
  const oct = n <= 16 ? 2 : n <= 64 ? 3 : 4;
  c = canvasOf(n);
  const ctx = c.getContext("2d");
  const img = ctx.createImageData(n, n);
  const d = img.data, r = n / 2;
  // a fixed tilt so the bands are not perfectly straight
  const tilt = b.id === "uranus" ? 1.35 : 0.18;
  const ct = Math.cos(tilt), st = Math.sin(tilt);
  for (let py = 0; py < n; py++) {
    for (let px = 0; px < n; px++) {
      const x = (px + 0.5 - r) / r, y = (py + 0.5 - r) / r;
      const rr = x * x + y * y;
      if (rr > 1) continue;
      const z = Math.sqrt(1 - rr);
      const xr = x * ct - y * st, yr = x * st + y * ct;
      const col = fn(xr, yr, z, oct);
      const i = (py * n + px) * 4;
      // soft antialiased edge
      const edge = clamp((1 - Math.sqrt(rr)) * r * 1.5);
      d[i] = col[0]; d[i + 1] = col[1]; d[i + 2] = col[2]; d[i + 3] = 255 * edge;
    }
  }
  ctx.putImageData(img, 0, 0);
  surfaces.set(key, c);
  return c;
}

// Light comes from +x, a little towards the viewer so the disc is more than half lit.
function shadeSprite(n) {
  let c = shades.get(n);
  if (c) return c;
  c = canvasOf(n);
  const ctx = c.getContext("2d");
  const img = ctx.createImageData(n, n);
  const d = img.data, r = n / 2;
  const L = [0.86, -0.12, 0.5];
  const ll = Math.hypot(...L); L[0] /= ll; L[1] /= ll; L[2] /= ll;
  for (let py = 0; py < n; py++) {
    for (let px = 0; px < n; px++) {
      const x = (px + 0.5 - r) / r, y = (py + 0.5 - r) / r;
      const rr = x * x + y * y;
      if (rr > 1) continue;
      const z = Math.sqrt(1 - rr);
      const lit = x * L[0] + y * L[1] + z * L[2];
      const diffuse = smooth(-0.18, 0.55, lit);
      const limb = 0.72 + 0.28 * z;
      const dark = 1 - diffuse * limb;
      const i = (py * n + px) * 4;
      const edge = clamp((1 - Math.sqrt(rr)) * r * 1.5);
      d[i] = 2; d[i + 1] = 4; d[i + 2] = 12; d[i + 3] = 255 * clamp(dark * 0.94) * edge;
    }
  }
  ctx.putImageData(img, 0, 0);
  // a specular glint on the lit side
  const gx = r + L[0] * r * 0.45, gy = r + L[1] * r * 0.45;
  const gl = ctx.createRadialGradient(gx, gy, 0, gx, gy, r * 0.6);
  gl.addColorStop(0, "rgba(255,255,255,.16)"); gl.addColorStop(1, "rgba(255,255,255,0)");
  ctx.globalCompositeOperation = "source-atop";
  ctx.fillStyle = gl; ctx.fillRect(0, 0, n, n);
  shades.set(n, c);
  return c;
}

const ATMOS = {
  venus: "255,226,160", earth: "120,180,255", mars: "255,150,110", titan: "255,180,90",
  jupiter: "255,220,170", saturn: "255,230,180", uranus: "160,240,250", neptune: "110,150,255",
};

/**
 * Draw a world at (x, y), radius r CSS pixels, lit from the screen direction `sunAng`.
 * `dpr` picks the sprite size. Bodies under two pixels are drawn as a plain dot.
 */
export function drawWorld(g, b, x, y, r, sunAng, dpr = 1) {
  if (r < 1.6) {
    g.fillStyle = b.colour;
    g.beginPath(); g.arc(x, y, Math.max(0.8, r), 0, TAU); g.fill();
    return;
  }
  const need = r * 2 * dpr;
  const n = SIZES.find((s) => s >= need) || SIZES[SIZES.length - 1];
  const air = ATMOS[b.id];
  if (air && r >= 3) {
    // a soft halo, brighter towards the Sun
    const ox = Math.cos(sunAng) * r * 0.18, oy = Math.sin(sunAng) * r * 0.18;
    const halo = g.createRadialGradient(x + ox, y + oy, r * 0.9, x + ox, y + oy, r * 1.38);
    halo.addColorStop(0, `rgba(${air},.42)`); halo.addColorStop(1, `rgba(${air},0)`);
    g.fillStyle = halo; g.beginPath(); g.arc(x + ox, y + oy, r * 1.38, 0, TAU); g.fill();
  }
  g.drawImage(surfaceSprite(b, n), x - r, y - r, r * 2, r * 2);
  g.save();
  g.translate(x, y); g.rotate(sunAng);
  g.drawImage(shadeSprite(n), -r, -r, r * 2, r * 2);
  g.restore();
  if (air && r >= 4) {
    // a thin bright rim on the lit limb
    g.save();
    g.strokeStyle = `rgba(${air},.55)`; g.lineWidth = Math.max(0.8, r * 0.07);
    g.beginPath(); g.arc(x, y, r * 0.985, sunAng - 1.25, sunAng + 1.25); g.stroke();
    g.restore();
  }
}

// Saturn's and Uranus's rings: several bands with a gap, the far half drawn before the planet.
export function drawRingSystem(g, x, y, r, isUranus, backHalf) {
  g.save();
  g.translate(x, y);
  g.rotate(isUranus ? 1.38 : -0.35);
  const a0 = backHalf ? Math.PI : 0, a1 = backHalf ? TAU : Math.PI;
  const flat = isUranus ? 0.24 : 0.32;
  const bandsOf = isUranus
    ? [[1.55, 0.05, "170,225,240", 0.3], [1.75, 0.04, "190,235,245", 0.4]]
    : [[1.32, 0.16, "150,130,100", 0.28], [1.62, 0.3, "232,214,165", 0.62], [1.84, 0.03, "10,10,20", 0], [2.02, 0.22, "214,194,150", 0.5], [2.26, 0.06, "200,185,150", 0.28]];
  for (const [rad, wid, col, a] of bandsOf) {
    if (!a) continue;
    g.strokeStyle = `rgba(${col},${backHalf ? a * 0.75 : a})`;
    g.lineWidth = Math.max(0.6, r * wid);
    g.beginPath(); g.ellipse(0, 0, r * rad, r * rad * flat, 0, a0, a1); g.stroke();
  }
  g.restore();
}

// The Sun: a white-hot core, a warm corona and streamers. Everything but the core is drawn
// once per size into a sprite, which turns slowly; only the core pulses each frame.
const suns = new Map();
function sunSprite(n) {
  let c = suns.get(n);
  if (c) return c;
  c = canvasOf(n);
  const g = c.getContext("2d");
  const cx = n / 2, cy = n / 2, sunR = n / 10;
  const bloom = g.createRadialGradient(cx, cy, 0, cx, cy, sunR * 5);
  bloom.addColorStop(0, "rgba(255,200,110,.22)"); bloom.addColorStop(0.4, "rgba(255,150,60,.06)"); bloom.addColorStop(1, "rgba(255,140,40,0)");
  g.fillStyle = bloom; g.fillRect(0, 0, n, n);
  g.save();
  g.translate(cx, cy);
  g.globalCompositeOperation = "lighter";
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * TAU + (i % 3) * 0.07;
    const len = sunR * (1.9 + 0.7 * Math.sin(i * 2.3));
    const gr = g.createLinearGradient(0, 0, Math.cos(a) * len, Math.sin(a) * len);
    gr.addColorStop(0, "rgba(255,210,130,.28)"); gr.addColorStop(1, "rgba(255,160,70,0)");
    g.fillStyle = gr;
    const w = sunR * 0.22;
    g.beginPath();
    g.moveTo(Math.cos(a + Math.PI / 2) * w, Math.sin(a + Math.PI / 2) * w);
    g.lineTo(Math.cos(a) * len, Math.sin(a) * len);
    g.lineTo(Math.cos(a - Math.PI / 2) * w, Math.sin(a - Math.PI / 2) * w);
    g.closePath(); g.fill();
  }
  g.restore();
  const corona = g.createRadialGradient(cx, cy, 0, cx, cy, sunR * 2.1);
  corona.addColorStop(0, "rgba(255,250,225,1)");
  corona.addColorStop(0.2, "rgba(255,226,140,.95)");
  corona.addColorStop(0.42, "rgba(255,170,70,.35)");
  corona.addColorStop(1, "rgba(255,140,40,0)");
  g.fillStyle = corona; g.beginPath(); g.arc(cx, cy, sunR * 2.1, 0, TAU); g.fill();
  suns.set(n, c);
  return c;
}

export function drawSun(g, cx, cy, sunR, now, still, dpr = 1) {
  const t = still ? 0 : now / 1000;
  const need = sunR * 10 * Math.min(dpr, 1.5);
  const n = [128, 256, 512, 1024].find((x) => x >= need) || 1024;
  const size = sunR * 10;
  g.save();
  g.translate(cx, cy); g.rotate(t * 0.02);
  g.drawImage(sunSprite(n), -size / 2, -size / 2, size, size);
  g.restore();
  const pulse = still ? 1 : 1 + 0.03 * Math.sin(t * 1.7);
  g.fillStyle = "#fffbea"; g.beginPath(); g.arc(cx, cy, sunR * 0.44 * pulse, 0, TAU); g.fill();
}

// Faint clouds of gas behind the stars, drawn once at a quarter of the screen's size (they are
// all soft gradients) and stretched over it.
const NEBULAE = [
  [0.18, 0.28, 0.55, "60,90,190", 0.13], [0.82, 0.72, 0.6, "120,60,170", 0.1],
  [0.62, 0.12, 0.38, "40,150,190", 0.08], [0.3, 0.86, 0.42, "190,90,60", 0.06],
];
let nebula = null;
export function drawNebula(g, w, h, panX, panY) {
  const pad = 0.1;
  const W = Math.ceil(w * (1 + pad * 2) / 4), H = Math.ceil(h * (1 + pad * 2) / 4);
  if (!nebula || nebula.width !== W || nebula.height !== H) {
    nebula = canvasOf(1);
    nebula.width = W; nebula.height = H;
    const c = nebula.getContext("2d");
    const m = Math.max(W, H) / (1 + pad * 2);
    for (const [nx, ny, nr, col, a] of NEBULAE) {
      const x = (pad + nx) / (1 + pad * 2) * W, y = (pad + ny) / (1 + pad * 2) * H, r = nr * m;
      const gr = c.createRadialGradient(x, y, 0, x, y, r);
      gr.addColorStop(0, `rgba(${col},${a})`); gr.addColorStop(0.55, `rgba(${col},${a * 0.35})`); gr.addColorStop(1, `rgba(${col},0)`);
      c.fillStyle = gr; c.fillRect(0, 0, W, H);
    }
  }
  const ox = Math.max(-pad, Math.min(pad, panX * 0.02 / w)) * w, oy = Math.max(-pad, Math.min(pad, panY * 0.02 / h)) * h;
  g.drawImage(nebula, -w * pad + ox, -h * pad + oy, w * (1 + pad * 2), h * (1 + pad * 2));
}
