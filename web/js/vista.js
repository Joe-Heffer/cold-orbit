// The title screen's backdrop: Saturn seen from high above the ring plane, drawn in the
// browser. Presentation only; nothing here touches the engine.
//
// The planet, rings and moons are ray-cast once per size into an offscreen canvas (in slices,
// so the page stays responsive), then composited every frame over a starfield with slow drift,
// pointer parallax, twinkling and the odd pass of the Kittiwake below the menu. Under reduced motion the
// picture is still.
//
// Geometry: orthographic camera looking down -z, x right, y up. Saturn's pole leans towards
// the viewer by TILT, so we see the sunlit north face of the rings. Units of length are the
// equatorial radius R.

import { reducedMotion } from "./feel.js";
import { drawPrologueShip } from "./prologue_ship.js";

const TILT = 0.36; // ring opening angle (radians, about 21°)
const ROLL = -0.33; // the whole system turned on screen (radians)
const FLAT = 0.902; // polar radius / equatorial radius
const SUN = norm([-0.86, 0.36, 0.3]); // towards the Sun, camera space
const MAX_PIXELS = 3.2e6; // cap on the offscreen render

// OffscreenCanvas where there is one (older Safari has none).
const canvasOf = (w, h) => { if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(w, h); const c = document.createElement("canvas"); c.width = w; c.height = h; return c; };
function norm(v) { const l = Math.hypot(v[0], v[1], v[2]); return [v[0] / l, v[1] / l, v[2] / l]; }
const clamp = (x, a = 0, b = 1) => (x < a ? a : x > b ? b : x);
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };
const mix = (a, b, t) => a + (b - a) * t;

// A small seeded PRNG so the sky is the same on every visit.
function rng(seed) {
  let s = seed >>> 0;
  return () => { s = (s + 0x6d2b79f5) >>> 0; let t = s; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

// Value noise and fBm for cloud turbulence and the Milky Way.
const PERM = (() => { const r = rng(9), p = new Uint8Array(512), a = [...Array(256).keys()]; for (let i = 255; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } for (let i = 0; i < 512; i++) p[i] = a[i & 255]; return p; })();
function vnoise(x, y) {
  const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
  const h = (i, j) => PERM[(PERM[(xi + i) & 255] + yi + j) & 255] / 255;
  const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
  return mix(mix(h(0, 0), h(1, 0), u), mix(h(0, 1), h(1, 1), u), v);
}
function fbm(x, y, oct = 4) { let s = 0, a = 0.5, f = 1; for (let i = 0; i < oct; i++) { s += a * vnoise(x * f, y * f); f *= 2.03; a *= 0.5; } return s; }

// ---- rings ---------------------------------------------------------------------------------
// Normal optical depth and colour by radius (in R), after the main features: D, C, B, the
// Cassini Division, A with the Encke and Keeler gaps, and the narrow F ring.
const RING_IN = 1.11, RING_OUT = 2.34, RING_N = 4096;
function ringProfile(r) {
  const w = (a, b, e = 0.004) => smooth(a - e, a + e, r) * (1 - smooth(b - e, b + e, r));
  const fine = (k) => 0.5 + 0.5 * Math.sin(r * k + Math.sin(r * k * 0.37) * 2);
  let tau = 0, c = [0, 0, 0];
  const add = (t, col) => { tau += t; c = col; };
  if (r < 1.236) add(0.012 * w(1.11, 1.236, 0.01), [0.5, 0.46, 0.42]);
  else if (r < 1.527) add(w(1.239, 1.527) * (0.07 + 0.06 * fine(310) + 0.05 * smooth(1.45, 1.5, r)), [0.56, 0.5, 0.44]);
  else if (r < 1.951) {
    const inner = smooth(1.527, 1.68, r);
    add(w(1.527, 1.951) * (0.7 + 1.6 * inner + 0.5 * fine(240) + 0.35 * fine(530)), mix3([0.62, 0.52, 0.42], [0.88, 0.76, 0.6], inner));
  } else if (r < 2.027) add(w(1.951, 2.027, 0.003) * (0.04 + 0.05 * fine(900) * smooth(1.99, 2.02, r)), [0.5, 0.47, 0.44]);
  else if (r < 2.272) {
    const gap = (g, hw) => 1 - (1 - smooth(hw * 0.6, hw, Math.abs(r - g)));
    add(w(2.027, 2.269, 0.003) * (0.45 + 0.18 * fine(420) + 0.12 * smooth(2.03, 2.07, r) - 0.15 * smooth(2.2, 2.26, r)) * gap(2.214, 0.0045) * gap(2.2655, 0.0016), [0.74, 0.68, 0.6]);
  } else add(0.5 * (1 - smooth(0.0008, 0.0024, Math.abs(r - 2.326))), [0.9, 0.86, 0.8]);
  // Ringlets: brightness varies on many scales across the whole system.
  const alb = 0.62 + 0.3 * fbm(r * 90, 0.5, 4) + 0.12 * Math.sin(r * 700) * fbm(r * 40, 3.1, 2) + 0.08 * Math.sin(r * 1900);
  return [tau, c.map((v) => v * alb)];
}
function mix3(a, b, t) { return [mix(a[0], b[0], t), mix(a[1], b[1], t), mix(a[2], b[2], t)]; }

// Table of [opacity seen from the camera, r, g, b], box-filtered to roughly a pixel.
function ringTable(rPx, mu) {
  const raw = new Float32Array(RING_N * 4);
  for (let i = 0; i < RING_N; i++) {
    const r = RING_IN + (RING_OUT - RING_IN) * (i + 0.5) / RING_N;
    const [tau, c] = ringProfile(r);
    raw[i * 4] = 1 - Math.exp(-tau / mu);
    // Lit face brightness rises with optical depth; dusty C ring stays dim.
    const lum = 0.5 + 0.55 * (1 - Math.exp(-tau * 1.4));
    raw[i * 4 + 1] = c[0] * lum; raw[i * 4 + 2] = c[1] * lum; raw[i * 4 + 3] = c[2] * lum;
  }
  const span = Math.max(1, Math.round((RING_N / (RING_OUT - RING_IN)) * (0.6 / rPx)));
  const out = new Float32Array(RING_N * 4);
  for (let i = 0; i < RING_N; i++) {
    for (let k = 0; k < 4; k++) {
      let s = 0, n = 0;
      for (let j = -span; j <= span; j++) { const q = i + j; if (q >= 0 && q < RING_N) { s += raw[q * 4 + k]; n++; } }
      out[i * 4 + k] = s / n;
    }
  }
  return out;
}

// ---- the planet's banded clouds ------------------------------------------------------------
// Colour by planetographic latitude (degrees), north to south; the north pole shows the
// blue-grey hexagon.
const BANDS = [
  [90, [0.42, 0.52, 0.62]], [74, [0.5, 0.58, 0.64]], [66, [0.66, 0.66, 0.6]], [58, [0.78, 0.7, 0.54]],
  [50, [0.7, 0.58, 0.42]], [42, [0.86, 0.77, 0.58]], [34, [0.74, 0.6, 0.41]], [26, [0.9, 0.8, 0.6]],
  [18, [0.8, 0.66, 0.46]], [10, [0.96, 0.88, 0.7]], [0, [0.98, 0.9, 0.72]], [-10, [0.93, 0.83, 0.64]],
  [-18, [0.8, 0.66, 0.46]], [-30, [0.88, 0.78, 0.59]], [-42, [0.76, 0.64, 0.47]], [-60, [0.82, 0.74, 0.6]], [-90, [0.7, 0.66, 0.6]],
];
function bandColourInto(lat, out) {
  for (let i = 1; i < BANDS.length; i++) {
    if (lat >= BANDS[i][0]) {
      const [la, a] = BANDS[i - 1], [lb, b] = BANDS[i];
      const t = smooth(0, 1, (lat - lb) / (la - lb));
      out[0] = mix(b[0], a[0], t);
      out[1] = mix(b[1], a[1], t);
      out[2] = mix(b[2], a[2], t);
      return;
    }
  }
  const tail = BANDS[BANDS.length - 1][1];
  out[0] = tail[0];
  out[1] = tail[1];
  out[2] = tail[2];
}

// ---- scene ---------------------------------------------------------------------------------
function layout(w, h) {
  const wide = w / h > 1.15;
  const R = wide ? Math.min(h * 0.24, w * 0.135) : Math.min(w * 0.19, h * 0.15);
  return { cx: wide ? w * 0.74 : w * 0.52, cy: wide ? h * 0.52 : h * 0.74, R };
}

// Camera-to-planet axes: the pole P, Q in the equatorial plane facing us, X across.
const P = [0, Math.cos(TILT), Math.sin(TILT)];
const Q = [0, -Math.sin(TILT), Math.cos(TILT)];
const P1 = P[1], P2 = P[2];
const Q1 = Q[1], Q2 = Q[2];
const INV_FLAT = 1 / FLAT;
const INV_FLAT2 = INV_FLAT * INV_FLAT;
const HP_DY = -P2 * INV_FLAT;
const HP_DZ = -Q2;
const HP_A = HP_DY * HP_DY + HP_DZ * HP_DZ;
const HP_INV2A = 0.5 / HP_A;
const HP_INV4A = 0.25 / HP_A;
const HP_OY4 = 4 * P2 * INV_FLAT;
const HP_OZ4 = 4 * Q2;
const SUN0 = SUN[0], SUN1 = SUN[1], SUN2 = SUN[2];
const SUN_P = SUN1 * P1 + SUN2 * P2;
const SUN_D0 = SUN0;
const SUN_D1 = SUN_P * INV_FLAT;
const SUN_D2 = SUN1 * Q1 + SUN2 * Q2;
const SUN_DA = SUN_D0 * SUN_D0 + SUN_D1 * SUN_D1 + SUN_D2 * SUN_D2;
const SUN_INV2A = 0.5 / SUN_DA;
const SUN_INV4A = 0.25 / SUN_DA;
const PLANET_RGB = [0, 0, 0];
const BAND_RGB = [0, 0, 0];

// Closest-approach squared miss distance from camera origin ray against the oblate planet.
function planetMissRho2(x, y) {
  const o1 = y * P1 * INV_FLAT + HP_OY4;
  const o2 = y * Q1 + HP_OZ4;
  const oo = x * x + o1 * o1 + o2 * o2;
  const b = 2 * (o1 * HP_DY + o2 * HP_DZ);
  return oo - b * b * HP_INV4A;
}

// Does a ray from point (sx, sy, sz) in camera space towards the Sun hit the planet?
function blockedSun(sx, sy, sz) {
  const o0 = sx;
  const o1 = (sy * P1 + sz * P2) * INV_FLAT;
  const o2 = sy * Q1 + sz * Q2;
  const b = 2 * (o0 * SUN_D0 + o1 * SUN_D1 + o2 * SUN_D2);
  const c = o0 * o0 + o1 * o1 + o2 * o2 - 1;
  const disc = b * b - 4 * SUN_DA * c;
  if (disc < 0) return 0;
  const t = (-b + Math.sqrt(disc)) * SUN_INV2A;
  if (t <= 0) return 0;
  // Soft edge from how deep the ray passes.
  return smooth(0, 0.02, disc * SUN_INV4A);
}

function ringIdx(r) { return Math.min(RING_N - 1, Math.floor(((r - RING_IN) / (RING_OUT - RING_IN)) * RING_N)) * 4; }

// The colonised moons of Saturn: Titan in its orange haze, icy Enceladus with cryo-plumes,
// and industrialised Rhea, Dione and Mimas — placed so all five sit clearly in the sky.
const MOONS = [
  { name: "Titan", x: -1.97, y: 1.12, r: 0.095, col: [0.86, 0.62, 0.36], haze: 0.65, seed: 11, lights: 1.4, port: true },
  { name: "Enceladus", x: 0.45, y: 1.55, r: 0.044, col: [0.92, 0.96, 1.0], haze: 0.16, seed: 23, lights: 1.35, plumes: true },
  { name: "Rhea", x: -2.62, y: 0.48, r: 0.036, col: [0.8, 0.78, 0.76], haze: 0, seed: 37, lights: 1.25, driver: true },
  { name: "Dione", x: -3.45, y: -0.55, r: 0.03, col: [0.85, 0.88, 0.92], haze: 0, seed: 53, lights: 1.15 },
  { name: "Mimas", x: -1.75, y: -0.95, r: 0.025, col: [0.76, 0.75, 0.74], haze: 0, seed: 71, lights: 1.1 },
];

// Renders rows [y0, y1) of the body layer into img (RGBA, premultiplied later by canvas).
function renderRows(img, w, h, s, table, y0, y1) {
  const { cx, cy, R } = s;
  const cr = Math.cos(ROLL), sr = Math.sin(ROLL);
  const px = 1 / R; // one pixel in R
  const d = img.data;
  const ringMax = RING_OUT + 0.02;
  const hpMax = 1 + px;
  const hpMax2 = hpMax * hpMax;
  const invP2 = -P1 / P2;
  for (let j = y0; j < y1; j++) {
    const sy = -(j + 0.5 - cy) / R;
    for (let i = 0; i < w; i++) {
      // Screen to camera plane, undoing the roll.
      const sx = (i + 0.5 - cx) / R;
      const x = sx * cr + sy * sr, y = -sx * sr + sy * cr;
      let r = 0, g = 0, b = 0, a = 0;
      // Quick reject outside the ring ellipse and the planet.
      if (Math.abs(x) < ringMax && Math.abs(y) < ringMax) {
        // Rings: where the ray crosses the equatorial plane.
        const zr = y * invP2;
        const radQ = y * Q1 + zr * Q2;
        const rad = Math.sqrt(x * x + radQ * radQ);
        // Ray against the oblate planet in camera space.
        const o1 = y * P1 * INV_FLAT + HP_OY4;
        const o2 = y * Q1 + HP_OZ4;
        const oo = x * x + o1 * o1 + o2 * o2;
        const hpB = 2 * (o1 * HP_DY + o2 * HP_DZ);
        const hpRho2 = oo - hpB * hpB * HP_INV4A;
        let hasP = false, p0 = 0, p1 = 0, p2 = 0, pa = 0, pz = -1e9;
        if (hpRho2 < hpMax2) {
          const rho = Math.sqrt(Math.max(0, hpRho2));
          if (rho < hpMax) {
            pa = clamp((1 - rho) / px + 0.5);
            const disc = hpB * hpB - 4 * HP_A * (oo - 1);
            pz = disc < 0 ? 0 : 4 - (-hpB - Math.sqrt(disc)) * HP_INV2A;
            shadePlanetInto(x, y, pz, table, PLANET_RGB);
            p0 = PLANET_RGB[0]; p1 = PLANET_RGB[1]; p2 = PLANET_RGB[2];
            hasP = true;
          }
        }
        let hasR = false, rr0 = 0, rr1 = 0, rr2 = 0, ra = 0;
        if (rad >= RING_IN && rad < RING_OUT) {
          const k = ringIdx(rad);
          ra = table[k];
          if (ra > 0.002) {
            const lit = 1 - blockedSun(x, y, zr) * 0.97;
            // Forward-scattered planet light on the near rings is tiny; keep a whisper of ambience.
            const amb = 0.035;
            rr0 = table[k + 1] * (lit + amb);
            rr1 = table[k + 2] * (lit + amb);
            rr2 = table[k + 3] * (lit * 0.98 + amb);
            hasR = true;
          }
        }
        // Composite: background is transparent, then whichever is further, then nearer.
        if (hasP && zr > pz) {
          if (pa > 0) { r = p0 * pa; g = p1 * pa; b = p2 * pa; a = pa; }
          if (hasR && ra > 0) { const ia = 1 - ra; r = rr0 * ra + r * ia; g = rr1 * ra + g * ia; b = rr2 * ra + b * ia; a = ra + a * ia; }
        } else {
          if (hasR && ra > 0) { r = rr0 * ra; g = rr1 * ra; b = rr2 * ra; a = ra; }
          if (hasP && pa > 0) { const ia = 1 - pa; r = p0 * pa + r * ia; g = p1 * pa + g * ia; b = p2 * pa + b * ia; a = pa + a * ia; }
        }
      }
      // Moons, Titan's haze, and night-side colony settlements.
      for (let mi = 0; mi < MOONS.length; mi++) {
        const m = MOONS[mi];
        const dx = (x - m.x) / m.r, dy = (y - m.y) / m.r;
        const q = dx * dx + dy * dy;
        const halo = m.haze ? 1.28 : 1;
        if (q > halo * halo) continue;
        const e = Math.sqrt(q);
        const cov = clamp((1 - e) * m.r / px + 0.5);
        const nz = Math.sqrt(Math.max(0, 1 - q));
        const ndl = dx * SUN0 + dy * SUN1 + nz * SUN2;
        const surf = 0.84 + 0.32 * fbm(dx * 3.4 + m.seed, dy * 3.4 + m.seed * 0.7, 3);
        const lum = smooth(-0.15, 0.6, ndl) * (0.6 + 0.4 * nz) * surf;
        let mc0 = m.col[0] * lum, mc1 = m.col[1] * lum, mc2 = m.col[2] * lum;
        // Night-side settlements & industrial complexes glowing on the dark hemisphere.
        if (e < 0.98 && m.lights) {
          const dark = (1 - smooth(-0.08, 0.18, ndl)) * smooth(0.08, 0.4, nz);
          if (dark > 0.01) {
            const c1 = fbm(dx * 8.5 + m.seed * 1.3, dy * 8.5 - m.seed, 3);
            const c2 = fbm(dx * 22 + m.seed * 2.1, dy * 22 + m.seed * 0.4, 2);
            const hub = smooth(0.5, 0.72, c1) * smooth(0.38, 0.68, c2) * dark * m.lights;
            const spark = smooth(0.64, 0.82, c2) * smooth(0.4, 0.66, c1) * dark * m.lights;
            const city = hub * 1.15 + spark * 1.35;
            const cool = m.plumes ? 0.45 : 0.14;
            mc0 += city * (1.2 - cool * 0.4);
            mc1 += city * (0.85 + cool * 0.25);
            mc2 += city * (0.38 + cool * 0.88);
          }
        }
        let ma = cov;
        if (m.haze) {
          const rim = smooth(0.75, 1, e) * (1 - smooth(1, 1.28, e));
          const hz = rim * smooth(-0.6, 0.4, dx * SUN0 + dy * SUN1) * m.haze;
          mc0 += hz * (m.plumes ? 0.6 : 0.9);
          mc1 += hz * (m.plumes ? 0.86 : 0.55);
          mc2 += hz * (m.plumes ? 1.0 : 0.25);
          if (hz * 0.7 > ma) ma = hz * 0.7;
        }
        const ia = 1 - ma;
        r = mc0 * ma + r * ia; g = mc1 * ma + g * ia; b = mc2 * ma + b * ia; a = ma + a * ia;
      }
      const o = (j * w + i) * 4;
      // Store unpremultiplied with a gentle filmic shoulder.
      if (a > 0) {
        const inv = 1 / a;
        d[o] = 255 * tone(r * inv); d[o + 1] = 255 * tone(g * inv); d[o + 2] = 255 * tone(b * inv); d[o + 3] = 255 * a;
      }
    }
  }
}
const tone = (v) => (v < 0.82 ? Math.max(0, v) : 0.82 + 0.18 * (1 - Math.exp(-(v - 0.82) / 0.18)));

function shadePlanetInto(px, py, pz, table, out) {
  // Planet-frame coordinates and the ellipsoid normal.
  const X = px, Y = py * P1 + pz * P2, Z = py * Q1 + pz * Q2;
  const nx0 = X, ny0 = Y * INV_FLAT2, nz0 = Z;
  const nl = Math.hypot(nx0, ny0, nz0);
  const nx = nx0 / nl, ny = ny0 / nl, nz = nz0 / nl;
  const n0 = nx, n1 = ny * P1 + nz * Q1, n2 = ny * P2 + nz * Q2;
  // Planetographic latitude, with turbulent wobble along the bands.
  const lon = Math.atan2(X, Z);
  let lat = Math.asin(clamp(ny, -1, 1)) * 57.2958;
  lat += (fbm(lon * 3.1 + 7, lat * 0.22, 4) - 0.5) * 3.2 + Math.sin(lon * 5 + lat * 0.4) * 0.35;
  bandColourInto(lat, BAND_RGB);
  // Fine streaks within each band.
  const streak = 1 + 0.045 * Math.sin(lat * 2.3) + 0.03 * Math.sin(lat * 6.1 + fbm(lon * 9, lat * 0.6, 3) * 4) + (fbm(lon * 22, lat * 1.6, 3) - 0.5) * 0.06;
  const grey = (BAND_RGB[0] + BAND_RGB[1] + BAND_RGB[2]) / 3;
  let c0 = (grey + (BAND_RGB[0] - grey) * 1.3) * streak;
  let c1 = (grey + (BAND_RGB[1] - grey) * 1.3) * streak;
  let c2 = (grey + (BAND_RGB[2] - grey) * 1.3) * streak;
  // The north polar hexagon and its vortex.
  const colat = 90 - lat;
  if (colat < 16) {
    const ang = lon + 0.3;
    const seg = ((ang % (Math.PI / 3)) + Math.PI / 3) % (Math.PI / 3) - Math.PI / 6;
    const edge = 12.5 / Math.cos(seg) * 0.94;
    const tHex = (1 - smooth(edge - 0.8, edge + 0.4, colat)) * 0.5;
    c0 = mix(c0, 0.46, tHex); c1 = mix(c1, 0.54, tHex); c2 = mix(c2, 0.6, tHex);
    const rimF = 1 - 0.12 * (1 - smooth(0.3, 1.4, Math.abs(colat - edge)));
    c0 *= rimF; c1 *= rimF; c2 *= rimF;
    const tVort = (1 - smooth(0, 2.5, colat)) * 0.7;
    c0 = mix(c0, 0.3, tVort); c1 = mix(c1, 0.36, tVort); c2 = mix(c2, 0.42, tVort);
  }
  // Light: soft terminator, limb darkening, a warm twilight fringe.
  const mu = Math.max(0, n2);
  const ndl = n0 * SUN0 + n1 * SUN1 + n2 * SUN2;
  let lit = smooth(-0.06, 0.32, ndl) * (0.25 + 0.75 * Math.max(0, ndl)) ** 0.9 * (0.5 + 0.5 * mu ** 0.55);
  const twi = smooth(-0.07, 0.02, ndl) * (1 - smooth(0.02, 0.22, ndl));
  // Shadow of the rings on the clouds.
  if (SUN_P > 1e-3 && Y < 0) {
    const t = -Y / SUN_P;
    const qx = px + SUN0 * t, qy = py + SUN1 * t, qz = pz + SUN2 * t;
    const rad = Math.hypot(qx, qy * Q1 + qz * Q2);
    if (rad >= RING_IN && rad < RING_OUT) lit *= 1 - table[ringIdx(rad)] * 0.88;
  }
  // Ringshine warms the night side a little; a cool haze lifts the limb.
  const night = (1 - smooth(-0.2, 0.1, ndl)) * 0.035;
  const limb = (1 - mu) ** 3 * smooth(-0.1, 0.4, ndl) * 0.35;
  // Cloud-skimmer aerostat settlements & helium-3 harvester flares glowing softly through the
  // night-side upper atmosphere along the equatorial and temperate bands.
  let aeroR = 0, aeroG = 0, aeroB = 0;
  if (ndl < 0.16 && Math.abs(lat) < 56) {
    const dark = (1 - smooth(-0.08, 0.16, ndl)) * smooth(0.06, 0.34, mu);
    const belt = 1 - smooth(36, 56, Math.abs(lat));
    const cl = fbm(lon * 10 + 2.3, lat * 0.5 + 4.1, 3);
    const fine = fbm(lon * 34 + 9.1, lat * 1.7 - 1.7, 2);
    const glow = smooth(0.5, 0.72, cl) * smooth(0.52, 0.78, fine) * dark * belt * 1.85;
    if (glow > 0.002) {
      const cyan = smooth(0.66, 0.82, fbm(lon * 23 - 5, lat * 1.2, 2));
      aeroR = glow * (1.05 - cyan * 0.45);
      aeroG = glow * (0.76 + cyan * 0.25);
      aeroB = glow * (0.3 + cyan * 0.82);
    }
  }
  out[0] = c0 * lit + twi * 0.18 + night * 0.9 + limb * 0.55 + aeroR;
  out[1] = c1 * lit + twi * 0.08 + night * 0.75 + limb * 0.7 + aeroG;
  out[2] = c2 * lit + twi * 0.03 + night * 0.6 + limb * 0.9 + aeroB;
}

// ---- background: deep space, the Milky Way, a far Sun's glare ------------------------------
function renderSky(ctx, w, h) {
  const g = ctx.createLinearGradient(0, 0, w, h);
  g.addColorStop(0, "#070a16"); g.addColorStop(0.55, "#03050c"); g.addColorStop(1, "#02030a");
  ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
  // Milky Way: a faint diagonal band of noise, rendered small and scaled up.
  const sw = Math.ceil(w / 6), sh = Math.ceil(h / 6);
  const off = canvasOf(sw, sh), oc = off.getContext("2d"), im = oc.createImageData(sw, sh);
  for (let j = 0; j < sh; j++) for (let i = 0; i < sw; i++) {
    const u = i / sw, v = j / sh;
    const dist = Math.abs((v - 0.95) + (u * 0.75)) ; // distance from the band's axis
    const band = Math.exp(-((dist - 0.42) ** 2) / 0.02);
    const n = fbm(u * 6, v * 6, 5), dust = fbm(u * 14 + 3, v * 14, 4);
    const k = band * smooth(0.35, 0.8, n) * (1 - 0.7 * smooth(0.5, 0.75, dust));
    const o = (j * sw + i) * 4;
    im.data[o] = 120 * k; im.data[o + 1] = 130 * k; im.data[o + 2] = 170 * k; im.data[o + 3] = 255 * Math.min(1, k * 0.55);
  }
  oc.putImageData(im, 0, 0);
  ctx.save(); ctx.globalCompositeOperation = "lighter"; ctx.imageSmoothingQuality = "high"; ctx.drawImage(off, 0, 0, w, h); ctx.restore();
}

const STAR_STYLES = ["rgb(255,210,170)", "rgb(180,205,255)", "rgb(235,240,255)"];
function makeStars(n) {
  const r = rng(42);
  const buckets = STAR_STYLES.map((style) => ({ style, list: [] }));
  for (let i = 0; i < n; i++) {
    const m = r() ** 3; // mostly faint
    const t = r();
    const bi = t < 0.12 ? 0 : t < 0.22 ? 1 : 2;
    buckets[bi].list.push({ x: r(), y: r(), m, ph: r() * 6.28, sp: 0.4 + r() * 1.6, depth: 0.3 + r() * 0.7 });
  }
  return buckets;
}

// ---- colonised Saturn & moons: stations, ring-mining rigs, cryo-plumes, shipping lanes -----
const CR = Math.cos(ROLL), SR = Math.sin(ROLL);
const SIN_TILT = Math.sin(TILT), COS_TILT = Math.cos(TILT);
const TAU = Math.PI * 2;
let glowSprites = null;

function makeGlowSprite(c0, c1) {
  const sz = 64, half = sz * 0.5;
  const c = canvasOf(sz, sz);
  const g = c.getContext("2d");
  const grad = g.createRadialGradient(half, half, 0, half, half, half);
  grad.addColorStop(0, c0);
  grad.addColorStop(1, c1);
  g.fillStyle = grad;
  g.fillRect(0, 0, sz, sz);
  return c;
}

function getGlowSprites() {
  if (!glowSprites) {
    glowSprites = {
      rigAmber: makeGlowSprite("rgba(255, 205, 128, 0.58)", "rgba(0,0,0,0)"),
      rigCyan: makeGlowSprite("rgba(130, 228, 255, 0.55)", "rgba(0,0,0,0)"),
      stationAmber: makeGlowSprite("rgba(255, 204, 120, 0.42)", "rgba(255, 180, 90, 0)"),
    };
  }
  return glowSprites;
}

function toScreen(x, y, s, bx, by) {
  const sx = x * CR - y * SR;
  const sy = x * SR + y * CR;
  return [bx + s.cx + sx * s.R, by + s.cy - sy * s.R];
}
function eqPoint(rad, theta) {
  const x = rad * Math.cos(theta);
  const zEq = rad * Math.sin(theta);
  return { x, y: -zEq * SIN_TILT, z: zEq * COS_TILT };
}
function behindSaturn(pt) {
  return pt.z < 0 && planetMissRho2(pt.x, pt.y) < 0.990025;
}

function makeSystemActivity() {
  const r = rng(107);
  // 1. Low-Saturnian equatorial relay / skyhook necklace.
  const relays = [];
  for (let i = 0; i < 24; i++) {
    relays.push({
      rad: 1.075 + (i % 2) * 0.018,
      th0: (i / 24) * TAU + r() * 0.08,
      omega: 0.022,
      ph: r() * TAU,
      cyan: i % 3 === 0,
    });
  }
  // 2. Ring Miners' Union platforms & ice-harvester rigs along the B, Cassini, A and F rings.
  const ringZones = [
    [1.58, 1.92], [1.96, 2.02], [2.05, 2.25], [2.31, 2.34],
  ];
  const rigs = [];
  for (let i = 0; i < 32; i++) {
    const [a, b] = ringZones[i % ringZones.length];
    const rad = mix(a, b, r());
    rigs.push({
      rad,
      th0: r() * TAU,
      omega: 0.014 / Math.pow(rad, 1.5),
      ph: r() * TAU,
      size: 0.75 + r() * 0.85,
      cutter: r() < 0.34,
      cyan: r() < 0.3,
    });
  }
  // 3. Working orbital vessels: ice-tugs, ore-haulers and couriers circling the rings.
  const orbiters = [];
  for (let i = 0; i < 26; i++) {
    const rad = 1.26 + r() * 1.48;
    const dir = r() < 0.85 ? 1 : -1;
    orbiters.push({
      rad,
      th0: r() * TAU,
      omega: dir * (0.042 + r() * 0.036) / Math.pow(rad, 1.15),
      ph: r() * TAU,
      cyan: r() < 0.62,
      len: 0.04 + r() * 0.045,
      bright: 0.55 + r() * 0.45,
    });
  }
  // 4. Inter-moon shipping lanes connecting the rings and colonised moons.
  const anchors = [
    [MOONS[0].x, MOONS[0].y], // Titan
    [MOONS[1].x, MOONS[1].y], // Enceladus
    [MOONS[2].x, MOONS[2].y], // Rhea
    [MOONS[3].x, MOONS[3].y], // Dione
    [MOONS[4].x, MOONS[4].y], // Mimas
    [1.85, -0.58],            // outer A-ring depot
    [-1.78, -0.44],           // F-ring depot
  ];
  const pairs = [
    [0, 6], [6, 0], [0, 2], [2, 0], [1, 5], [5, 1], [3, 5], [5, 3],
    [4, 6], [4, 1], [0, 4], [2, 6], [3, 1], [5, 6],
  ];
  const lanes = pairs.map(([ia, ib], idx) => {
    const a = anchors[ia], b = anchors[ib];
    const mx = (a[0] + b[0]) * 0.5, my = (a[1] + b[1]) * 0.5;
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const bend = (idx % 2 === 0 ? 1 : -1) * (0.14 + r() * 0.16);
    return {
      a, b,
      c: [mx - dy * bend, my + dx * bend],
      dur: 28 + r() * 26,
      ph: r(),
      cyan: r() < 0.68,
      bright: 0.55 + r() * 0.45,
    };
  });
  return { relays, rigs, orbiters, lanes };
}

function drawMiniStation(ctx, x, y, dpr, t, kind, ph) {
  ctx.save();
  ctx.translate(x, y);
  const s = dpr;
  if (kind === "wheel") {
    // Rotating habitat wheel + central docking spire (Titan Highport).
    ctx.rotate(-0.35);
    ctx.strokeStyle = "rgba(185, 215, 240, 0.72)";
    ctx.lineWidth = 1.2 * s;
    ctx.beginPath();
    ctx.ellipse(0, 0, 6.2 * s, 2.6 * s, 0, 0, TAU);
    ctx.stroke();
    ctx.strokeStyle = "rgba(215, 232, 248, 0.55)";
    ctx.lineWidth = 0.8 * s;
    ctx.beginPath();
    ctx.moveTo(0, -5.2 * s); ctx.lineTo(0, 5.2 * s);
    ctx.stroke();
    // Warm lit ring windows.
    ctx.fillStyle = "rgba(255, 212, 138, 0.9)";
    for (let i = 0; i < 6; i++) {
      const a = t * 0.65 + (i * TAU) / 6;
      ctx.fillRect(Math.cos(a) * 6.0 * s - 0.6 * s, Math.sin(a) * 2.5 * s - 0.6 * s, 1.2 * s, 1.2 * s);
    }
    if ((t * 1.2 + ph) % 1 < 0.18) {
      ctx.fillStyle = "#7fe3ff";
      ctx.fillRect(-0.8 * s, -6.0 * s, 1.6 * s, 1.6 * s);
    }
  } else {
    // Industrial truss & refinery hub (Ring Miners' Union).
    ctx.rotate(0.28);
    ctx.strokeStyle = "rgba(180, 205, 230, 0.62)";
    ctx.lineWidth = 1.0 * s;
    ctx.beginPath();
    ctx.moveTo(-7 * s, 0); ctx.lineTo(7 * s, 0);
    ctx.moveTo(-3 * s, -3 * s); ctx.lineTo(-3 * s, 3 * s);
    ctx.moveTo(3 * s, -2.5 * s); ctx.lineTo(3 * s, 2.5 * s);
    ctx.stroke();
    // Glowing amber docking & refinery bays with a soft work-light halo.
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    const hr = 11 * s;
    ctx.drawImage(getGlowSprites().stationAmber, -hr, -hr, hr * 2, hr * 2);
    ctx.restore();
    ctx.fillStyle = "rgba(255, 210, 128, 0.96)";
    ctx.fillRect(-4.2 * s, -1.3 * s, 2.4 * s, 2.6 * s);
    ctx.fillRect(1.8 * s, -1.1 * s, 2.2 * s, 2.2 * s);
    if ((t * 1.4 + ph) % 1 < 0.16) {
      ctx.fillStyle = "#ff6b6b";
      ctx.fillRect(6.4 * s, -0.9 * s, 1.6 * s, 1.6 * s);
    }
  }
  ctx.restore();
}

function drawSystemActivity(ctx, act, s, bx, by, dpr, t, fade) {
  const glows = getGlowSprites();
  ctx.save();
  ctx.globalAlpha = fade;

  // 1. Low-Saturnian equatorial orbital relay buoys.
  for (const b of act.relays) {
    const pt = eqPoint(b.rad, b.th0 + b.omega * t);
    if (behindSaturn(pt)) continue;
    const [sx, sy] = toScreen(pt.x, pt.y, s, bx, by);
    const pulse = 0.55 + 0.45 * Math.sin(t * 1.8 + b.ph);
    ctx.fillStyle = b.cyan
      ? `rgba(128, 228, 255, ${0.52 * pulse})`
      : `rgba(255, 206, 132, ${0.58 * pulse})`;
    const sz = 1.15 * dpr;
    ctx.fillRect(sx - sz * 0.5, sy - sz * 0.5, sz, sz);
  }

  // 2. Ring Miners' Union rigs & ice-harvester platforms.
  for (const rig of act.rigs) {
    const pt = eqPoint(rig.rad, rig.th0 + rig.omega * t);
    if (behindSaturn(pt)) continue;
    const [sx, sy] = toScreen(pt.x, pt.y, s, bx, by);
    const rSz = rig.size * dpr;
    // Soft sodium-amber work halo.
    ctx.globalCompositeOperation = "lighter";
    const rad = 5.5 * rSz;
    ctx.drawImage(rig.cyan ? glows.rigCyan : glows.rigAmber, sx - rad, sy - rad, rad * 2, rad * 2);
    // Occasional brief ice-cutter laser glint.
    if (rig.cutter && (t * 0.45 + rig.ph) % 1 < 0.08) {
      ctx.strokeStyle = "rgba(170, 242, 255, 0.75)";
      ctx.lineWidth = 0.8 * dpr;
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.lineTo(sx + Math.cos(rig.ph) * 6 * dpr, sy + Math.sin(rig.ph) * 4 * dpr);
      ctx.stroke();
    }
    ctx.globalCompositeOperation = "source-over";
    // Crisp rig core + blinking nav strobe.
    ctx.fillStyle = rig.cyan ? "rgba(195, 244, 255, 0.9)" : "rgba(255, 228, 175, 0.92)";
    ctx.fillRect(sx - 0.8 * rSz, sy - 0.8 * rSz, 1.6 * rSz, 1.6 * rSz);
    if ((t * 1.1 + rig.ph) % 1 < 0.12) {
      ctx.fillStyle = "rgba(255, 95, 95, 0.92)";
      ctx.fillRect(sx + 1.1 * rSz, sy - 1.1 * rSz, 1.1 * dpr, 1.1 * dpr);
    }
  }

  // 3. Major orbital stations (Cassini Ring Refinery, F-Ring Depot, Titan Highport).
  const cassini = eqPoint(2.01, 0.72 + t * 0.005);
  if (!behindSaturn(cassini)) {
    const [cx, cy] = toScreen(cassini.x, cassini.y, s, bx, by);
    drawMiniStation(ctx, cx, cy, dpr, t, "refinery", 0.2);
  }
  const fDepot = eqPoint(2.34, 2.38 + t * 0.004);
  if (!behindSaturn(fDepot)) {
    const [fx, fy] = toScreen(fDepot.x, fDepot.y, s, bx, by);
    drawMiniStation(ctx, fx, fy, dpr, t, "refinery", 0.7);
  }

  // Titan Highport + tiny orbiting shuttles around Titan.
  {
    const titan = MOONS[0];
    const [tx, ty] = toScreen(titan.x, titan.y, s, bx, by);
    const orbitR = titan.r * s.R * 1.62;
    const pa = 0.55 + t * 0.08;
    const px = tx + Math.cos(pa) * orbitR;
    const py = ty + Math.sin(pa) * orbitR * 0.45;
    drawMiniStation(ctx, px, py, dpr, t, "wheel", 0.4);
    for (let i = 0; i < 4; i++) {
      const a = t * (0.28 + i * 0.07) + i * 1.7;
      const sx = tx + Math.cos(a) * orbitR * (0.88 + i * 0.1);
      const sy = ty + Math.sin(a) * orbitR * 0.42;
      ctx.fillStyle = i % 2 === 0 ? "rgba(145, 232, 255, 0.75)" : "rgba(255, 215, 145, 0.78)";
      ctx.fillRect(sx, sy, 1.3 * dpr, 1.3 * dpr);
    }
  }

  // Enceladus cryo-plumes & plume-harvester station.
  {
    const enc = MOONS[1];
    const [ex, ey] = toScreen(enc.x, enc.y, s, bx, by);
    const er = enc.r * s.R;
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    for (let i = 0; i < 3; i++) {
      const ang = 1.75 + (i - 1) * 0.24;
      const len = er * (1.8 + 0.35 * Math.sin(t * 1.2 + i * 2.1));
      const x1 = ex + Math.cos(ang) * er * 0.85;
      const y1 = ey + Math.sin(ang) * er * 0.85;
      const x2 = ex + Math.cos(ang) * (er + len);
      const y2 = ey + Math.sin(ang) * (er + len);
      const pg = ctx.createLinearGradient(x1, y1, x2, y2);
      pg.addColorStop(0, "rgba(185, 232, 255, 0.45)");
      pg.addColorStop(1, "rgba(140, 210, 255, 0)");
      ctx.strokeStyle = pg;
      ctx.lineWidth = (2.2 - i * 0.25) * dpr;
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    }
    ctx.restore();
    // Plume harvester platform hovering at the plume tips.
    drawMiniStation(ctx, ex - er * 0.42, ey + er * 1.95, dpr * 0.78, t, "refinery", 0.55);
  }

  // Rhea mass-driver launch pulse (periodic tangential cyan rail-launch spark).
  {
    const rhea = MOONS[2];
    const u = (t * 0.16) % 1;
    if (u < 0.22) {
      const k = u / 0.22;
      const [rx, ry] = toScreen(rhea.x, rhea.y, s, bx, by);
      const dist = (rhea.r + k * 0.38) * s.R;
      const ang = -0.32;
      const lx = rx + Math.cos(ang) * dist;
      const ly = ry + Math.sin(ang) * dist;
      const lx0 = rx + Math.cos(ang) * Math.max(rhea.r * s.R, dist - 14 * dpr);
      const ly0 = ry + Math.sin(ang) * Math.max(rhea.r * s.R, dist - 14 * dpr);
      ctx.save();
      ctx.globalCompositeOperation = "lighter";
      ctx.strokeStyle = `rgba(145, 235, 255, ${(1 - k) * 0.78})`;
      ctx.lineWidth = 1.2 * dpr;
      ctx.beginPath();
      ctx.moveTo(lx0, ly0);
      ctx.lineTo(lx, ly);
      ctx.stroke();
      ctx.restore();
    }
  }

  // 4. Orbital ring traffic (ice-tugs & couriers with delicate fading wakes).
  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  ctx.lineWidth = 1.15 * dpr;
  for (const v of act.orbiters) {
    const th = v.th0 + v.omega * t;
    const pt = eqPoint(v.rad, th);
    if (behindSaturn(pt)) continue;
    const back = eqPoint(v.rad, th - Math.sign(v.omega) * v.len);
    const [x1, y1] = toScreen(pt.x, pt.y, s, bx, by);
    const [x0, y0] = toScreen(back.x, back.y, s, bx, by);
    const mx = (x1 + x0) * 0.5, my = (y1 + y0) * 0.5;
    const baseA = fade * 0.78 * v.bright;
    ctx.strokeStyle = v.cyan ? "rgb(115, 220, 255)" : "rgb(255, 200, 125)";
    ctx.globalAlpha = baseA * 0.75;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(mx, my);
    ctx.stroke();
    ctx.globalAlpha = baseA * 0.25;
    ctx.beginPath();
    ctx.moveTo(mx, my);
    ctx.lineTo(x0, y0);
    ctx.stroke();
    ctx.fillStyle = "rgb(240, 250, 255)";
    ctx.globalAlpha = fade * 0.88 * v.bright;
    ctx.fillRect(x1 - 0.7 * dpr, y1 - 0.7 * dpr, 1.4 * dpr, 1.4 * dpr);
  }

  // 5. Inter-moon shipping lane traffic.
  ctx.lineWidth = 1.05 * dpr;
  for (const ln of act.lanes) {
    const u = (t / ln.dur + ln.ph) % 1;
    const u0 = Math.max(0, u - 0.025);
    const iu = 1 - u, iu0 = 1 - u0;
    const p1x = iu * iu * ln.a[0] + 2 * iu * u * ln.c[0] + u * u * ln.b[0];
    const p1y = iu * iu * ln.a[1] + 2 * iu * u * ln.c[1] + u * u * ln.b[1];
    const p0x = iu0 * iu0 * ln.a[0] + 2 * iu0 * u0 * ln.c[0] + u0 * u0 * ln.b[0];
    const p0y = iu0 * iu0 * ln.a[1] + 2 * iu0 * u0 * ln.c[1] + u0 * u0 * ln.b[1];
    // Fade smoothly near departure/arrival at moon/depot ports.
    const edge = smooth(0, 0.08, u) * (1 - smooth(0.92, 1, u));
    if (edge <= 0.01) continue;
    const [x1, y1] = toScreen(p1x, p1y, s, bx, by);
    const [x0, y0] = toScreen(p0x, p0y, s, bx, by);
    const mx = (x1 + x0) * 0.5, my = (y1 + y0) * 0.5;
    const baseA = fade * 0.72 * ln.bright * edge;
    ctx.strokeStyle = ln.cyan ? "rgb(125, 224, 255)" : "rgb(255, 206, 136)";
    ctx.globalAlpha = baseA * 0.75;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(mx, my);
    ctx.stroke();
    ctx.globalAlpha = baseA * 0.25;
    ctx.beginPath();
    ctx.moveTo(mx, my);
    ctx.lineTo(x0, y0);
    ctx.stroke();
    ctx.fillStyle = "rgb(245, 252, 255)";
    ctx.globalAlpha = fade * 0.82 * ln.bright * edge;
    ctx.fillRect(x1 - 0.65 * dpr, y1 - 0.65 * dpr, 1.3 * dpr, 1.3 * dpr);
  }
  ctx.restore();
  ctx.restore();
}

// The Kittiwake: a small freighter with a blue drive plume and a blinking beacon.
function drawShip(ctx, x, y, s, t, angle) {
  ctx.save(); ctx.translate(x, y); ctx.rotate(angle); ctx.scale(s, s);
  const plume = ctx.createLinearGradient(-6, 0, -46, 0);
  plume.addColorStop(0, "rgba(150,220,255,.9)"); plume.addColorStop(0.3, "rgba(79,195,247,.35)"); plume.addColorStop(1, "rgba(79,195,247,0)");
  ctx.fillStyle = plume; ctx.beginPath(); ctx.moveTo(-6, -1.6); ctx.lineTo(-46 - Math.sin(t * 13) * 2, 0); ctx.lineTo(-6, 1.6); ctx.fill();
  ctx.fillStyle = "#0b0e16"; ctx.strokeStyle = "rgba(255,214,150,.55)"; ctx.lineWidth = 0.5;
  ctx.beginPath(); ctx.moveTo(12, 0); ctx.lineTo(7, -2); ctx.lineTo(-2, -2.4); ctx.lineTo(-4, -4.2); ctx.lineTo(-7, -4.2); ctx.lineTo(-7, 4.2); ctx.lineTo(-4, 4.2); ctx.lineTo(-2, 2.4); ctx.lineTo(7, 2); ctx.closePath();
  ctx.fill(); ctx.stroke();
  ctx.fillStyle = "rgba(255,220,160,.8)"; ctx.fillRect(2, -0.6, 3, 1.2);
  if ((t * 1.3) % 1 < 0.12) { ctx.fillStyle = "#ff5a5a"; ctx.shadowColor = "#ff5a5a"; ctx.shadowBlur = 6; ctx.fillRect(-6.5, -4.6, 1.3, 1.3); }
  ctx.restore();
}

// ---- driver --------------------------------------------------------------------------------
export function initVista(canvas) {
  const ctx = canvas.getContext("2d");
  const stars = makeStars(900);
  const activity = makeSystemActivity();
  let W = 0, H = 0, dpr = 1, sky = null, body = null, glow = null, sunGlare = null, scene = null, job = 0, running = false, raf = 0, needsSize = false;
  let mx = 0, my = 0, px = 0, py = 0, shipT = 6; // pointer and parallax; seconds to the next pass
  let ship = null, last = 0, built = 0, buildMs = 0;
  let prologue = false, hero = null;

  function makeHeroPass(passIdx = 0) {
    // Wide cinematic sweep across the upper-middle sky, well clear of the prologue captions.
    const y0 = passIdx % 2 === 0 ? 0.36 : 0.25;
    const dy = passIdx % 2 === 0 ? -0.11 : 0.08;
    return {
      t: passIdx === 0 ? 5.5 : 0, // already gliding into view when the prologue opens
      dur: 46,
      y0, dy,
      scaleMul: passIdx % 2 === 0 ? 1.08 : 0.88,
      pass: passIdx,
    };
  }

  function size() {
    needsSize = false;
    const w = canvas.clientWidth || innerWidth, h = canvas.clientHeight || innerHeight;
    dpr = Math.min(devicePixelRatio || 1, 2, Math.sqrt(MAX_PIXELS / (w * h)));
    W = Math.round(w * dpr); H = Math.round(h * dpr);
    canvas.width = W; canvas.height = H;
    sunGlare = ctx.createRadialGradient(-W * 0.05, -H * 0.1, 0, -W * 0.05, -H * 0.1, Math.max(W, H) * 0.7);
    sunGlare.addColorStop(0, "rgba(255,240,215,.16)");
    sunGlare.addColorStop(0.25, "rgba(255,214,160,.05)");
    sunGlare.addColorStop(1, "rgba(255,214,160,0)");
    build();
  }

  // Builds sky and body layers a slice at a time so the page keeps answering.
  function build() {
    const id = ++job;
    const margin = 1.04; // drawn a little larger so the drift never shows an edge
    const bw = Math.round(W * margin), bh = Math.round(H * margin);
    const skyC = canvasOf(bw, bh); renderSky(skyC.getContext("2d"), bw, bh);
    const s = layout(bw, bh);
    scene = s;
    const table = ringTable(s.R, Math.sin(TILT));
    const bodyC = canvasOf(bw, bh), bctx = bodyC.getContext("2d");
    const img = bctx.createImageData(bw, bh);
    let row = 0;
    sky = skyC;
    const began = performance.now();
    const step = () => {
      if (id !== job) return;
      const t0 = performance.now();
      while (row < bh && performance.now() - t0 < 12) { const n = Math.min(bh, row + 8); renderRows(img, bw, bh, s, table, row, n); row = n; }
      if (row < bh) { setTimeout(step, 0); return; }
      bctx.putImageData(img, 0, 0);
      // A soft bloom: the body shrunk and blown back up, added on top.
      const gw = Math.max(1, Math.round(bw / 24)), gh = Math.max(1, Math.round(bh / 24));
      const small = canvasOf(gw, gh), sc = small.getContext("2d");
      sc.imageSmoothingQuality = "high"; sc.drawImage(bodyC, 0, 0, gw, gh);
      glow = small;
      body = bodyC; built = performance.now(); buildMs = built - began;
      if (!running) paint(performance.now());
    };
    step();
  }

  function paint(now) {
    const t = now / 1000;
    const dt = last ? Math.min(0.1, t - last) : 0; last = t;
    const still = reducedMotion();
    ctx.clearRect(0, 0, W, H);
    if (!sky) return;
    px += (mx - px) * Math.min(1, dt * 2); py += (my - py) * Math.min(1, dt * 2);
    const drift = still ? 0 : Math.sin(t * 0.05);
    const bw = sky.width, bh = sky.height, ox = (W - bw) / 2, oy = (H - bh) / 2;
    const par = still ? 0 : 1;
    ctx.drawImage(sky, ox - px * 4 * par + drift * 6 * dpr, oy - py * 3 * par);
    // Stars, hidden behind the planet by drawing the body over them.
    for (let bi = 0; bi < stars.length; bi++) {
      const bucket = stars[bi];
      ctx.fillStyle = bucket.style;
      const list = bucket.list;
      for (let si = 0; si < list.length; si++) {
        const st = list[si];
        const tw = still ? 1 : 0.75 + 0.25 * Math.sin(t * st.sp + st.ph);
        const a = (0.2 + 0.8 * st.m) * tw;
        const x = ((st.x * bw + ox - px * 8 * st.depth * par + drift * 10 * dpr * st.depth) % W + W) % W;
        const y = st.y * bh + oy - py * 6 * st.depth * par;
        const sz = (st.m > 0.6 ? 1.6 : st.m > 0.25 ? 1.1 : 0.8) * dpr;
        ctx.globalAlpha = a;
        ctx.fillRect(x, y, sz, sz);
        if (st.m > 0.82) {
          ctx.globalAlpha = a * 0.25;
          ctx.fillRect(x - 2 * dpr, y + sz / 2 - 0.5 * dpr, 4 * dpr + sz, dpr);
          ctx.fillRect(x + sz / 2 - 0.5 * dpr, y - 2 * dpr, dpr, 4 * dpr + sz);
        }
      }
    }
    ctx.globalAlpha = 1;
    if (body) {
      const fade = clamp((now - built) / 1600);
      ctx.save(); ctx.globalAlpha = fade;
      const bx = ox - px * 14 * par + drift * 14 * dpr, by = oy - py * 10 * par + Math.cos(t * 0.04) * 4 * dpr * par;
      ctx.drawImage(body, bx, by);
      ctx.globalCompositeOperation = "lighter"; ctx.globalAlpha = fade * 0.22; ctx.imageSmoothingQuality = "high";
      ctx.drawImage(glow, bx, by, bw, bh);
      ctx.restore();
      if (scene) drawSystemActivity(ctx, activity, scene, bx, by, dpr, still ? 0 : t, fade);
    }
    // On the prologue screen, a large futuristic vessel glides majestically across the sky.
    if (prologue) {
      if (!hero) hero = makeHeroPass(0);
      const u = still ? 0.42 : hero.t / hero.dur;
      if (!still && running) hero.t += dt;
      if (u <= 1.05) {
        const hx = mix(-0.14, 1.16, u) * W - px * 34 * par;
        const bob = still ? 0 : Math.sin(t * 0.45) * 4 * dpr;
        const hy = (hero.y0 + hero.dy * u) * H + bob - py * 24 * par;
        const ang = Math.atan2(hero.dy * H, 1.3 * W) + (still ? 0 : Math.cos(t * 0.45) * 0.012);
        const edgeFade = smooth(-0.02, 0.06, u) * (1 - smooth(0.94, 1.04, u));
        const baseScale = Math.max(0.75, Math.min(1.42, (W / dpr) / 1140));
        drawPrologueShip(ctx, hx, hy, baseScale * hero.scaleMul * dpr, still ? 2.4 : t, ang, { alpha: edgeFade });
      } else if (!still && running && hero.t > hero.dur + 3.5) {
        hero = makeHeroPass(hero.pass + 1);
      }
    }
    // The Kittiwake crosses now and then, low and close (outside the prologue hero pass).
    if (!still && running && !prologue) {
      shipT -= dt;
      if (!ship && shipT <= 0) ship = { t: 0, y: 0.84 + Math.random() * 0.06, dur: 34 + Math.random() * 10, s: (1.1 + Math.random() * 0.5) * dpr };
      if (ship) {
        ship.t += dt;
        const u = ship.t / ship.dur;
        const x = mix(-0.08, 1.08, u) * W - px * 26, y = (ship.y - u * 0.12) * H - py * 18;
        drawShip(ctx, x, y, ship.s, t, -Math.atan2(0.12 * H, 1.16 * W));
        if (u >= 1) { ship = null; shipT = 40 + Math.random() * 30; }
      }
    }
    // The far Sun's glare from beyond the top left.
    if (sunGlare) {
      ctx.fillStyle = sunGlare;
      ctx.fillRect(0, 0, W, H);
    }
  }

  const loop = (now) => {
    if (!running || document.hidden) { raf = 0; return; }
    paint(now);
    if (running && !document.hidden) raf = requestAnimationFrame(loop);
    else raf = 0;
  };
  addEventListener("resize", () => {
    clearTimeout(size.t);
    size.t = setTimeout(() => {
      if ((!running || document.hidden) && sky) { needsSize = true; return; }
      size();
    }, 150);
  });
  addEventListener("pointermove", (e) => { mx = e.clientX / innerWidth - 0.5; my = e.clientY / innerHeight - 0.5; });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
    } else if (running) {
      if (needsSize) size();
      if (!raf) { last = 0; raf = requestAnimationFrame(loop); }
    }
  });
  size();

  return {
    start() {
      if (running) return;
      running = true;
      last = 0;
      if (needsSize) size();
      if (!document.hidden && !raf) raf = requestAnimationFrame(loop);
    },
    stop() {
      running = false;
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
    },
    setPrologue(active) {
      prologue = !!active;
      hero = prologue ? makeHeroPass(0) : null;
      if (!running && sky) {
        if (needsSize) size();
        else paint(performance.now());
      }
    },
    get prologue() { return prologue; },
    get scene() { return scene; },
    get buildMs() { return buildMs; },
  };
}
