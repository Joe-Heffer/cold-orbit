// The campaign's Solar System map. Presentation only: every rule runs in Python
// (src/cold_orbit/campaign) through the worker; this module draws the system, plots
// courses, animates flights and shows the station, encounter and mission screens.

import { ask } from "./ask.js";
import { runOnboarding, onboardingSeen } from "./onboarding.js";
import { initColony } from "./colony.js";
import { codexNote, loreLine, openCodex, setShipName } from "./codex.js";
import { bioFor, paintAll, portraitHtml } from "./portrait.js";
import { loadScenes, mountScenes, sceneHtml } from "./scene.js";
import { ROLE_NAME } from "./plan.js";
import { openLoadout } from "./loadout.js";
import { setShipSource } from "./shippreview.js";
import { $, esc, storage } from "./util.js";
import { guideBtn, guideLink } from "./guide.js";
import { touchGestures } from "./touch.js";
import { initTraffic } from "./traffic.js";
import { drawShipBadge, initBattleUi } from "./battle.js";
import { reducedMotion } from "./feel.js";
import { drawNebula, drawRingSystem, drawSun, drawWorld } from "./planets.js";
import { createLabeller } from "./labels.js";

export const SAVE_KEY = "cold-orbit.campaign.v1";
const WALK_KEY = "cold-orbit.walk-on-docking"; // walk the base automatically on docking (off by default)
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const ease = (k) => (k < 0 ? 0 : k > 1 ? 1 : k * k * (3 - 2 * k));
const SERVICE_NAME = { fuel: "Fuel", repair: "Repairs", market: "Market", outfitter: "Outfitter", medbay: "Medbay", hire: "Hiring", shipyard: "Shipyard", contracts: "Contracts" };
const KIT_NAME = { grenades: "grenade", slow_grenades: "slow grenade", decoys: "decoy", charges: "breach charge", flashbangs: "flashbang" };
const ITEMS = ["breach_seal", "tether", "smoke", "medical_foam"];
const REGION_COLOUR = { open: "rgba(120,170,255,.75)", belt: "rgba(255,190,90,.9)" };

export function initSpace({ callJson, setStatus, onLaunch, onExit, onNew, onFeedback = () => {}, ui = () => {}, audio = {} }) {
  const newRun = () => (onNew ? onNew() : start(true));
  // Music scenes, the ship's ambience and the campaign cues (docs/campaign-audio.md). All optional.
  const music = audio.music || { setScene() {} };
  const sfx = audio.sfx || { campaign() {}, ui() {}, bed() {} };
  const ambience = audio.ambience || { set() {} };
  // The scene for where the ship is: a dedicated station piece if present, else its faction's piece,
  // the derelict its own, and flight the map.
  const placeOf = (sid) => {
    const s = sid && C.info && C.info.stations[sid];
    return !s ? "ship" : s.faction ? s.faction : sid === "hulk" ? "hulk" : "ship";
  };
  const sceneOf = (sid, place) => {
    if (sid && music.hasScene && music.hasScene(`station-${sid}`)) return `station-${sid}`;
    return place === "ship" ? "map" : place === "hulk" ? "hulk" : `faction-${place}`;
  };
  function syncAudio(flying = false) {
    const v = C.view;
    const inBattle = Boolean(v && v.battle);
    const sid = !flying && v && v.station;
    const place = placeOf(sid);
    music.setScene(inBattle ? "extraction" : sceneOf(sid, place));
    const sh = v && v.ship;
    ambience.set({
      active: C.open, place, flying: flying || !!(v && !v.station), burning: flying === "burn" || inBattle,
      ...(sh ? { hull: sh.hull / sh.hull_max, fuel: sh.fuel / sh.fuel_max } : {}),
    });
  }
  const canvas = $("space-canvas");
  const g = canvas.getContext("2d");
  // Screen pixels per unit of the map's radial scale, relative to the original layout. Raising it
  // spreads the bodies, moons and stations further apart at every zoom level without changing
  // their drawn sizes, the zoom thresholds for labels or any rule.
  const MAP_SCALE = 3.5;
  const ZOOM_MIN = 0.15 / MAP_SCALE;
  const ZOOM_MAX = 18;
  const DEFAULT_SPEED = 1 / 24; // 1 day every 24 seconds (1 game hour a second)
  // Manual helm keeps its own warp: at one game hour a second a burn moves the ship by less
  // than a pixel, so thrusting looked like doing nothing. A day a second makes it visible.
  const HELM_SPEED = 1;
  const SPEEDS = [0, DEFAULT_SPEED, 0.25, 1, 10, 30]; // days a second while docked or in manual flight; 0 is paused
  const AU_DAY_TO_KMS = 1731.4568; // 1 AU/day in km/s
  const speedEq = (a, b) => Math.abs(a - b) < 1e-9;
  const parseSpeed = (s) => {
    if (typeof s === "string" && s.includes("/")) {
      const [a, b] = s.split("/").map(Number);
      return a / b;
    }
    return Number(s);
  };
  const C = {
    open: false, info: null, view: null, routes: [], log: [], sel: null, throttle: "cruise",
    hover: null, hoverBody: null, tab: "jobs", busy: false, anim: null,
    zoom: 1, panX: 0, panY: 0, tzoom: 1, tpanX: 0, tpanY: 0, follow: null,
    drag: null, justDragged: false, lastFrame: 0,
    speed: DEFAULT_SPEED, lastSpeed: DEFAULT_SPEED, helmSpeed: HELM_SPEED, clockFrac: 0, clockLast: 0, ticking: null,
    autopilot: true, manual: null, manualLastUi: 0,
    report: null, launchCrew: null, trail: [], burst: null,
    colony: false, point: null, baseInfo: null, landedAt: null, resumeBase: false,
    world: null, hoverCraft: null, // W5, W6: other craft, the station board and the news
    idx: null, cardW: 0, cardH: 0, cardX: NaN, cardY: NaN,
  };
  const EMPTY_ARR = [];
  let frameDay = NaN;
  const frameAu = new Map();
  const frameScr = new Map();
  let sysRaf = 0;
  let bgGrad = null;
  let cachedTopH = 48;
  let cachedTimeH = 70;
  const labels = createLabeller(g);
  // The ship preview (web/js/shippreview.js) reads her current state from the campaign view.
  setShipSource(() => {
    const sh = C.view && C.view.ship;
    return sh && { ...sh, upgrades: sh.upgrades.map((u) => (C.info.upgrades[u] || {}).name || u) };
  });
  const keys = new Set();
  // Keys are held unshifted: with Shift (hard burn) W arrives as "W" but may be released
  // as "w" after Shift, which would otherwise leave the thrust key stuck down.
  const SHIFTED = { "+": "=", "_": "-" };
  const heldKey = (ev) => SHIFTED[ev.key] || (ev.key.length === 1 ? ev.key.toLowerCase() : ev.key);
  const reduced = reducedMotion;
  // Three-layer parallax starfield bucketed by spectral colour.
  const STAR_STYLES = ["rgb(210,225,255)", "rgb(240,244,255)", "rgb(255,240,210)", "rgb(255,215,180)"];
  const starBuckets = STAR_STYLES.map((style) => ({ style, list: [] }));
  for (let i = 0; i < 380; i++) {
    const h1 = Math.abs((Math.sin(i * 12.9898 + 1.3) * 43758.5453) % 1);
    const h2 = Math.abs((Math.sin(i * 78.233 + 2.7) * 12543.123) % 1);
    const b = ((i * 37) % 10) / 10;
    const depth = i < 200 ? 0.03 : i < 320 ? 0.08 : 0.15;
    starBuckets[i % STAR_STYLES.length].list.push([h1, h2, 0.16 + b * 0.52, depth, b > 0.85 ? 2 : 1.1]);
  }
  // Deterministic procedural asteroid belt, Jupiter Trojans and Kuiper belt particles.
  const BELT_ROCKS = [...Array(680)].map((_, i) => ({
    u: (i * 0.6180339887) % 1,
    a0: i * 2.39996323,
    ecc: 0.03 + ((i * 29) % 100) * 0.0012,
    w: ((i * 73) % 360) * Math.PI / 180,
    rate: 0.00045 + ((i * 17) % 10) * 0.00004,
    sz: (i % 19 === 0) ? 1.8 : (i % 5 === 0) ? 1.3 : 0.9,
    alpha: 0.16 + ((i * 41) % 10) * 0.024,
  }));
  const TROJANS = [...Array(120)].map((_, i) => ({
    side: i % 2 === 0 ? 1 : -1, // L4 (+60 deg) and L5 (-60 deg)
    da: (((Math.sin(i * 31.7) * 43758.5453) % 1) * 0.34),
    dr: (((Math.sin(i * 91.3) * 19384.123) % 1) * 0.42),
    sz: i % 7 === 0 ? 1.5 : 1.0,
    alpha: 0.2 + ((i * 13) % 10) * 0.025,
  }));
  const KUIPER_ROCKS = [...Array(460)].map((_, i) => ({
    u: (i * 0.6180339887) % 1,
    a0: i * 2.39996323 + 1.1,
    ecc: 0.04 + ((i * 53) % 100) * 0.0018,
    w: ((i * 137) % 360) * Math.PI / 180,
    rate: 0.00006 + ((i * 11) % 10) * 0.000008,
    sz: (i % 17 === 0) ? 1.6 : 1.0,
    alpha: 0.14 + ((i * 23) % 10) * 0.02,
  }));

  // ---- geometry: Keplerian elliptical orbits (rule T1, mirrored for drawing) ------------
  function indexInfo(info) {
    const bodyById = new Map();
    const childrenByParent = new Map();
    const stationByBody = new Map();
    const orbitSamples = new Map();
    for (let i = 0; i < info.bodies.length; i++) {
      const b = info.bodies[i];
      bodyById.set(b.id, b);
      if (b.parent) {
        let list = childrenByParent.get(b.parent);
        if (!list) { list = []; childrenByParent.set(b.parent, list); }
        list.push(b);
      }
      if (b.orbit) {
        const steps = b.parent ? 48 : b.kind === "comet" ? 160 : 96;
        const pts = new Float64Array((steps + 1) * 2);
        for (let k = 0; k <= steps; k++) {
          const [dx, dy] = ellipseLocal(b, (k / steps) * Math.PI * 2);
          pts[k * 2] = dx;
          pts[k * 2 + 1] = dy;
        }
        orbitSamples.set(b.id, pts);
      }
    }
    for (const [sid, s] of Object.entries(info.stations)) {
      if (!stationByBody.has(s.body)) stationByBody.set(s.body, [sid, s]);
    }
    return { bodyById, childrenByParent, stationByBody, orbitSamples };
  }
  const body = (id) => (C.idx ? C.idx.bodyById.get(id) : C.info && C.info.bodies.find((b) => b.id === id));
  const childrenOf = (id) => (C.idx ? C.idx.childrenByParent.get(id) || EMPTY_ARR : C.info ? C.info.bodies.filter((b) => b.parent === id) : EMPTY_ARR);
  function solveKepler(M, e) {
    const tau = Math.PI * 2;
    let m = ((M + Math.PI) % tau + tau) % tau - Math.PI;
    if (!e) return m;
    let E = m + 0.85 * e * (Math.sin(m) >= 0 ? 1 : -1);
    for (let i = 0; i < 12; i++) {
      const s = Math.sin(E), c = Math.cos(E);
      const f = E - e * s - m;
      const fp = 1 - e * c;
      const step = -f / (fp - 0.5 * f * e * s / fp);
      E += step;
      if (Math.abs(step) < 1e-11) break;
    }
    return E;
  }
  function ellipseLocal(b, E) {
    const e = b.eccentricity || 0;
    const x0 = b.orbit * (Math.cos(E) - e);
    const y0 = b.orbit * Math.sqrt(1 - e * e) * Math.sin(E);
    if (!b.periapsis) return [x0, y0];
    const w = b.periapsis * Math.PI / 180;
    const cw = Math.cos(w), sw = Math.sin(w);
    return [x0 * cw - y0 * sw, x0 * sw + y0 * cw];
  }
  function bodyAnomaly(b, day) {
    const dir = b.retrograde ? -1 : 1;
    const M = (b.phase + dir * 360 * day / b.period) * Math.PI / 180;
    return solveKepler(M, b.eccentricity || 0);
  }
  function auPos(id, day) {
    if (day === frameDay) {
      const hit = frameAu.get(id);
      if (hit) return hit;
    }
    const b = body(id);
    const [px, py] = b.parent ? auPos(b.parent, day) : [0, 0];
    let out;
    if (!b.orbit) out = [px, py];
    else {
      const [dx, dy] = ellipseLocal(b, bodyAnomaly(b, day));
      out = [px + dx, py + dy];
    }
    if (day === frameDay) frameAu.set(id, out);
    return out;
  }
  // Heliocentric orbital velocity (AU/day) mirrored from campaign/orbits.py (rule T6).
  function bodyVelocity(id, day) {
    let b = body(id);
    while (b && b.parent) b = body(b.parent);
    if (!b || !b.orbit) return [0, 0];
    const dir = b.retrograde ? -1 : 1;
    const n = dir * Math.PI * 2 / b.period;
    const M = b.phase * Math.PI / 180 + n * day;
    const e = b.eccentricity || 0;
    const E = solveKepler(M, e);
    const s = Math.sin(E), c = Math.cos(E);
    const edot = n / (1 - e * c);
    const vx0 = -b.orbit * s * edot;
    const vy0 = b.orbit * Math.sqrt(1 - e * e) * c * edot;
    if (!b.periapsis) return [vx0, vy0];
    const w = b.periapsis * Math.PI / 180;
    const cw = Math.cos(w), sw = Math.sin(w);
    return [vx0 * cw - vy0 * sw, vx0 * sw + vy0 * cw];
  }
  function gravityAccel(pos, day) {
    const orb = C.info.orbital;
    const muSun = orb.solar_mu;
    const eps2 = orb.gravity_softening * orb.gravity_softening;
    let ax = 0, ay = 0;
    const [px, py] = pos;
    for (const b of C.info.bodies) {
      if (!b.mass_solar || b.mass_solar <= 0) continue;
      const mu = muSun * b.mass_solar;
      let dx, dy, r2;
      if (!b.orbit && !b.parent) {
        dx = -px; dy = -py;
        r2 = dx * dx + dy * dy;
        if (r2 < 1e-12) continue;
      } else {
        const [bx, by] = auPos(b.id, day);
        dx = bx - px; dy = by - py;
        r2 = dx * dx + dy * dy + eps2;
      }
      const invR3 = 1 / (r2 * Math.sqrt(r2));
      ax += mu * dx * invR3;
      ay += mu * dy * invR3;
    }
    return [ax, ay];
  }
  function stepOrbitLocal(pos, vel, day, dt, thrust) {
    if (!dt) return [pos, vel];
    const sub = C.info.orbital.fly_substeps || 8;
    const n = Math.max(1, Math.ceil(Math.abs(dt) * sub));
    const h = dt / n;
    let [x, y] = pos, [vx, vy] = vel;
    const [tx, ty] = thrust;
    let t = day;
    let [gax, gay] = gravityAccel([x, y], t);
    let ax = gax + tx, ay = gay + ty;
    for (let i = 0; i < n; i++) {
      x += vx * h + 0.5 * ax * h * h;
      y += vy * h + 0.5 * ay * h * h;
      t += h;
      const [gax2, gay2] = gravityAccel([x, y], t);
      const ax2 = gax2 + tx, ay2 = gay2 + ty;
      vx += 0.5 * (ax + ax2) * h;
      vy += 0.5 * (ay + ay2) * h;
      ax = ax2; ay = ay2;
    }
    return [[x, y], [vx, vy]];
  }
  function orbitalElementsLocal(pos, vel) {
    const mu = C.info.orbital.solar_mu;
    const [x, y] = pos, [vx, vy] = vel;
    const r = Math.hypot(x, y);
    const speed = Math.hypot(vx, vy);
    if (r < 1e-9 || mu <= 0) return { r, speed, energy: 0, h: 0, e: 0, a: null, periapsis_arg: 0, perihelion: r, aphelion: null, period: null, escaped: false };
    const h = x * vy - y * vx;
    const energy = 0.5 * speed * speed - mu / r;
    const ex = (vy * h) / mu - x / r;
    const ey = (-vx * h) / mu - y / r;
    const e = Math.hypot(ex, ey);
    const periapsis_arg = e > 1e-9 ? Math.atan2(ey, ex) : 0;
    const escaped = energy >= 0 || e >= 1;
    let a = null, perihelion = r, aphelion = null, period = null;
    if (Math.abs(energy) < 1e-12) {
      perihelion = 0.5 * h * h / mu;
    } else {
      a = -mu / (2 * energy);
      perihelion = !escaped ? a * (1 - e) : Math.abs(a) * (e - 1);
      aphelion = !escaped ? a * (1 + e) : null;
      period = !escaped && a > 0 ? Math.PI * 2 * Math.sqrt((a * a * a) / mu) : null;
    }
    return { r, speed, energy, h, e, a, periapsis_arg, perihelion: Math.max(0, perihelion), aphelion, period, escaped };
  }
  function auDirScreenAngle(pos, angle) {
    const p0 = toScreen(pos);
    const eps = Math.max(0.002, Math.hypot(pos[0], pos[1]) * 0.004);
    const p1 = toScreen([pos[0] + Math.cos(angle) * eps, pos[1] + Math.sin(angle) * eps]);
    return Math.atan2(p1[1] - p0[1], p1[0] - p0[0]);
  }
  function manualPos() {
    if (C.manual) return C.manual.pos;
    if (C.view && C.view.free_flight) return C.view.free_flight.pos;
    return C.view ? C.view.position : [0, 0];
  }
  function localApproaches(pos, vel, day) {
    const orb = C.info.orbital;
    const list = [];
    for (const [sid, s] of Object.entries(C.info.stations)) {
      const sp = auPos(s.body, day);
      const sv = bodyVelocity(s.body, day);
      const d = Math.hypot(pos[0] - sp[0], pos[1] - sp[1]);
      const rel = Math.hypot(vel[0] - sv[0], vel[1] - sv[1]);
      const refused = !!(s.faction && (C.view.rep[s.faction] || 0) < orb.dock_rep);
      const inRange = d <= orb.dock_range;
      const tooFast = rel > orb.dock_max_speed;
      list.push({ id: sid, name: s.name, dist: d, rel_speed: rel, in_range: inRange, too_fast: tooFast, refused, can_dock: inRange && !tooFast && !refused });
    }
    list.sort((a, b) => a.dist - b.dist);
    return list;
  }
  const W = () => innerWidth, H = () => innerHeight;
  const sideW = () => (innerWidth > 900 ? 360 : 0);
  // the part of the screen the map shows, clear of the top bar and the side panel
  const topH = () => cachedTopH;
  // the time control sits along the bottom, so cards and the scale bar stay above it
  const mapBox = () => [10, topH() + 8, W() - sideW() - 10, sideW() ? H() - cachedTimeH - 24 : H() * 0.54 - cachedTimeH - 30];
  // on narrow screens the panel is a sheet over the bottom half, so the map centres above it
  const viewCentre = () => [(W() - sideW()) / 2, sideW() ? (H() + 50) / 2 : (topH() + H() * 0.54) / 2];
  function centre() { const [vx, vy] = viewCentre(); return [vx + C.panX, vy + C.panY]; }
  // Distance from the Sun is drawn as AU^RADIAL_POWER: a true linear map would crush the inner
  // planets into the Sun, while the old logarithm made Neptune look barely further out than
  // Jupiter. 0.6 keeps Mercury and Venus legible and puts Neptune about eight times further
  // out than Earth (30 times in reality). 10 AU maps to one `baseR`.
  const RADIAL_POWER = 0.6;
  const radialUnit = (au) => Math.pow(au / 10, RADIAL_POWER);
  function baseR(z = C.zoom) { return Math.min(W() - sideW(), H() - 60) * 0.58 * MAP_SCALE * z; }
  const R = (au, z = C.zoom) => baseR(z) * radialUnit(au);
  function auOffset(p, z = C.zoom) {
    const r = Math.hypot(p[0], p[1]);
    if (r < 1e-9) return [0, 0];
    const k = R(r, z) / r;
    return [p[0] * k, p[1] * k];
  }
  function toScreen(p) {
    const [cx, cy] = centre();
    const [ox, oy] = auOffset(p);
    return [cx + ox, cy + oy];
  }
  const moonPx = (orbit, z = C.zoom) => (10 + orbit * 145) * MAP_SCALE * Math.pow(z, 0.72);
  function bodyOffset(id, day, z = C.zoom) {
    const b = body(id);
    if (!b.parent) return auOffset(auPos(id, day), z);
    const po = bodyOffset(b.parent, day, z);
    const [dx, dy] = ellipseLocal(b, bodyAnomaly(b, day));
    const s = moonPx(b.orbit, z) / b.orbit;
    return [po[0] + dx * s, po[1] + dy * s];
  }
  function bodyScreen(id, day) {
    if (day === frameDay) {
      const hit = frameScr.get(id);
      if (hit) return hit;
    }
    const [cx, cy] = centre();
    const [ox, oy] = bodyOffset(id, day);
    const out = [cx + ox, cy + oy];
    if (day === frameDay) frameScr.set(id, out);
    return out;
  }
  // drawn radius of a body, as the body loop draws it; worlds never shrink below a readable disc
  const MIN_R = { planet: 3.4, moon: 1.4, dwarf: 1.8, comet: 1.4, hulk: 1.6 };
  const bodyRadius = (b, z = C.zoom) => Math.max(MIN_R[b.kind] || 1.4, b.size * 1.15 * Math.pow(z, 0.45));
  // A docked ship circles its station's body: anticlockwise, one lap every DOCK_ORBIT_MS,
  // wide enough to clear the body and any rings. Reduced motion holds it at one point.
  const DOCK_ORBIT_MS = 24000;
  function dockOrbit(sid, day, now) {
    const b = body(C.info.stations[sid].body);
    const c = stationScreen(sid, day);
    const r = bodyRadius(b);
    const rad = (b.rings ? r * 2.4 : r) + 20;
    const a = reduced() ? -Math.PI / 4 : -(now / DOCK_ORBIT_MS) * Math.PI * 2;
    return { c, rad, a, p: [c[0] + Math.cos(a) * rad, c[1] + Math.sin(a) * rad] };
  }
  const stationAt = (bid) => (C.idx ? C.idx.stationByBody.get(bid) : Object.entries(C.info.stations).find(([, s]) => s.body === bid));
  const stationScreen = (sid, day) => bodyScreen(C.info.stations[sid].body, day);
  // A course is a straight line in AU; on screen its ends are pinned to the bodies drawn.
  function courseEnds(from, to, day0, origin, dest, arrive) {
    const s0 = origin ? stationScreen(origin, day0) : toScreen(from), t0 = toScreen(from);
    const s1 = dest ? stationScreen(dest, arrive) : toScreen(to), t1 = toScreen(to);
    return [s0[0] - t0[0], s0[1] - t0[1], s1[0] - t1[0], s1[1] - t1[1]];
  }
  function coursePoint(from, to, k, ends) {
    const px = from[0] + (to[0] - from[0]) * k;
    const py = from[1] + (to[1] - from[1]) * k;
    const [cx, cy] = centre();
    const r = Math.hypot(px, py);
    let sx = cx, sy = cy;
    if (r >= 1e-9) {
      const f = R(r) / r;
      sx = cx + px * f;
      sy = cy + py * f;
    }
    const ik = 1 - k;
    return [sx + ik * ends[0] + k * ends[2], sy + ik * ends[1] + k * ends[3]];
  }
  function courseScreen(from, to, k, day0, dayK, origin, dest, arrive) {
    return coursePoint(from, to, k, courseEnds(from, to, day0, origin, dest, arrive));
  }

  // W1 to W6: other craft, the station board and the news (web/js/traffic.js)
  const traffic = initTraffic({
    g, reduced, body, bodyScreen, bodyRadius, courseScreen, courseEnds, coursePoint, centre, mapBox, drawLabel,
    viewport: () => [W(), H()],
    info: () => C.info, world: () => C.world, zoom: () => C.zoom,
  });

  // ---- camera & navigation helpers ------------------------------------------------------
  function snapCamera(zoom, panX, panY) {
    C.zoom = C.tzoom = zoom;
    C.panX = C.tpanX = panX;
    C.panY = C.tpanY = panY;
  }
  function focusBody(id, zoom) {
    if (!C.view || !C.info) return;
    const b = body(id);
    if (!b) return;
    const z = clamp(zoom ?? (b.kind === "planet" ? 3.2 : b.kind === "moon" ? 4.8 : b.kind === "star" ? 1.0 : 2.2), ZOOM_MIN, ZOOM_MAX);
    const [ox, oy] = bodyOffset(id, currentDay(), z);
    C.tzoom = z;
    C.tpanX = -ox;
    C.tpanY = -oy;
    C.follow = id;
    if (reduced()) snapCamera(C.tzoom, C.tpanX, C.tpanY);
    updateNavUi();
  }
  function focusShip(zoom = 2.4) {
    if (!C.view || !C.info) return;
    if (C.view.station) {
      focusBody(C.info.stations[C.view.station].body, zoom);
      C.follow = "ship";
      updateNavUi();
      return;
    }
    const z = clamp(zoom, ZOOM_MIN, ZOOM_MAX);
    const [ox, oy] = auOffset(manualPos(), z);
    C.tzoom = z; C.tpanX = -ox; C.tpanY = -oy;
    C.follow = "ship";
    if (reduced()) snapCamera(C.tzoom, C.tpanX, C.tpanY);
    updateNavUi();
  }
  function setPreset(name) {
    C.follow = null;
    if (name === "ship") return focusShip(2.4);
    // each preset frames the same region whatever MAP_SCALE is
    const presets = { inner: 3.2, belt: 1.78, giants: 1.11, outer: 0.44, full: 0.195 };
    C.tzoom = clamp((presets[name] || MAP_SCALE) / MAP_SCALE, ZOOM_MIN, ZOOM_MAX);
    C.tpanX = 0; C.tpanY = 0;
    if (reduced()) snapCamera(C.tzoom, C.tpanX, C.tpanY);
    updateNavUi();
  }
  function zoomBy(factor, sx, sy) {
    const nz = clamp(C.tzoom * factor, ZOOM_MIN, ZOOM_MAX);
    if (sx !== undefined && sy !== undefined) {
      const [vx, vy] = viewCentre();
      const cx = vx + C.tpanX, cy = vy + C.tpanY;
      const f = nz / C.tzoom;
      C.tpanX += (sx - cx) * (1 - f);
      C.tpanY += (sy - cy) * (1 - f);
      C.follow = null;
    } else if (C.follow) {
      // Keep the followed target centred at the new zoom level.
      const day = currentDay();
      const targetId = C.follow === "ship" ? (C.view && C.view.station ? C.info.stations[C.view.station].body : null) : C.follow;
      if (targetId) {
        const [ox, oy] = bodyOffset(targetId, day, nz);
        C.tpanX = -ox; C.tpanY = -oy;
      }
    }
    C.tzoom = nz;
    if (reduced()) snapCamera(C.tzoom, C.tpanX, C.tpanY);
    updateNavUi();
  }
  function updateNavUi() {
    const sc = $("sp-scale");
    if (sc) sc.textContent = `${C.tzoom.toFixed(C.tzoom < 1 ? 2 : 1)}×`;
    document.querySelectorAll("#space-nav [data-view]").forEach((btn) => {
      const v = btn.dataset.view;
      btn.classList.toggle("on", v === "ship" && C.follow === "ship");
    });
    document.querySelectorAll("#space-time [data-speed]").forEach((btn) => {
      const on = speedEq(parseSpeed(btn.dataset.speed), C.speed);
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-pressed", String(on));
    });
    const apBtn = $("sp-autopilot");
    if (apBtn) {
      const on = C.autopilot;
      apBtn.classList.toggle("on", on);
      apBtn.classList.toggle("manual", !on);
      apBtn.setAttribute("aria-pressed", String(on));
      apBtn.title = on ? "Autopilot on: click a station to plot a course. Turn off to fly by hand (G)" : "Manual helm: you are flying by hand. Turn autopilot back on to plot courses (G)";
    }
    syncClock();
  }
  const SPEED_WORDS = new Map([[0, "paused"], [1 / 24, "1 day / 24 s"], [0.25, "1 day / 4 s"], [1, "1 day / s"], [10, "10 days / s"], [30, "30 days / s"]]);
  function syncClock() {
    const el = $("sp-clock");
    if (!el || !C.view) return;
    let word = "";
    for (const [k, w] of SPEED_WORDS) if (speedEq(k, C.speed)) word = w;
    el.innerHTML = `<b>Day ${C.view.day}</b><span>${word}</span>`;
    el.classList.toggle("paused", C.speed === 0);
  }
  const anyDialogOpen = () => !!document.querySelector("dialog[open]");
  function setSpeed(s, silent = false) {
    const val = parseSpeed(s);
    const match = SPEEDS.find((x) => speedEq(x, val));
    const next = match !== undefined ? match : 0;
    if (speedEq(next, C.speed)) return;
    C.speed = next;
    if (next > 0) {
      if (inHelm()) C.helmSpeed = next;
      else C.lastSpeed = next;
    }
    C.clockLast = performance.now();
    if (!silent) ui("select");
    updateNavUi();
  }
  const inHelm = () => !C.autopilot && !!(C.view && C.view.free_flight);
  const resumeSpeed = () => (inHelm() ? C.helmSpeed || HELM_SPEED : C.lastSpeed || DEFAULT_SPEED);
  function togglePause() {
    setSpeed(C.speed > 0 ? 0 : resumeSpeed());
  }
  function stepSpeed(dir) {
    const i = SPEEDS.findIndex((x) => speedEq(x, C.speed));
    const next = SPEEDS[clamp((i < 0 ? 0 : i) + dir, 0, SPEEDS.length - 1)];
    setSpeed(next);
  }
  function canTick() {
    return C.open && C.speed > 0 && !C.anim && !!(C.view && C.view.station)
      && !C.view.outcome && !C.view.encounter && !C.view.battle && !C.view.mission
      && !document.hidden && !anyDialogOpen();
  }
  function stepClock(now) {
    if (!canTick()) { C.clockLast = now; return; }
    const dt = C.clockLast ? Math.min(0.25, Math.max(0, (now - C.clockLast) / 1000)) : 0;
    C.clockLast = now;
    C.clockFrac += dt * C.speed;
    if (C.clockFrac >= 1 && !C.ticking && !C.busy) {
      const days = Math.min(Math.floor(C.clockFrac), 5);
      tickDays(days);
    }
  }
  async function tickDays(days) {
    const before = C.view;
    if (!before || !before.station) return;
    const job = (async () => {
      C.busy = true;
      let out;
      try { out = await callJson("campaign_act", JSON.stringify({ type: "Wait", days })); }
      finally { C.busy = false; }
      if (out.error) { setSpeed(0, true); C.clockFrac = 0; return; }
      const advanced = out.view.day - before.day;
      C.clockFrac = Math.max(0, C.clockFrac - advanced);
      take(out);
      top();
      courseCard();
      const v = C.view;
      if (v.outcome || v.encounter || v.battle || v.mission) {
        setSpeed(0, true);
        C.clockFrac = 0;
        afterAct(out);
        return;
      }
      const evs = out.events || [];
      const notes = evs.filter((e) => ["crew_healed", "contract_expired", "dock_refused", "arc_advanced", "gate_opened", "crew_wounded", "crew_killed"].includes(e.kind));
      if (notes.length) flash(notes.map((e) => e.text).join(" "));
      const sideEl = $("space-side");
      const editingSide = sideEl && sideEl.contains(document.activeElement) && document.activeElement.matches("input, select, textarea");
      const marketShifted = Math.floor(before.day / 10) !== Math.floor(v.day / 10);
      const notable = evs.some((e) => e.kind !== "waited");
      if (!editingSide && (C.tab === "log" || notable || marketShifted)) side();
    })();
    C.ticking = job;
    try { await job; }
    finally { if (C.ticking === job) C.ticking = null; }
  }

  // ---- drawing --------------------------------------------------------------------------
  function refreshTopH() {
    const el = $("space-top");
    if (el && el.offsetHeight) cachedTopH = el.offsetHeight;
    const tm = $("space-time");
    if (tm && tm.offsetHeight) cachedTimeH = tm.offsetHeight;
  }
  function scheduleDraw() {
    if (C.open && !document.hidden && !sysRaf) sysRaf = requestAnimationFrame(draw);
  }
  function resize() {
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(innerWidth * dpr);
    canvas.height = Math.round(innerHeight * dpr);
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    bgGrad = null;
    C.cardW = 0; C.cardH = 0; C.cardX = NaN; C.cardY = NaN;
    if (C.open) refreshTopH();
  }
  window.addEventListener("resize", resize);
  resize();

  function initManualFromView() {
    const ff = C.view && C.view.free_flight;
    if (!ff) { C.manual = null; return; }
    const sas = C.manual ? C.manual.sas : "free";
    C.manual = {
      pos: [...ff.pos],
      vel: [...ff.vel],
      heading: ff.heading,
      dayFrac: ff.day_frac,
      fuelFrac: ff.fuel_frac,
      fuel: C.view.ship.fuel,
      thrusting: 0,
      burning: false,
      sas,
      pendingDt: 0,
      pendingIx: 0,
      pendingIy: 0,
      pendingBurn: false,
      syncing: null,
      wasThrusting: false,
    };
  }
  async function flushManual() {
    const m = C.manual;
    if (!m) return;
    if (m.syncing) await m.syncing;
    if (!C.manual || C.manual.pendingDt <= 1e-6) return;
    await syncManual();
  }
  async function syncManual() {
    const m = C.manual;
    if (!m || m.syncing || C.busy || m.pendingDt <= 1e-6) return;
    const maxStep = C.info.orbital.fly_step_max_days || 5;
    const dt = Math.min(m.pendingDt, maxStep);
    const ratio = dt / m.pendingDt;
    const ix = m.pendingIx * ratio, iy = m.pendingIy * ratio;
    const burn = m.pendingBurn;
    const heading = m.heading;
    m.pendingDt -= dt;
    m.pendingIx -= ix;
    m.pendingIy -= iy;
    if (m.pendingDt < 1e-6) { m.pendingDt = 0; m.pendingIx = 0; m.pendingIy = 0; m.pendingBurn = false; }
    const beforeDay = C.view.day;
    const job = (async () => {
      C.busy = true;
      let out;
      try {
        out = await callJson("campaign_act", JSON.stringify({
          type: "FlyStep",
          dt,
          thrust_x: ix / dt,
          thrust_y: iy / dt,
          heading,
          burn,
        }));
      } finally { C.busy = false; }
      if (out.error) { setSpeed(0, true); flash(out.error, true); return; }
      take(out);
      top();
      const v = C.view;
      if (v.outcome || v.encounter || v.battle || v.mission) {
        setSpeed(0, true);
        if (C.manual) { C.manual.pendingDt = 0; C.manual.pendingIx = 0; C.manual.pendingIy = 0; }
        afterAct(out);
        return;
      }
      if (v.free_flight && C.manual) {
        const advancedDays = v.day - beforeDay;
        if (C.manual.pendingDt <= 1e-6) {
          C.manual.pos = [...v.free_flight.pos];
          C.manual.vel = [...v.free_flight.vel];
          C.manual.dayFrac = v.free_flight.day_frac;
          C.manual.fuelFrac = v.free_flight.fuel_frac;
          C.manual.fuel = v.ship.fuel;
        } else {
          C.manual.dayFrac = Math.max(0, C.manual.dayFrac - advancedDays);
          C.manual.fuel = v.ship.fuel;
        }
      }
      const evs = out.events || [];
      const notes = evs.filter((e) => ["crew_healed", "contract_expired", "dock_refused", "arc_advanced", "gate_opened", "crew_wounded", "crew_killed"].includes(e.kind));
      if (notes.length) flash(notes.map((e) => e.text).join(" "));
    })();
    m.syncing = job;
    try { await job; }
    finally { if (m.syncing === job) m.syncing = null; }
  }
  async function toggleAutopilot() {
    if (!C.view || C.view.outcome || C.view.encounter || C.view.battle || C.view.mission || C.anim || C.busy) return;
    if (C.autopilot) {
      // Turn autopilot OFF -> manual orbital flight
      C.sel = null;
      courseCard();
      if (C.view.station) {
        await act({ type: "Undock" });
        if (!C.view || !C.view.free_flight) return;
      }
      C.autopilot = false;
      initManualFromView();
      setSpeed(C.helmSpeed || HELM_SPEED, true);
      focusShip(clamp(C.tzoom, 1.4, 3.2));
      updateNavUi();
      side();
      syncAudio();
      flash("Autopilot disengaged — manual orbital helm active.");
    } else {
      // Turn autopilot ON -> pause manual thrust, flush physics, allow plotting a course
      await flushManual();
      C.autopilot = true;
      setSpeed(0, true);
      updateNavUi();
      side();
      syncAudio();
      flash("Autopilot engaged — click any station to plot a course, or dock if nearby.");
    }
  }
  async function dockAt(sid) {
    if (!C.view || !C.view.free_flight || C.busy || C.anim) return;
    await flushManual();
    C.autopilot = true;
    setSpeed(0, true);
    updateNavUi();
    await act({ type: "Dock", station: sid });
    if (C.view && C.view.station) {
      sfx.campaign("arrive");
      C.trail.length = 0;
    }
  }
  function setSas(mode) {
    if (!C.manual) return;
    C.manual.sas = mode;
    ui("select");
    updateManualPanel();
  }
  function isManualActive() {
    return C.open && !C.autopilot && !C.anim && !!(C.view && C.view.free_flight && C.manual)
      && !C.view.outcome && !C.view.encounter && !C.view.battle && !C.view.mission
      && !document.hidden && !anyDialogOpen();
  }
  function stepManual(now, dtSec) {
    if (!isManualActive()) {
      if (C.manual) { C.manual.thrusting = 0; C.manual.burning = false; }
      return;
    }
    const m = C.manual;
    const ff = C.view.free_flight;
    const orb = C.info.orbital;
    // Allow steering even while paused so the player can orient before burning.
    const rotLeft = keys.has("ArrowLeft") || keys.has("a") || keys.has("A");
    const rotRight = keys.has("ArrowRight") || keys.has("d") || keys.has("D");
    const rotRate = 2.6; // rad/s
    if (rotLeft) { m.heading -= rotRate * dtSec; m.sas = "free"; }
    if (rotRight) { m.heading += rotRate * dtSec; m.sas = "free"; }
    if (m.sas !== "free") {
      const [vx, vy] = m.vel;
      const [px, py] = m.pos;
      let target = m.heading;
      if (m.sas === "prograde" && Math.hypot(vx, vy) > 1e-9) target = Math.atan2(vy, vx);
      else if (m.sas === "retrograde" && Math.hypot(vx, vy) > 1e-9) target = Math.atan2(-vy, -vx);
      else if (m.sas === "radial_out" && Math.hypot(px, py) > 1e-9) target = Math.atan2(py, px);
      else if (m.sas === "radial_in" && Math.hypot(px, py) > 1e-9) target = Math.atan2(-py, -px);
      let diff = ((target - m.heading + Math.PI * 3) % (Math.PI * 2)) - Math.PI;
      const step = clamp(diff, -rotRate * 2.2 * dtSec, rotRate * 2.2 * dtSec);
      m.heading += step;
    }

    const fwd = keys.has("ArrowUp") || keys.has("w") || keys.has("W");
    const rev = keys.has("ArrowDown") || keys.has("s") || keys.has("S");
    // Thrust needs the clock running: a thrust key while paused (Space, an encounter, a
    // mission) resumes at the last warp rather than doing nothing.
    if (C.speed <= 0 && (fwd || rev)) setSpeed(resumeSpeed(), true);
    if (C.speed <= 0) {
      m.thrusting = 0;
      m.burning = false;
      if (m.pendingDt > 1e-6 && !m.syncing) syncManual();
      return;
    }

    const burn = keys.has("Shift");
    const dir = (fwd ? 1 : 0) - (rev ? 1 : 0);
    const dt = Math.min(0.35, dtSec * C.speed);
    const maxAccel = burn ? ff.max_thrust.burn : ff.max_thrust.cruise;
    const availFuel = Math.max(0, m.fuel - m.fuelFrac);

    let tx = 0, ty = 0;
    if (dir !== 0 && availFuel > 1e-9) {
      tx = Math.cos(m.heading) * maxAccel * dir;
      ty = Math.sin(m.heading) * maxAccel * dir;
      const needFuel = maxAccel * dt * orb.manual_fuel_per_dv;
      if (needFuel > availFuel) {
        const k = availFuel / needFuel;
        tx *= k; ty *= k;
        m.fuelFrac += availFuel;
      } else {
        m.fuelFrac += needFuel;
      }
      if (m.fuelFrac >= 1) {
        const whole = Math.floor(m.fuelFrac);
        m.fuel = Math.max(0, m.fuel - whole);
        m.fuelFrac -= whole;
      }
      m.thrusting = dir;
      m.burning = burn;
    } else {
      m.thrusting = 0;
      m.burning = false;
    }

    const dayBefore = C.view.day + m.dayFrac;
    const [npos, nvel] = stepOrbitLocal(m.pos, m.vel, dayBefore, dt, [tx, ty]);
    m.pos = npos;
    m.vel = nvel;
    m.dayFrac += dt;
    m.pendingDt += dt;
    m.pendingIx += tx * dt;
    m.pendingIy += ty * dt;
    if (burn && dir !== 0) m.pendingBurn = true;

    const stoppedThrust = m.wasThrusting && dir === 0;
    m.wasThrusting = dir !== 0;

    if (!m.syncing && (m.pendingDt >= 0.45 || m.dayFrac >= 1.0 || stoppedThrust || Math.hypot(m.pos[0], m.pos[1]) <= orb.sun_crash_au)) {
      syncManual();
    }

    if (now - C.manualLastUi > 110) {
      C.manualLastUi = now;
      updateManualPanel();
      syncAudio(m.thrusting ? (m.burning ? "burn" : true) : false);
    }
  }

  function dayNow(now) {
    const a = C.anim;
    if (!a) {
      if (C.view && C.view.free_flight && C.manual) return C.view.day + C.manual.dayFrac;
      return C.view ? C.view.day + C.clockFrac : 0;
    }
    const k = ease((now - a.start) / a.ms);
    return a.fromDay + (a.toDay - a.fromDay) * k;
  }
  const currentDay = () => dayNow(performance.now());

  function stepCamera(now, day) {
    const dt = C.lastFrame ? Math.min(0.05, (now - C.lastFrame) / 1000) : 0.016;
    C.lastFrame = now;
    stepManual(now, dt);
    // Smooth keyboard panning & zooming (when autopilot is on, WASD/arrows pan; when off, they fly the ship).
    const panStep = 520 * dt;
    let dx = 0, dy = 0;
    if (C.autopilot || !(C.view && C.view.free_flight)) {
      if (keys.has("ArrowLeft") || keys.has("a")) dx += panStep;
      if (keys.has("ArrowRight") || keys.has("d")) dx -= panStep;
      if (keys.has("ArrowUp") || keys.has("w")) dy += panStep;
      if (keys.has("ArrowDown") || keys.has("s")) dy -= panStep;
    }
    if (dx || dy) { C.follow = null; C.tpanX += dx; C.tpanY += dy; }
    if (keys.has("=")) zoomBy(Math.pow(2.2, dt));
    if (keys.has("-")) zoomBy(Math.pow(1 / 2.2, dt));

    if (C.follow && C.view && C.info) {
      let ox = 0, oy = 0;
      if (C.follow === "ship") {
        if (C.anim && C.anim.transit) {
          const t = C.anim.transit;
          const k = C.anim.k0 + (C.anim.k1 - C.anim.k0) * ease((now - C.anim.start) / C.anim.ms);
          const p = [t.from[0] + (t.to[0] - t.from[0]) * k, t.from[1] + (t.to[1] - t.from[1]) * k];
          [ox, oy] = auOffset(p, C.tzoom);
        } else if (C.view.station) {
          [ox, oy] = bodyOffset(C.info.stations[C.view.station].body, day, C.tzoom);
        } else {
          [ox, oy] = auOffset(manualPos(), C.tzoom);
        }
      } else if (C.follow.startsWith("craft:")) {
        const o = traffic.offsetOf(C.follow.slice(6), day, now);
        if (o) [ox, oy] = o.map((x) => x * C.tzoom / C.zoom);
        else C.follow = null;
      } else if (body(C.follow)) {
        [ox, oy] = bodyOffset(C.follow, day, C.tzoom);
      }
      C.tpanX = -ox; C.tpanY = -oy;
    }

    if (C.drag && C.drag[4]) {
      C.panX = C.tpanX; C.panY = C.tpanY;
    } else {
      const f = reduced() ? 1 : 1 - Math.exp(-dt * 12);
      C.zoom = Math.exp(Math.log(C.zoom) + (Math.log(C.tzoom) - Math.log(C.zoom)) * f);
      C.panX += (C.tpanX - C.panX) * f;
      C.panY += (C.tpanY - C.panY) * f;
    }
  }

  function drawBelts(cx, cy, day, w, h) {
    // Main asteroid belt (2.1 to 3.3 AU)
    const [bi, bo] = C.info.belt;
    g.save();
    g.beginPath(); g.arc(cx, cy, R(bo), 0, Math.PI * 2); g.arc(cx, cy, R(bi), 0, Math.PI * 2, true);
    g.fillStyle = "rgba(255,190,90,.045)"; g.fill();
    g.fillStyle = "rgb(220,192,145)";
    for (let i = 0; i < BELT_ROCKS.length; i++) {
      const rk = BELT_ROCKS[i];
      const a = bi + (bo - bi) * rk.u;
      const th = rk.a0 + day * rk.rate;
      const r = a * (1 - rk.ecc * rk.ecc) / (1 + rk.ecc * Math.cos(th - rk.w));
      const rr = R(r);
      const px = cx + rr * Math.cos(th), py = cy + rr * Math.sin(th);
      if (px < -4 || py < -4 || px > w + 4 || py > h + 4) continue;
      g.globalAlpha = rk.alpha;
      g.fillRect(px, py, rk.sz, rk.sz);
    }
    // Jupiter Trojans (L4 and L5 Lagrange clouds, 60 deg ahead and behind Jupiter)
    const jup = body("jupiter");
    if (jup) {
      const jp = auPos("jupiter", day);
      const ja = Math.atan2(jp[1], jp[0]);
      const jr = Math.hypot(jp[0], jp[1]);
      g.fillStyle = "rgb(205,180,145)";
      for (let i = 0; i < TROJANS.length; i++) {
        const tr = TROJANS[i];
        const th = ja + tr.side * (Math.PI / 3) + tr.da;
        const rr = R(jr + tr.dr);
        const px = cx + rr * Math.cos(th), py = cy + rr * Math.sin(th);
        if (px < -4 || py < -4 || px > w + 4 || py > h + 4) continue;
        g.globalAlpha = tr.alpha;
        g.fillRect(px, py, tr.sz, tr.sz);
      }
    }
    // Kuiper belt (30 to 50 AU)
    const [ki, ko] = C.info.kuiper || [30, 50];
    g.globalAlpha = 1;
    g.beginPath(); g.arc(cx, cy, R(ko), 0, Math.PI * 2); g.arc(cx, cy, R(ki), 0, Math.PI * 2, true);
    g.fillStyle = "rgba(130,175,235,.04)"; g.fill();
    g.fillStyle = "rgb(165,205,245)";
    for (let i = 0; i < KUIPER_ROCKS.length; i++) {
      const rk = KUIPER_ROCKS[i];
      const a = ki + (ko - ki) * rk.u;
      const th = rk.a0 + day * rk.rate;
      const r = a * (1 - rk.ecc * rk.ecc) / (1 + rk.ecc * Math.cos(th - rk.w));
      const rr = R(r);
      const px = cx + rr * Math.cos(th), py = cy + rr * Math.sin(th);
      if (px < -4 || py < -4 || px > w + 4 || py > h + 4) continue;
      g.globalAlpha = rk.alpha;
      g.fillRect(px, py, rk.sz, rk.sz);
    }
    g.restore();
  }

  // R1, R5: strain zones, dashed in their colour; faint once the ship is covered.
  function drawStrains(cx, cy, day) {
    const strains = C.info.strains || {};
    const cover = (C.view && C.view.ship.strain_cover) || {};
    g.save();
    g.setLineDash([4, 6]);
    g.lineWidth = 1;
    const used = {}; // strains sharing a ring stack their labels
    for (const [id, st] of Object.entries(strains)) {
      const m = cover[id] === undefined ? 1 : cover[id];
      g.globalAlpha = m === 0 ? 0.12 : m < 1 ? 0.3 : 0.5;
      g.strokeStyle = g.fillStyle = st.colour;
      let lx, ly;
      if (st.near_body) {
        const [bx, by] = bodyScreen(st.near_body, day);
        const rr = moonPx(st.radius_au);
        g.beginPath(); g.arc(bx, by, rr, 0, Math.PI * 2); g.stroke();
        lx = bx + rr * 0.72; ly = by - rr * 0.72;
      } else {
        for (const au of [st.inside_au, st.outside_au]) {
          if (au == null) continue;
          g.beginPath(); g.arc(cx, cy, R(au), 0, Math.PI * 2); g.stroke();
        }
        const edge = st.outside_au != null ? st.outside_au : st.inside_au;
        lx = cx + R(edge) * 0.71; ly = cy - R(edge) * 0.71;
      }
      const key = `${Math.round(lx)},${Math.round(ly)}`;
      const n = used[key] = (used[key] || 0) + 1;
      if (C.zoom > 0.5) labels.add([{ text: (m === 0 ? `${st.name} ✓` : st.name).toUpperCase(), fill: hexA(st.colour, m === 0 ? 0.45 : 0.8), font: "600 9.5px system-ui, sans-serif", size: 10, spacing: "1.2px" }], lx, ly + (n - 1) * 13, 4, 5, ["right", "above", "left"]);
    }
    g.restore();
  }

  function traceEllipticalOrbit(b, day) {
    const pts = C.idx && C.idx.orbitSamples.get(b.id);
    if (pts) {
      g.beginPath();
      if (b.parent) {
        const pOff = bodyScreen(b.parent, day);
        const px = pOff[0], py = pOff[1];
        const s = moonPx(b.orbit) / b.orbit;
        for (let i = 0; i < pts.length; i += 2) {
          const sx = px + pts[i] * s, sy = py + pts[i + 1] * s;
          if (i === 0) g.moveTo(sx, sy);
          else g.lineTo(sx, sy);
        }
      } else {
        const [cx, cy] = centre();
        const base = baseR();
        for (let i = 0; i < pts.length; i += 2) {
          const dx = pts[i], dy = pts[i + 1];
          const r = Math.hypot(dx, dy);
          let sx = cx, sy = cy;
          if (r >= 1e-9) {
            const k = (base * radialUnit(r)) / r;
            sx = cx + dx * k; sy = cy + dy * k;
          }
          if (i === 0) g.moveTo(sx, sy);
          else g.lineTo(sx, sy);
        }
      }
      g.closePath();
      return;
    }
    const steps = b.parent ? 48 : b.kind === "comet" ? 160 : 96;
    const pOff = b.parent ? bodyScreen(b.parent, day) : null;
    const s = b.parent ? moonPx(b.orbit) / b.orbit : 0;
    g.beginPath();
    for (let i = 0; i <= steps; i++) {
      const E = (i / steps) * Math.PI * 2;
      const [dx, dy] = ellipseLocal(b, E);
      const pt = b.parent ? [pOff[0] + dx * s, pOff[1] + dy * s] : toScreen([dx, dy]);
      if (i === 0) g.moveTo(pt[0], pt[1]);
      else g.lineTo(pt[0], pt[1]);
    }
    g.closePath();
  }

  function drawOrbitWake(b, day) {
    if (b.parent || !b.orbit) return;
    const dir = b.retrograde ? -1 : 1;
    const E0 = bodyAnomaly(b, day);
    const span = b.kind === "comet" ? 0.35 : 0.6;
    const segs = 16;
    for (let i = 0; i < segs; i++) {
      const k0 = i / segs, k1 = (i + 1) / segs;
      const p0 = toScreen(ellipseLocal(b, E0 - dir * span * k0));
      const p1 = toScreen(ellipseLocal(b, E0 - dir * span * k1));
      g.strokeStyle = hexA(b.colour, 0.34 * (1 - k0));
      g.lineWidth = 1.6 * (1 - k0 * 0.5);
      g.beginPath(); g.moveTo(p0[0], p0[1]); g.lineTo(p1[0], p1[1]); g.stroke();
    }
  }

  function drawScaleBar() {
    const [x0, , x1, y1] = mapBox();
    // Pick a clean AU length whose screen width near 1 AU sits nicely around 60–140 px.
    const pxPerAu = R(1.5) - R(0.5);
    const candidates = [0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20];
    let au = 1;
    for (const c of candidates) {
      if (c * pxPerAu >= 54) { au = c; break; }
    }
    const px = clamp(au * pxPerAu, 36, 150);
    const bx = x1 - px - 18, by = y1 - 18;
    g.save();
    g.strokeStyle = "rgba(180,205,240,.55)"; g.lineWidth = 1.2;
    g.beginPath();
    g.moveTo(bx, by - 4); g.lineTo(bx, by); g.lineTo(bx + px, by); g.lineTo(bx + px, by - 4);
    g.stroke();
    g.font = "600 9.5px system-ui, sans-serif"; g.textAlign = "right"; g.fillStyle = "rgba(195,215,245,.7)";
    g.letterSpacing = "1px";
    g.fillText(`~${au} AU · COMPRESSED SCALE`, bx + px, by - 7);
    g.letterSpacing = "0px";
    g.restore();
  }

  function draw(now) {
    sysRaf = 0;
    if (!C.open || document.hidden) return;
    scheduleDraw();
    if (!C.info || !C.view) return;
    if (C.anim && now - C.anim.start >= C.anim.ms) { const done = C.anim.done; C.anim = null; if (done) done(); }
    stepClock(now);
    if (C.colony) return;
    const day = dayNow(now);
    stepCamera(now, day);
    const w = W(), h = H();
    g.clearRect(0, 0, w, h);
    const [cx, cy] = centre();
    const rcx = Math.round(cx), rcy = Math.round(cy);
    if (!bgGrad || bgGrad.w !== w || bgGrad.h !== h || bgGrad.cx !== rcx || bgGrad.cy !== rcy) {
      const grad = g.createRadialGradient(cx, cy, 10, cx, cy, Math.max(w, h) * 1.2);
      grad.addColorStop(0, "#0f1730"); grad.addColorStop(0.55, "#070c1a"); grad.addColorStop(1, "#02040a");
      bgGrad = { w, h, cx: rcx, cy: rcy, grad };
    }
    g.fillStyle = bgGrad.grad; g.fillRect(0, 0, w, h);
    drawNebula(g, w, h, C.panX, C.panY);
    for (let bi = 0; bi < starBuckets.length; bi++) {
      const bucket = starBuckets[bi];
      g.fillStyle = bucket.style;
      const list = bucket.list;
      for (let si = 0; si < list.length; si++) {
        const st = list[si];
        const px = ((st[0] * w + C.panX * st[3]) % w + w) % w;
        const py = ((st[1] * h + C.panY * st[3]) % h + h) % h;
        g.globalAlpha = st[2];
        g.fillRect(px, py, st[4], st[4]);
      }
    }
    g.globalAlpha = 1;

    frameAu.clear();
    frameScr.clear();
    frameDay = day;
    try {
      drawBelts(cx, cy, day, w, h);
      drawStrains(cx, cy, day);

      // elliptical orbits
      const activeBody = C.hoverBody || (C.sel && C.info.stations[C.sel].body);
      for (const b of C.info.bodies) {
        if (!b.orbit) continue;
        const hasStation = !!stationAt(b.id);
        if (b.parent && !hasStation && C.zoom < 0.85 && activeBody !== b.id && activeBody !== b.parent) continue;
        const hot = activeBody === b.id;
        traceEllipticalOrbit(b, day);
        if (hot) {
          g.strokeStyle = hexA(b.colour, 0.72);
          g.lineWidth = 1.6;
        } else if (b.kind === "hulk") {
          g.strokeStyle = "rgba(160,170,190,.16)";
          g.lineWidth = 1;
        } else if (b.kind === "comet") {
          g.strokeStyle = "rgba(140,215,255,.16)";
          g.lineWidth = 1;
        } else if (b.kind === "dwarf") {
          g.strokeStyle = "rgba(155,175,210,.13)";
          g.lineWidth = 0.9;
        } else if (b.parent) {
          const a = clamp((C.zoom - 0.6) * 0.28, 0.08, 0.24);
          g.strokeStyle = `rgba(150,180,225,${hasStation ? Math.max(0.16, a) : a})`;
          g.lineWidth = 0.85;
        } else {
          g.strokeStyle = "rgba(145,178,230,.2)";
          g.lineWidth = 1;
        }
        g.setLineDash(b.kind === "hulk" ? [3, 5] : b.kind === "comet" ? [2, 4] : []);
        g.stroke();
        g.setLineDash([]);
        if (hot && !b.parent && (b.eccentricity || 0) >= 0.06) {
          // Mark perihelion (P) and aphelion (A) on highlighted eccentric orbits.
          for (const [E, tag] of [[0, "P"], [Math.PI, "A"]]) {
            const pt = toScreen(ellipseLocal(b, E));
            g.fillStyle = hexA(b.colour, 0.9);
            g.beginPath(); g.arc(pt[0], pt[1], 2.5, 0, Math.PI * 2); g.fill();
            g.font = "600 9.5px system-ui, sans-serif"; g.textAlign = "left";
            g.fillText(tag, pt[0] + 5, pt[1] + 3);
          }
        }
        if (!b.parent && (b.kind === "planet" || b.kind === "comet" || hot)) drawOrbitWake(b, day);
      }

      // faction space
      const rad = 26 * Math.sqrt(C.zoom);
      const glowMargin = rad + 2;
      for (const [, s] of Object.entries(C.info.stations)) {
        if (!s.faction) continue;
        const p = bodyScreen(s.body, day);
        if (p[0] < -glowMargin || p[0] > w + glowMargin || p[1] < -glowMargin || p[1] > h + glowMargin) continue;
        const f = C.info.factions[s.faction];
        const gr = g.createRadialGradient(p[0], p[1], 2, p[0], p[1], rad);
        gr.addColorStop(0, hexA(f.colour, 0.16)); gr.addColorStop(1, hexA(f.colour, 0));
        g.fillStyle = gr; g.beginPath(); g.arc(p[0], p[1], rad, 0, Math.PI * 2); g.fill();
      }

      traffic.draw(day, now);

    // the Sun
    const sunR = 28 * Math.pow(C.zoom, 0.45);
    drawSun(g, cx, cy, sunR, now, reduced(), window.devicePixelRatio || 1);

    drawFreeOrbit(day, now);
    drawCourse(day, now);

    // bodies and stations
    const v = C.view;
    const dpr = window.devicePixelRatio || 1;
    const jobSites = new Set(v.jobs.map((j) => j.site));
    const jobPulse = reduced() ? 1 : 0.5 + 0.5 * Math.sin(now / 420);
    const arcTarget = v.arc ? (v.arc.held ? v.arc.site : v.arc.offer) : null;
    labels.setBlocked(blockedRects(now));
    for (const b of C.info.bodies) {
      if (b.kind === "star") continue;
      const st = stationAt(b.id);
      if (b.parent && !st && C.zoom < 0.85 && activeBody !== b.id && activeBody !== b.parent) continue;
      const p = bodyScreen(b.id, day);
      const r = bodyRadius(b);
      const margin = st ? 240 : b.kind === "planet" ? 220 : 140;
      if (p[0] < -margin || p[0] > w + margin || p[1] < -margin || p[1] > h + margin) continue;
      const toSunX = cx - p[0], toSunY = cy - p[1];
      const toSunD = Math.hypot(toSunX, toSunY) || 1;
      const sunAng = Math.atan2(toSunY, toSunX);
      labels.disc(p[0], p[1], b.rings ? r * 1.2 : r);

      if (b.rings) drawRingSystem(g, p[0], p[1], r, b.id === "uranus", true);
      if (b.kind === "hulk") {
        g.save(); g.translate(p[0], p[1]); g.rotate(day * 0.05);
        g.fillStyle = darken(b.colour, 0.25); g.fillRect(-r * 1.6, -r * 0.5, r * 3.2, r);
        g.fillStyle = b.colour; g.fillRect(-r * 0.4, -r * 1.3, r * 0.8, r * 2.6);
        g.fillStyle = "rgba(255,120,80,.7)"; g.fillRect(r * 1.2, -r * 0.2, r * 0.4, r * 0.4);
        g.restore();
      } else if (b.kind === "comet") {
        // Comet tail pointing away from the Sun, longer when nearer perihelion.
        const distAu = Math.hypot(...auPos(b.id, day));
        const tailLen = clamp(42 / Math.sqrt(Math.max(0.4, distAu)), 10, 48) * Math.pow(C.zoom, 0.4);
        const ax = -toSunX / toSunD, ay = -toSunY / toSunD;
        const tl = g.createLinearGradient(p[0], p[1], p[0] + ax * tailLen, p[1] + ay * tailLen);
        tl.addColorStop(0, "rgba(184,236,255,.75)"); tl.addColorStop(1, "rgba(184,236,255,0)");
        g.strokeStyle = tl; g.lineWidth = r * 1.4; g.lineCap = "round";
        g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(p[0] + ax * tailLen, p[1] + ay * tailLen); g.stroke();
        g.fillStyle = "#e6faff"; g.beginPath(); g.arc(p[0], p[1], r, 0, Math.PI * 2); g.fill();
      } else {
        drawWorld(g, b, p[0], p[1], r, sunAng, dpr);
      }
      if (b.rings) drawRingSystem(g, p[0], p[1], r, b.id === "uranus", false);

      const hotBody = C.hoverBody === b.id || (st && (C.hover === st[0] || C.sel === st[0]));
      const ringPad = b.rings ? r * 1.6 : r;
      const lines = [];
      let prio = 0;
      if (b.kind === "planet") {
        lines.push({ text: b.name.toUpperCase(), fill: hotBody ? "#ffffff" : "rgba(214,236,255,.94)", font: `${hotBody ? 700 : 600} 10.5px system-ui, sans-serif`, size: 11.5, spacing: "1.6px" });
        prio = 50;
      }
      if (!st) {
        const showUnstationed = b.kind !== "planet" && (
          hotBody
          || (b.kind === "dwarf" && (C.zoom <= 1.15 || C.zoom >= 1.8))
          || (b.kind === "comet" && C.zoom <= 1.6)
          || (b.kind === "moon" && C.zoom >= 2.3)
        );
        if (showUnstationed) {
          lines.push({ text: b.name, fill: hotBody ? "#fff" : "rgba(170,190,218,.72)", font: `${hotBody ? 600 : 500} ${b.kind === "moon" ? 10 : 10.5}px system-ui, sans-serif`, size: 11 });
          prio = hotBody ? 90 : b.kind === "moon" ? 10 : 15;
        }
        if (lines.length) labels.add(lines, p[0], p[1], ringPad + 6, prio, labelSides(b, p, day));
        continue;
      }
      const [sid, s] = st;
      const col = s.faction ? C.info.factions[s.faction].colour : "#9aa3b2";
      const hot = C.hover === sid || C.sel === sid;
      const d = Math.max(r + 5, 7);
      drawStationGlyph(p, d, col, hot, sid === v.station, now);
      if (jobSites.has(sid)) drawJobMarker(p, d, jobsAt(sid), jobPulse);
      if (sid === arcTarget) {
        const pulse = reduced() ? 0.6 : 0.5 + 0.5 * Math.sin(now / 300);
        g.strokeStyle = `rgba(255,215,90,${0.4 + 0.5 * pulse})`; g.lineWidth = 1.6;
        g.beginPath(); g.arc(p[0], p[1], d + 7 + pulse * 3, 0, Math.PI * 2); g.stroke();
      }
      const jobs = jobsAt(sid);
      const showLabel = hot || C.zoom > 1.35 || !b.parent || sid === arcTarget || jobSites.has(sid) || sid === v.station || (b.id === "luna" && C.zoom >= 0.9);
      if (!showLabel && !lines.length) continue;
      if (b.parent && !stationNamesBody(b, s)) lines.push({ text: b.name, fill: hot ? "#fff" : "rgba(214,232,255,.85)", font: `${hot ? 700 : 600} 10.5px system-ui, sans-serif`, size: 11 });
      if (showLabel) {
        lines.push({ text: s.name, fill: hot ? "#fff" : col, font: `${hot ? 700 : 600} 11px system-ui, sans-serif`, size: 11.5 });
        if (jobs.length) lines.push({ text: jobTag(jobs), fill: JOB_COLOUR, font: "700 10px system-ui, sans-serif", size: 10.5 });
      }
      prio = hot ? 100 : sid === arcTarget ? 95 : sid === v.station ? 85 : jobSites.has(sid) ? 75 : !b.parent ? 60 : 30;
      labels.add(lines, p[0], p[1], Math.max(d, ringPad) + 6, prio, labelSides(b, p, day), hot || sid === arcTarget);
    }
      labels.flush();
      drawShip(day, now);
      drawPolarOrbit(day, now);
      drawBurst(now);
      drawScaleBar();
      syncTicker(now);
      placeCard(now);
    } finally {
      frameDay = NaN;
    }
  }

  function drawPolarOrbit(day, now) {
    const v = C.view;
    if (!v) return;
    // Pulsing cyan telemetry brackets on bodies with active leads.
    if (v.leads && v.leads.length) {
      const pulse = 0.5 + 0.5 * Math.sin(now / 360);
      for (const ld of v.leads) {
        const p = bodyScreen(ld.body, day);
        const r = bodyRadius(body(ld.body)) + 9 + pulse * 3;
        g.save();
        g.strokeStyle = `rgba(79,225,247,${0.45 + 0.45 * pulse})`;
        g.lineWidth = 1.6;
        g.setLineDash([4, 4]);
        g.beginPath(); g.arc(p[0], p[1], r, 0, Math.PI * 2); g.stroke();
        g.restore();
      }
    }
    const orb = v.orbit;
    if (!orb || C.anim) return;
    const p = bodyScreen(orb.body, day);
    const baseR = Math.max(26, bodyRadius(body(orb.body)) + 16);
    const lowR = baseR + 18;
    const highR = baseR + 40;
    const n = orb.sectors || 6;
    const step = (Math.PI * 2) / n;
    const haz = new Set(orb.hazard_sectors || []);
    const hazCol = orb.hazard === "radiation" || orb.hazard === "solar"
      ? "rgba(255,160,64,.30)"
      : "rgba(96,210,255,.26)";
    g.save();
    for (let i = 0; i < n; i++) {
      const a0 = i * step - Math.PI / 2;
      const a1 = a0 + step;
      if (haz.has(i)) {
        g.fillStyle = hazCol;
        g.beginPath();
        g.arc(p[0], p[1], lowR, a0, a1);
        g.arc(p[0], p[1], baseR, a1, a0, true);
        g.closePath();
        g.fill();
      }
      // Sector spokes
      g.strokeStyle = "rgba(180,205,235,.25)";
      g.lineWidth = 1;
      g.beginPath();
      g.moveTo(p[0] + Math.cos(a0) * baseR, p[1] + Math.sin(a0) * baseR);
      g.lineTo(p[0] + Math.cos(a0) * highR, p[1] + Math.sin(a0) * highR);
      g.stroke();
      const mid = (a0 + a1) / 2;
      drawLabel(String(i), p[0] + Math.cos(mid) * (highR + 10), p[1] + Math.sin(mid) * (highR + 10) + 3, "rgba(190,210,235,.78)", "600 10px system-ui, sans-serif");
    }
    // Concentric High / Low orbit rings
    g.strokeStyle = "rgba(120,175,245,.45)"; g.lineWidth = 1.2;
    g.beginPath(); g.arc(p[0], p[1], lowR, 0, Math.PI * 2); g.stroke();
    g.setLineDash([4, 4]);
    g.beginPath(); g.arc(p[0], p[1], highR, 0, Math.PI * 2); g.stroke();
    g.setLineDash([]);
    // Ship marker in High Orbit over current sector
    const shipAng = (orb.sector + 0.5) * step - Math.PI / 2;
    g.fillStyle = "#ffe082";
    g.beginPath(); g.arc(p[0] + Math.cos(shipAng) * highR, p[1] + Math.sin(shipAng) * highR, 4, 0, Math.PI * 2); g.fill();
    // Telemetry arcs for hidden / narrowed signatures
    for (const t of orb.telemetry || []) {
      g.strokeStyle = t.narrowed ? "#4fe1f7" : "rgba(79,225,247,.55)";
      g.lineWidth = t.narrowed ? 3 : 2;
      for (const sec of t.sectors) {
        const a0 = sec * step - Math.PI / 2 + 0.08;
        const a1 = a0 + step - 0.16;
        g.beginPath(); g.arc(p[0], p[1], (baseR + lowR) / 2, a0, a1); g.stroke();
      }
    }
    // Pinpointed / cleared site markers
    for (const st of orb.sites || []) {
      const ang = (st.sector + 0.5) * step - Math.PI / 2;
      const sx = p[0] + Math.cos(ang) * (baseR + 6);
      const sy = p[1] + Math.sin(ang) * (baseR + 6);
      g.fillStyle = st.state === "cleared" ? "#6c7a89" : st.mode === "tactical" ? "#ff7043" : "#66d98f";
      g.beginPath();
      g.moveTo(sx, sy - 4.5); g.lineTo(sx + 4.5, sy); g.lineTo(sx, sy + 4.5); g.lineTo(sx - 4.5, sy); g.closePath();
      g.fill();
    }
    g.restore();
  }

  // ---- held jobs: a station where a job waits gets a pulsing ring, a numbered flag and a label
  const JOB_COLOUR = "#66d98f";
  const jobsAt = (sid) => (C.view ? C.view.jobs.filter((j) => j.site === sid) : []);
  function jobTag(jobs) {
    const pay = jobs.reduce((n, j) => n + j.pay, 0);
    return jobs.length === 1 ? `◆ Job: ${jobs[0].title} · ${pay} cr` : `◆ ${jobs.length} jobs · ${pay} cr`;
  }
  function jobDue(j) {
    if (j.arc) return "story job";
    const left = j.deadline - C.view.day;
    return left < 0 ? "overdue" : `by day ${j.deadline} (${left} d left)`;
  }
  function drawJobMarker(p, d, jobs, pulse) {
    g.save();
    g.strokeStyle = `rgba(102,217,143,${0.35 + 0.5 * pulse})`;
    g.lineWidth = 2;
    g.setLineDash([3, 3]);
    g.beginPath(); g.arc(p[0], p[1], d + 4 + pulse * 2, 0, Math.PI * 2); g.stroke();
    g.setLineDash([]);
    // a numbered flag above the station
    const fx = p[0], fy = p[1] - d - 13, fr = 7;
    g.strokeStyle = JOB_COLOUR; g.lineWidth = 1.2;
    g.beginPath(); g.moveTo(p[0], p[1] - d); g.lineTo(fx, fy + fr); g.stroke();
    g.fillStyle = JOB_COLOUR;
    g.beginPath(); g.moveTo(fx, fy - fr); g.lineTo(fx + fr, fy); g.lineTo(fx, fy + fr); g.lineTo(fx - fr, fy); g.closePath(); g.fill();
    g.fillStyle = "#06120b"; g.font = "800 9px system-ui, sans-serif"; g.textAlign = "center";
    g.fillText(String(jobs.length), fx, fy + 3);
    g.restore();
  }

  function stationNamesBody(b, s) {
    const bn = b.name.toLowerCase(), sn = s.name.toLowerCase();
    return sn.includes(bn) || bn.startsWith(sn);
  }

  function drawLabel(text, x, y, fill, font, align = "center") {
    g.font = font;
    g.textAlign = align;
    g.lineWidth = 3;
    g.lineJoin = "round";
    g.strokeStyle = "rgba(4,8,18,.82)";
    g.strokeText(text, x, y);
    g.fillStyle = fill;
    g.fillText(text, x, y);
  }

  // The news line in the time control; it fades in when the item changes.
  let tickerKey = "";
  function syncTicker(now) {
    const el = $("sp-ticker");
    if (!el) return;
    const n = traffic.tickerItem(now);
    const key = n ? n.key : "";
    if (key === tickerKey) return;
    tickerKey = key;
    el.innerHTML = n ? `<span class="dot" style="background:${n.colour}"></span><span class="d">Day ${n.day}</span> ${esc(n.text)}` : "";
    el.classList.remove("in"); void el.offsetWidth; el.classList.add("in");
    refreshTopH();
  }

  // A station: a faction-coloured ring with four docking ticks; the selected or hovered one gets
  // turning phosphor brackets, and the ship's own port a steady inner dot.
  function drawStationGlyph(p, d, col, hot, home, now) {
    g.save();
    g.strokeStyle = hexA(col, hot ? 1 : 0.85); g.lineWidth = hot ? 1.6 : 1.15;
    g.beginPath(); g.arc(p[0], p[1], d, 0, Math.PI * 2); g.stroke();
    g.beginPath();
    for (let i = 0; i < 4; i++) {
      const a = Math.PI / 4 + i * Math.PI / 2;
      g.moveTo(p[0] + Math.cos(a) * d, p[1] + Math.sin(a) * d);
      g.lineTo(p[0] + Math.cos(a) * (d + 3.5), p[1] + Math.sin(a) * (d + 3.5));
    }
    g.stroke();
    if (home) {
      g.fillStyle = "rgba(127,227,255,.9)";
      g.beginPath(); g.arc(p[0] + d * 0.72, p[1] - d * 0.72, 2, 0, Math.PI * 2); g.fill();
    }
    if (hot) {
      const rr = d + 7;
      const spin = reduced() ? 0 : now / 1600;
      g.strokeStyle = "rgba(127,227,255,.95)"; g.lineWidth = 1.5;
      g.shadowColor = "rgba(79,195,247,.9)"; g.shadowBlur = 8;
      for (let i = 0; i < 4; i++) {
        const a = spin + i * Math.PI / 2;
        g.beginPath(); g.arc(p[0], p[1], rr, a - 0.32, a + 0.32); g.stroke();
      }
    }
    g.restore();
  }

  // Where a body's label may go, best first: moons push away from their planet.
  function labelSides(b, p, day) {
    if (b.parent) {
      const pp = bodyScreen(b.parent, day);
      const a = Math.atan2(p[1] - pp[1], p[0] - pp[0]);
      return [`out:${a}`, `out:${a + 0.6}`, `out:${a - 0.6}`, "below", "above"];
    }
    return b.kind === "planet" ? ["left", "right", "below", "above"] : ["below", "right", "left", "above"];
  }

  // The panels over the map, so labels keep clear of them; read from the page now and then.
  let blockCache = { t: -1e9, rects: [] };
  function blockedRects(now) {
    if (now - blockCache.t < 300) return blockCache.rects;
    const rects = [];
    for (const id of ["space-side", "space-nav", "space-time", "space-story", "space-course", "space-flash"]) {
      const el = $(id);
      if (!el || el.hidden || !el.offsetParent) continue;
      const r = el.getBoundingClientRect();
      if (r.width && r.height) rects.push([r.left - 4, r.top - 4, r.right + 4, r.bottom + 4]);
    }
    rects.push([0, 0, W(), topH() + 2]);
    blockCache = { t: now, rects };
    return rects;
  }

  function drawFreeOrbit(day, now) {
    const v = C.view;
    if (!v || !v.free_flight || C.anim) return;
    const pos = C.manual ? C.manual.pos : v.free_flight.pos;
    const vel = C.manual ? C.manual.vel : v.free_flight.vel;
    const el = orbitalElementsLocal(pos, vel);
    const orb = C.info.orbital;
    g.save();
    if (!el.escaped && el.a && el.a > 0 && el.e < 0.995) {
      // Predicted closed Keplerian ellipse
      const cw = Math.cos(el.periapsis_arg), sw = Math.sin(el.periapsis_arg);
      const bSemi = el.a * Math.sqrt(Math.max(0, 1 - el.e * el.e));
      const steps = 128;
      g.beginPath();
      for (let i = 0; i <= steps; i++) {
        const E = (i / steps) * Math.PI * 2;
        const x0 = el.a * (Math.cos(E) - el.e);
        const y0 = bSemi * Math.sin(E);
        const pt = toScreen([x0 * cw - y0 * sw, x0 * sw + y0 * cw]);
        if (i === 0) g.moveTo(pt[0], pt[1]);
        else g.lineTo(pt[0], pt[1]);
      }
      g.closePath();
      g.strokeStyle = "rgba(79,225,247,.58)";
      g.lineWidth = 1.6;
      g.setLineDash([5, 4]);
      g.stroke();
      g.setLineDash([]);

      // Perihelion (Pe) and Aphelion (Ap) markers
      const pePt = toScreen([el.perihelion * cw, el.perihelion * sw]);
      const apPt = toScreen([-el.aphelion * cw, -el.aphelion * sw]);
      const peHot = el.perihelion <= orb.sun_danger_au;
      g.fillStyle = peHot ? "#ff6b6b" : "#4fe1f7";
      g.beginPath(); g.arc(pePt[0], pePt[1], 3.2, 0, Math.PI * 2); g.fill();
      g.font = "600 10px system-ui, sans-serif"; g.textAlign = "left";
      g.fillText(`Pe ${el.perihelion.toFixed(2)} AU`, pePt[0] + 6, pePt[1] + 3);
      g.fillStyle = "#8eeeff";
      g.beginPath(); g.arc(apPt[0], apPt[1], 3.2, 0, Math.PI * 2); g.fill();
      g.fillText(`Ap ${el.aphelion.toFixed(2)} AU`, apPt[0] + 6, apPt[1] + 3);
    } else if (el.escaped && el.h !== 0) {
      // Predicted hyperbolic solar-escape trajectory
      const pSemi = (el.h * el.h) / orb.solar_mu;
      const maxCos = -1 / Math.max(1.001, el.e);
      const maxNu = Math.acos(clamp(maxCos + 0.04, -0.99, 0.99));
      const cw = Math.cos(el.periapsis_arg), sw = Math.sin(el.periapsis_arg);
      const steps = 96;
      g.beginPath();
      let started = false;
      for (let i = 0; i <= steps; i++) {
        const nu = -maxNu + (2 * maxNu * i) / steps;
        const r = pSemi / (1 + el.e * Math.cos(nu));
        if (r <= 0 || r > 55) continue;
        const x0 = r * Math.cos(nu), y0 = r * Math.sin(nu);
        const pt = toScreen([x0 * cw - y0 * sw, x0 * sw + y0 * cw]);
        if (!started) { g.moveTo(pt[0], pt[1]); started = true; }
        else g.lineTo(pt[0], pt[1]);
      }
      g.strokeStyle = "rgba(255,195,95,.65)";
      g.lineWidth = 1.6;
      g.setLineDash([6, 4]);
      g.stroke();
      g.setLineDash([]);
    }

    // Pulsing green docking rings around stations within docking range
    const apps = localApproaches(pos, vel, day);
    const pulse = 0.5 + 0.5 * Math.sin(now / 260);
    for (const ap of apps) {
      if (!ap.in_range || ap.refused) continue;
      const sp = stationScreen(ap.id, day);
      g.strokeStyle = ap.can_dock ? `rgba(102,217,143,${0.45 + 0.45 * pulse})` : `rgba(255,183,77,${0.45 + 0.35 * pulse})`;
      g.lineWidth = 2;
      g.beginPath(); g.arc(sp[0], sp[1], 14 + pulse * 5, 0, Math.PI * 2); g.stroke();
    }
    g.restore();
  }

  function drawCourse(day, now) {
    const v = C.view;
    const t = C.anim ? C.anim.transit : v.transit;
    if (t) {
      const endsT = courseEnds(t.from, t.to, t.depart_day, t.origin, t.dest, t.depart_day + t.days);
      g.strokeStyle = "rgba(79,195,247,.75)"; g.lineWidth = 1.6; g.setLineDash([]);
      g.beginPath();
      for (let i = 0; i <= 40; i++) {
        const p = coursePoint(t.from, t.to, i / 40, endsT);
        if (i) g.lineTo(p[0], p[1]);
        else g.moveTo(p[0], p[1]);
      }
      g.stroke();
    }
    if ((!v.station && !v.free_flight) || !C.autopilot || C.anim) return;
    // the chosen course, or a faint preview of the one under the pointer
    const preview = !C.sel && C.hover && C.hover !== v.station;
    const target = C.sel || (preview ? C.hover : null);
    if (!target) return;
    const r = C.routes.find((x) => x.dest === target && x.throttle === (preview ? "cruise" : C.throttle));
    if (!r) return;
    const n = 48;
    const endsR = courseEnds(r.from, r.to, day, v.station, r.dest, r.arrive);
    g.save();
    const pts = [];
    for (let i = 0; i <= n; i++) pts.push(coursePoint(r.from, r.to, i / n, endsR));
    if (!preview) {
      // a soft glow under the line, and chevrons flowing towards the target
      g.strokeStyle = "rgba(79,195,247,.16)"; g.lineWidth = 7; g.lineCap = "round";
      g.beginPath(); pts.forEach((q, i) => (i ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1]))); g.stroke();
      const flow = reduced() ? 0.5 : (now / (C.throttle === "burn" ? 900 : 1700)) % 1;
      g.fillStyle = "rgba(200,240,255,.85)";
      for (let c = 0; c < 6; c++) {
        const k = (c + flow) / 6;
        const i = Math.min(n - 1, Math.floor(k * n));
        const a = pts[i], q = pts[i + 1];
        const ang = Math.atan2(q[1] - a[1], q[0] - a[0]);
        const x = a[0] + (q[0] - a[0]) * (k * n - i), y = a[1] + (q[1] - a[1]) * (k * n - i);
        g.save(); g.translate(x, y); g.rotate(ang);
        g.globalAlpha = Math.sin(k * Math.PI);
        g.beginPath(); g.moveTo(4, 0); g.lineTo(-3, -3.5); g.lineTo(-1, 0); g.lineTo(-3, 3.5); g.closePath(); g.fill();
        g.restore();
      }
      g.globalAlpha = 1;
    }
    g.globalAlpha = preview ? 0.4 : 1;
    g.lineWidth = preview ? 1.5 : 2; g.setLineDash([6, 5]); g.lineDashOffset = -now / (C.throttle === "burn" && !preview ? 30 : 60);
    let prevX = 0, prevY = 0;
    for (let i = 0; i <= n; i++) {
      const k = i / n;
      const p = pts[i];
      if (i > 0) {
        const dk = v.day + k * r.days;
        const seg = r.segments.find((s) => s.day >= dk) || { region: "open", faction: null };
        g.strokeStyle = seg.region === "faction" && seg.faction ? hexA(C.info.factions[seg.faction].colour, 0.95) : REGION_COLOUR[seg.region] || REGION_COLOUR.open;
        g.beginPath(); g.moveTo(prevX, prevY); g.lineTo(p[0], p[1]); g.stroke();
      }
      prevX = p[0]; prevY = p[1];
    }
    g.setLineDash([]);
    // where the target will be when you arrive
    const ghost = stationScreen(r.dest, r.arrive);
    g.strokeStyle = "rgba(255,255,255,.7)"; g.lineWidth = 1;
    g.beginPath(); g.arc(ghost[0], ghost[1], 9, 0, Math.PI * 2); g.stroke();
    if (!preview) {
      // a lock-on ring that tightens round the arrival point
      const k = (now / 900) % 1;
      g.strokeStyle = `rgba(79,195,247,${0.8 * (1 - k)})`; g.lineWidth = 1.5;
      g.beginPath(); g.arc(ghost[0], ghost[1], 26 - 15 * k, 0, Math.PI * 2); g.stroke();
    }
    g.font = "600 11px system-ui, sans-serif"; g.textAlign = "left"; g.fillStyle = "#fff";
    g.fillText(`day ${r.arrive}`, ghost[0] + 12, ghost[1] - 8);
    g.restore();
  }

  // a flare where the ship lit its engine
  function drawBurst(now) {
    const b = C.burst;
    if (!b) return;
    const k = (now - b.start) / 700;
    if (k >= 1) { C.burst = null; return; }
    g.strokeStyle = `rgba(255,190,110,${1 - k})`; g.lineWidth = 3 * (1 - k);
    g.beginPath(); g.arc(b.x, b.y, 6 + 40 * ease(k), 0, Math.PI * 2); g.stroke();
    g.fillStyle = `rgba(255,230,180,${0.6 * (1 - k)})`;
    g.beginPath(); g.arc(b.x, b.y, 10 * (1 - k), 0, Math.PI * 2); g.fill();
  }

  function drawShip(day, now) {
    const v = C.view;
    let p, ang = -Math.PI / 2;
    let thrustDir = 0, burning = false;
    const t = C.anim ? C.anim.transit : v.transit;
    const ff = !t && v.free_flight;
    if (t) {
      const k = C.anim ? C.anim.k0 + (C.anim.k1 - C.anim.k0) * ease((now - C.anim.start) / C.anim.ms) : t.progress / t.days;
      p = courseScreen(t.from, t.to, k, t.depart_day, 0, t.origin, t.dest, t.depart_day + t.days);
      const q = courseScreen(t.from, t.to, Math.min(1, k + 0.01), t.depart_day, 0, t.origin, t.dest, t.depart_day + t.days);
      ang = Math.atan2(q[1] - p[1], q[0] - p[0]);
      thrustDir = 1;
    } else if (ff) {
      const pos = C.manual ? C.manual.pos : ff.pos;
      const vel = C.manual ? C.manual.vel : ff.vel;
      const heading = C.manual ? C.manual.heading : ff.heading;
      p = toScreen(pos);
      ang = auDirScreenAngle(pos, heading);
      thrustDir = C.manual ? C.manual.thrusting : 0;
      burning = !!(C.manual && C.manual.burning);
      // Prograde & retrograde ticks around the ship in free flight
      if (Math.hypot(vel[0], vel[1]) > 1e-9) {
        const proAng = auDirScreenAngle(pos, Math.atan2(vel[1], vel[0]));
        const retAng = proAng + Math.PI;
        const rad = 22;
        g.save();
        g.strokeStyle = "rgba(102,217,143,.75)"; g.lineWidth = 1.3;
        g.beginPath(); g.arc(p[0] + Math.cos(proAng) * rad, p[1] + Math.sin(proAng) * rad, 3.2, 0, Math.PI * 2); g.stroke();
        g.strokeStyle = "rgba(255,183,77,.7)";
        const rx = p[0] + Math.cos(retAng) * rad, ry = p[1] + Math.sin(retAng) * rad;
        g.beginPath(); g.moveTo(rx - 3, ry - 3); g.lineTo(rx + 3, ry + 3); g.moveTo(rx + 3, ry - 3); g.lineTo(rx - 3, ry + 3); g.stroke();
        g.restore();
      }
    } else if (v.station) {
      const o = dockOrbit(v.station, day, now);
      p = o.p;
      ang = o.a - Math.PI / 2; // nose along the direction of travel
      // a faint ring for the parking orbit
      g.save();
      g.strokeStyle = "rgba(79,195,247,.18)"; g.lineWidth = 1; g.setLineDash([2, 5]);
      g.beginPath(); g.arc(o.c[0], o.c[1], o.rad, 0, Math.PI * 2); g.stroke();
      g.restore();
    } else return;
    if ((C.anim && C.anim.transit) || (ff && C.speed > 0)) {
      const last = C.trail[C.trail.length - 1];
      if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > 2.5) {
        C.trail.push([p[0], p[1], thrustDir !== 0]);
        if (C.trail.length > 90) C.trail.shift();
      }
    } else if (!ff) {
      C.trail.length = 0;
    }
    C.trail.forEach((q, i) => {
      const a = i / C.trail.length;
      g.fillStyle = q[2]
        ? `rgba(255,${150 + 80 * a},${80 + 120 * a},${0.55 * a})`
        : `rgba(110,${195 + 45 * a},255,${0.32 * a})`;
      g.beginPath(); g.arc(q[0], q[1], 0.6 + (q[2] ? 2 : 1.3) * a, 0, Math.PI * 2); g.fill();
    });
    g.save(); g.translate(p[0], p[1]); g.rotate(ang);
    const glow = g.createRadialGradient(0, 0, 0, 0, 0, 14);
    glow.addColorStop(0, ff && !C.autopilot ? "rgba(255,195,95,.55)" : "rgba(79,195,247,.55)");
    glow.addColorStop(1, "rgba(79,195,247,0)");
    g.fillStyle = glow; g.beginPath(); g.arc(0, 0, 14, 0, Math.PI * 2); g.fill();
    g.fillStyle = "#e8f6ff"; g.strokeStyle = ff && !C.autopilot ? "#ffb74d" : "#4fc3f7"; g.lineWidth = 1.2;
    g.beginPath(); g.moveTo(8, 0); g.lineTo(-6, -5); g.lineTo(-3, 0); g.lineTo(-6, 5); g.closePath(); g.fill(); g.stroke();
    if (thrustDir > 0) {
      const flame = (C.anim || ff) ? (burning ? 16 : 10) + 4 * Math.sin(now / 35) : 2.2;
      const fl = g.createLinearGradient(-5, 0, -5 - flame, 0);
      if (burning) {
        fl.addColorStop(0, "rgba(255,240,185,.98)"); fl.addColorStop(1, "rgba(255,95,30,0)");
      } else {
        fl.addColorStop(0, t ? "rgba(255,235,180,.95)" : "rgba(180,240,255,.95)");
        fl.addColorStop(1, t ? "rgba(255,120,40,0)" : "rgba(79,195,247,0)");
      }
      g.fillStyle = fl; g.beginPath(); g.moveTo(-4, -2.5); g.lineTo(-5 - flame, 0); g.lineTo(-4, 2.5); g.closePath(); g.fill();
    } else if (thrustDir < 0) {
      const flame = (burning ? 10 : 6) + 2.5 * Math.sin(now / 35);
      const fl = g.createLinearGradient(8, 0, 8 + flame, 0);
      fl.addColorStop(0, "rgba(255,220,160,.9)"); fl.addColorStop(1, "rgba(255,140,60,0)");
      g.fillStyle = fl; g.beginPath(); g.moveTo(7, -2); g.lineTo(8 + flame, 0); g.lineTo(7, 2); g.closePath(); g.fill();
    }
    g.restore();
  }

  // ---- input -----------------------------------------------------------------------------
  function stationUnder(x, y) {
    if (!C.view) return null;
    const day = currentDay();
    let best = null;
    for (const [sid, s] of Object.entries(C.info.stations)) {
      const p = stationScreen(sid, day);
      const b = body(s.body);
      const d = Math.hypot(p[0] - x, p[1] - y);
      if (d < bodyRadius(b) + 11 && (!best || d < best[1])) best = [sid, d];
    }
    return best && best[0];
  }
  function bodyUnder(x, y) {
    if (!C.view || !C.info) return null;
    const day = currentDay();
    let best = null;
    for (const b of C.info.bodies) {
      const st = stationAt(b.id);
      if (b.parent && !st && C.zoom < 0.85) continue;
      const p = bodyScreen(b.id, day);
      const hitR = b.kind === "star" ? 18 * Math.pow(C.zoom, 0.45) : bodyRadius(b) + 9;
      const d = Math.hypot(p[0] - x, p[1] - y);
      if (d < hitR && (!best || d < best[1])) best = [b.id, d];
    }
    return best && best[0];
  }
  canvas.addEventListener("mousemove", (ev) => {
    if (C.drag) {
      const dx = ev.clientX - C.drag[0], dy = ev.clientY - C.drag[1];
      if (!C.drag[4] && Math.hypot(dx, dy) > 4) {
        C.drag[4] = true;
        C.follow = null;
        canvas.style.cursor = "grabbing";
        tip(null);
      }
      if (C.drag[4]) {
        C.tpanX = C.drag[2] + dx;
        C.tpanY = C.drag[3] + dy;
      }
      return;
    }
    const sid = stationUnder(ev.clientX, ev.clientY);
    const craft = sid ? null : traffic.under(ev.clientX, ev.clientY);
    const bid = sid ? C.info.stations[sid].body : craft ? null : bodyUnder(ev.clientX, ev.clientY);
    if (sid && sid !== C.hover) sfx.campaign("map_hover");
    C.hover = sid;
    C.hoverBody = bid;
    C.hoverCraft = craft;
    canvas.style.cursor = sid || bid || craft ? "pointer" : "grab";
    if (craft) tipCraft(craft, ev.clientX, ev.clientY);
    else tip(sid, bid, ev.clientX, ev.clientY);
  });
  canvas.addEventListener("mouseleave", () => { C.hover = null; C.hoverBody = null; C.hoverCraft = null; tip(null); });
  canvas.addEventListener("mousedown", (ev) => {
    if (ev.button === 0 || ev.button === 1 || ev.button === 2) {
      C.drag = [ev.clientX, ev.clientY, C.tpanX, C.tpanY, false];
    }
  });
  window.addEventListener("mouseup", () => {
    if (C.drag && C.drag[4]) C.justDragged = true;
    C.drag = null;
    if (C.open) canvas.style.cursor = C.hover || C.hoverBody ? "pointer" : "grab";
  });
  canvas.addEventListener("contextmenu", (ev) => ev.preventDefault());
  canvas.addEventListener("click", (ev) => {
    if (C.justDragged) { C.justDragged = false; return; }
    const sid = stationUnder(ev.clientX, ev.clientY);
    if (sid) {
      if (C.anim || C.busy) return;
      if (C.view.free_flight && !C.autopilot) {
        const day = currentDay();
        const pos = C.manual ? C.manual.pos : C.view.free_flight.pos;
        const vel = C.manual ? C.manual.vel : C.view.free_flight.vel;
        const ap = localApproaches(pos, vel, day).find((x) => x.id === sid);
        if (ap && ap.can_dock) return dockAt(sid);
        focusBody(C.info.stations[sid].body);
        return;
      }
      if (!C.view.station && !C.view.free_flight && !C.view.orbit) return;
      if (sid === C.sel) return engage(); // click the chosen station again to go
      selectDest(sid === C.view.station ? null : sid);
      return;
    }
    const craft = traffic.under(ev.clientX, ev.clientY);
    if (craft) {
      C.follow = `craft:${craft.id}`;
      flash(`Following ${craft.name}. Drag the map to let go.`);
      return;
    }
    const bid = bodyUnder(ev.clientX, ev.clientY);
    if (bid) {
      const b = body(bid);
      if (b.kind !== "star") {
        focusBody(bid, Math.max(C.tzoom, b.kind === "planet" ? 2.4 : b.kind === "moon" ? 3.8 : 1.4));
        if (b.surveyable && !C.anim && !C.busy && (C.view.station || C.view.orbit || C.view.free_flight)) {
          C.selBody = bid;
          side();
        }
      }
    }
  });
  canvas.addEventListener("dblclick", (ev) => {
    const sid = stationUnder(ev.clientX, ev.clientY);
    const bid = sid ? C.info.stations[sid].body : bodyUnder(ev.clientX, ev.clientY);
    if (bid) {
      focusBody(bid);
    } else {
      zoomBy(1.75, ev.clientX, ev.clientY);
    }
  });
  canvas.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    zoomBy(ev.deltaY < 0 ? 1.18 : 1 / 1.18, ev.clientX, ev.clientY);
  }, { passive: false });
  touchGestures(canvas, {
    enabled: () => C.open && !!C.view,
    pan(dx, dy) {
      C.follow = null;
      C.tpanX += dx;
      C.tpanY += dy;
      tip(null);
    },
    zoom: (f, x, y) => zoomBy(f, x, y),
    longPress(x, y) {
      // stands in for hovering: show what is under the finger
      const sid = stationUnder(x, y);
      const craft = sid ? null : traffic.under(x, y);
      if (craft) return tipCraft(craft, x, y);
      const bid = sid ? C.info.stations[sid].body : bodyUnder(x, y);
      tip(sid, bid, x, y);
    },
  });
  window.addEventListener("keydown", (ev) => {
    if (!C.open || anyDialogOpen() || ev.target.closest("input, select, textarea")) return;
    if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "w", "a", "s", "d", "Shift", "=", "-"].includes(heldKey(ev))) {
      keys.add(heldKey(ev));
      if (ev.key.startsWith("Arrow")) ev.preventDefault();
    }
    if (ev.key === " " && !ev.target.closest("button")) { ev.preventDefault(); togglePause(); }
    if (ev.key === "[") { ev.preventDefault(); stepSpeed(-1); }
    if (ev.key === "]") { ev.preventDefault(); stepSpeed(1); }
    if (ev.key === "Escape") selectDest(null);
    if (ev.key === "Enter" && C.sel) { ev.preventDefault(); engage(); }
    if ((ev.key === "b" || ev.key === "B") && C.sel) setThrottle(C.throttle === "burn" ? "cruise" : "burn");
    if (ev.key === "g" || ev.key === "G") { ev.preventDefault(); toggleAutopilot(); }
    if ((ev.key === "e" || ev.key === "E") && C.view && C.view.free_flight) {
      const pos = C.manual ? C.manual.pos : C.view.free_flight.pos;
      const vel = C.manual ? C.manual.vel : C.view.free_flight.vel;
      const can = localApproaches(pos, vel, currentDay()).find((x) => x.can_dock);
      if (can) { ev.preventDefault(); dockAt(can.id); }
    }
    if ((ev.key === "z" || ev.key === "Z") && C.manual && !C.autopilot) setSas("prograde");
    if ((ev.key === "x" || ev.key === "X") && C.manual && !C.autopilot) setSas("retrograde");
    if ((ev.key === "c" || ev.key === "C") && C.manual && !C.autopilot) setSas("free");
    if (ev.key === "0") setPreset("full");
    if (ev.key === "1") setPreset("inner");
    if (ev.key === "2") setPreset("belt");
    if (ev.key === "3") setPreset("giants");
    if (ev.key === "4") setPreset("outer");
    if (ev.key === "f" || ev.key === "F" || ev.key === "Home") focusShip();
  });
  window.addEventListener("keyup", (ev) => keys.delete(heldKey(ev)));
  window.addEventListener("blur", () => keys.clear());

  document.querySelectorAll("#space-nav [data-view]").forEach((btn) => {
    btn.onclick = () => { ui("select"); setPreset(btn.dataset.view); };
  });
  const zInBtn = $("sp-zin"), zOutBtn = $("sp-zout");
  if (zInBtn) zInBtn.onclick = () => zoomBy(1.4);
  if (zOutBtn) zOutBtn.onclick = () => zoomBy(1 / 1.4);
  document.querySelectorAll("#space-time [data-speed]").forEach((btn) => {
    btn.onclick = () => setSpeed(parseSpeed(btn.dataset.speed));
  });
  const apBtn = $("sp-autopilot");
  if (apBtn) apBtn.onclick = () => toggleAutopilot();

  function fmtPeriod(days) {
    if (days >= 730) return `${(days / 365.256).toFixed(1)} yr`;
    if (days < 2) return `${(days * 24).toFixed(1)} hr`;
    return `${days.toFixed(days < 30 ? 1 : 0)} d`;
  }
  const KIND_LABEL = { star: "Star", planet: "Planet", moon: "Moon", dwarf: "Dwarf planet", comet: "Comet", hulk: "Derelict" };
  function tipCraft(c, x, y) {
    const el = $("space-tip");
    el.innerHTML = traffic.tipHtml(c, currentDay());
    el.hidden = false;
    el.style.left = `${Math.min(x + 16, innerWidth - 290)}px`;
    el.style.top = `${Math.min(y + 12, innerHeight - 150)}px`;
  }
  function tip(sid, bid, x, y) {
    const el = $("space-tip");
    if (!sid && !bid) { el.hidden = true; return; }
    let h = "";
    if (sid) {
      const s = C.info.stations[sid];
      const b = body(s.body);
      const f = s.faction ? C.info.factions[s.faction] : null;
      const rc = C.routes.find((r) => r.dest === sid && r.throttle === "cruise");
      const rb = C.routes.find((r) => r.dest === sid && r.throttle === "burn");
      h = `<b>${esc(s.name)}</b> <span style="color:${f ? f.colour : "#9aa3b2"}">${esc(f ? f.name : "unclaimed")}</span><br><span class="muted">${esc(b.name)}${b.parent ? ` (${esc(body(b.parent).name)})` : ""} · ${Math.hypot(...auPos(b.id, C.view.day)).toFixed(2)} AU</span>`;
      h += `<br>${s.services.length ? s.services.map((x) => SERVICE_NAME[x]).join(" · ") : "No services"}`;
      h += jobsHereHtml(sid);
      h += nextArrivalHtml(sid);
      if (sid === C.view.station) h += "<br><i>You are docked here.</i>";
      else if (sid === C.sel) { el.hidden = true; return; } // the course card already says it all
      else if (rc) {
        h += `<br>Cruise ${rc.days} d, ${rc.fuel} fuel · Burn ${rb.days} d, ${rb.fuel} fuel`;
        h += `<br>Risk ${riskWord(rc.expected_encounters)}${rc.refused ? " · <b style='color:#ff8a80'>refuses docking</b>" : ""}`;
        if (rc.strain_hull || rc.strain_fuel) h += `<br>${strainLine(rc)}`;
        if (oneWayLine(rc)) h += `<br>${oneWayLine(rc)}`;
      }
    } else {
      const b = body(bid);
      const kind = (b.retrograde ? "Retrograde " : "") + (KIND_LABEL[b.kind] || b.kind);
      h = `<b>${esc(b.name)}</b> <span class="muted">${esc(kind)}</span>`;
      if (b.orbit > 0) {
        const curAu = Math.hypot(...auPos(b.id, C.view.day));
        const orbitLine = b.parent
          ? `Orbits ${esc(body(b.parent).name)} · period ${fmtPeriod(b.period)}`
          : `${curAu.toFixed(2)} AU · period ${fmtPeriod(b.period)} · e = ${(b.eccentricity || 0).toFixed(3)}`;
        h += `<br><span class="muted">${orbitLine}</span>`;
      }
      const moons = childrenOf(b.id);
      if (moons.length) h += `<br><span class="muted">Moons: ${moons.map((m) => esc(m.name)).join(", ")}</span>`;
      if (b.note) h += `<br>${esc(b.note)}`;
      if (b.kind !== "star") h += `<br><span class="muted small">Click or double-click to focus</span>`;
    }
    el.innerHTML = h;
    el.hidden = false;
    el.style.left = `${Math.min(x + 16, innerWidth - 290)}px`;
    el.style.top = `${Math.min(y + 12, innerHeight - 150)}px`;
  }
  // W5: the next craft due at a station, from the flights the page was sent
  function nextArrivalHtml(sid) {
    const day = currentDay();
    const f = ((C.world && C.world.flights) || []).filter((x) => x.dest === sid && x.arrive >= day).sort((a, b) => a.arrive - b.arrive)[0];
    return f ? `<br><span class="small muted">Next arrival: ${esc(f.name)} from ${esc(C.info.stations[f.origin].name)}, day ${f.arrive}</span>` : "";
  }
  function jobsHereHtml(sid) {
    const jobs = jobsAt(sid);
    if (!jobs.length) return "";
    return `<div class="jobs-here"><div class="k">◆ Your job${jobs.length > 1 ? "s" : ""} here</div>${jobs.map((j) => `<div><b>${j.arc ? "★ " : ""}${esc(j.title)}</b> <span class="pay">${j.pay} cr</span><br><span class="small muted">${esc(jobDue(j))}</span></div>`).join("")}</div>`;
  }
  const riskWord = (e) => (e < 0.3 ? "low" : e < 0.9 ? "moderate" : e < 1.6 ? "high" : "very high") + ` (~${e.toFixed(1)} encounters)`;

  function selectDest(sid) {
    if (sid && sid !== C.sel) sfx.campaign("plot");
    C.sel = sid;
    tip(null);
    if (sid) {
      const rc = C.routes.find((r) => r.dest === sid && r.throttle === "cruise");
      C.throttle = rc && !rc.affordable ? "burn" : "cruise";
    }
    side();
  }
  function setThrottle(t) {
    if (t === C.throttle) return;
    C.throttle = t;
    ui("select");
    side();
  }
  // R5: what the strains on a course will cost.
  function strainLine(r) {
    const names = (r.strains || []).map((id) => C.info.strains[id].name.toLowerCase());
    const cost = [r.strain_hull ? `${r.strain_hull} hull` : "", r.strain_fuel ? `${r.strain_fuel} fuel` : ""].filter(Boolean).join(" and ");
    const warn = r.strain_fatal ? " The hull will not survive it." : r.strain_dry ? " The tank will run dry." : "";
    const col = r.strain_fatal ? "#ff8a80" : r.strain_dry ? "#ffcf6b" : "#c9a27a";
    return `<span style="color:${col}">Strain: ${esc(names.join(", "))} costs ${cost}.${warn}</span>`;
  }

  // M8 preview: arriving with too little fuel and money to leave. A warning, not a block.
  const oneWayLine = (r) =>
    r.way_out === false && !courseProblem(r)
      ? `<span style="color:#ffcf6b">One-way trip: you would arrive with ${r.arrive_fuel} fuel and ${r.arrive_credits} cr${
          C.info.stations[r.dest].services.includes("fuel") ? ", too little to leave again" : ", and nobody there sells fuel"
        }.</span>`
      : "";

  const courseProblem = (r) => (r.refused ? "They would refuse to let you dock." : !r.affordable ? `Needs ${r.fuel} fuel; you have ${C.view.ship.fuel}.` : "");
  function engage() {
    if (!C.sel || C.busy || C.anim) return;
    const r = C.routes.find((x) => x.dest === C.sel && x.throttle === C.throttle);
    const card = $("space-course");
    if (!r || courseProblem(r)) {
      ui("deny");
      card.classList.remove("shake"); void card.offsetWidth; card.classList.add("shake");
      return;
    }
    ui("place");
    const p = C.view.station ? dockOrbit(C.view.station, currentDay(), performance.now()).p : toScreen(manualPos());
    if (!reduced()) C.burst = { x: p[0], y: p[1], start: performance.now() };
    act({ type: "Travel", dest: C.sel, throttle: C.throttle });
  }

  // ---- the course card: sits on the map beside the destination --------------------------
  function courseCard() {
    const el = $("space-course");
    const v = C.view;
    const r = C.sel && C.autopilot && v && (v.station || v.free_flight) && !v.outcome && C.routes.find((x) => x.dest === C.sel && x.throttle === C.throttle);
    if (!r) { el.hidden = true; C.cardX = NaN; C.cardY = NaN; return; }
    const s = C.info.stations[C.sel];
    const f = s.faction ? C.info.factions[s.faction] : null;
    const regions = {};
    for (const seg of r.segments) regions[seg.region === "faction" ? C.info.factions[seg.faction].short + " space" : seg.region === "belt" ? "the belt" : "open space"] = 1;
    const problem = courseProblem(r);
    const fuelPct = Math.round(100 * clamp(r.fuel / v.ship.fuel_max, 0, 1));
    const leftPct = Math.round(100 * clamp((v.ship.fuel - r.fuel) / v.ship.fuel_max, 0, 1));
    const e = r.expected_encounters;
    const risk = e < 0.3 ? ["low", "Low"] : e < 0.9 ? ["mid", "Some"] : ["high", e < 1.6 ? "High" : "Severe"];
    const after = v.ship.fuel - r.fuel;
    el.innerHTML = `<div class="head"><span><span class="k">Course to</span><span class="dest">${esc(s.name)}</span><span class="small" style="color:${f ? f.colour : "#9aa3b2"}">${esc(f ? f.name : "unclaimed")}</span></span><span>${guideBtn("guide-flying", "flying")}<button class="x" data-close title="Cancel (Esc)">✕</button></span></div>
      <div class="seg" role="group" aria-label="Throttle">${["cruise", "burn"].map((t) => `<button data-throttle="${t}" class="${C.throttle === t ? "on" : ""}" aria-pressed="${C.throttle === t}">${t === "cruise" ? "Cruise" : "🔥 Hard burn"}</button>`).join("")}</div>
      <div class="stats"><span><b>${r.days}</b><span class="u">days</span></span><span><b>${r.arrive}</b><span class="u">arrive day</span></span><span><b>${r.fuel}</b><span class="u">fuel</span></span></div>
      <div class="fuel-row" title="Fuel now and after the trip"><span class="lbl"><span>Fuel ${v.ship.fuel} → <b style="color:${after < 0 ? "#ff8a80" : "#e6f8ff"}">${after}</b></span><span>of ${v.ship.fuel_max}</span></span><div class="fuel"><span class="left" style="width:${leftPct}%"></span><span class="use ${problem && !r.refused ? "bad" : ""}" style="width:${fuelPct}%"></span></div></div>
      <div class="small"><span class="risk ${risk[0]}">${risk[1]} risk</span><span class="muted">Through ${Object.keys(regions).join(", ") || "open space"}, ~${e.toFixed(1)} encounters.</span></div>
      ${r.strain_hull || r.strain_fuel ? `<div class="small">${strainLine(r)}</div>` : ""}
      ${problem ? `<div class="warn small">${esc(problem)}</div>` : ""}
      ${oneWayLine(r) ? `<div class="small">${oneWayLine(r)}</div>` : ""}
      ${jobsHereHtml(C.sel)}
      <button class="primary engage" ${problem ? "disabled" : ""}>${C.throttle === "burn" ? "Burn" : "Engage"} ▶</button>
      <div class="muted small keys">or click ${esc(s.name)} again · <kbd>Enter</kbd> go · <kbd>B</kbd> burn · <kbd>Esc</kbd> cancel</div>`;
    el.style.width = sideW() ? "" : `${Math.min(420, W() - 20)}px`;
    el.hidden = false;
    el.querySelectorAll("[data-throttle]").forEach((b) => (b.onclick = () => setThrottle(b.dataset.throttle)));
    el.querySelector(".engage").onclick = engage;
    C.cardFor = r;
    C.cardW = el.offsetWidth;
    C.cardH = el.offsetHeight;
    C.cardX = NaN;
    C.cardY = NaN;
  }
  function placeCard(now) {
    const el = $("space-course");
    if (el.hidden) return;
    if (C.anim || !C.cardFor) { el.hidden = true; C.cardX = NaN; C.cardY = NaN; return; }
    const r = C.cardFor;
    const a = stationScreen(r.dest, r.arrive);
    const [x0, y0, x1, y1] = mapBox();
    const w = C.cardW || (C.cardW = el.offsetWidth);
    const h = C.cardH || (C.cardH = el.offsetHeight);
    let x = a[0] + 34;
    if (x + w > x1) x = a[0] - 34 - w;
    x = clamp(x, x0, Math.max(x0, x1 - w));
    let y = clamp(a[1] - h / 2, y0, Math.max(y0, y1 - h));
    // narrow screens: the card covers the bottom sheet, full width
    if (!sideW()) { x = 10; y = Math.max(y0, H() - h - 10); }
    const rx = Math.round(x), ry = Math.round(y);
    if (rx !== C.cardX || ry !== C.cardY) {
      C.cardX = rx; C.cardY = ry;
      el.style.left = `${rx}px`; el.style.top = `${ry}px`;
    }
    // a leader line from the arrival point to the card
    const ex = clamp(a[0], x, x + w), ey = clamp(a[1], y, y + h);
    g.strokeStyle = "rgba(79,195,247,.5)"; g.lineWidth = 1;
    g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(ex, ey); g.stroke();
  }

  // ---- the server calls -------------------------------------------------------------------
  // ---- colony bases (web/js/colony.js): walk the docked station instead of a menu -------------
  const walkOnDocking = () => storage.get(WALK_KEY) === "1";
  const colony = initColony({
    canvas: $("colony-canvas"),
    onPoint: (pid) => { C.point = pid; side(); },
    onLeave: () => leaveBase(),
    onTalk: () => {},
    sfx,
    sideWidth: () => 380,
  });
  const baseCrew = () => (C.view ? C.view.crew.filter((m) => m.status !== "dead").map((m) => ({ id: m.id, role: m.role, status: m.status, name: m.name })) : []);
  const hasBase = (sid) => !!(sid && C.info && C.info.stations[sid] && C.info.stations[sid].base);
  async function enterBase() {
    const v = C.view;
    if (!C.open || !v || !hasBase(v.station) || v.encounter || v.battle || v.mission || v.outcome || v.transit) return;
    const info = await callJson("campaign_base");
    if (info.error) { flash(info.error, true); return; }
    if (!C.view.station || C.view.station !== info.station) return;
    C.colony = true; C.point = null; C.baseInfo = info;
    selectDest(null);
    $("space").classList.add("colony-on");
    $("colony-title").textContent = `${info.name} · ${info.title}`;
    colony.open(info, baseCrew());
    side();
  }
  function leaveBase(redraw = true) {
    if (!C.colony) return;
    C.colony = false; C.point = null; C.baseInfo = null;
    $("space").classList.remove("colony-on");
    colony.close();
    if (redraw) side();
  }
  // After each action: leave the base on departure; on a new arrival enter it only if the player opted in.
  function syncBase() {
    const v = C.view;
    if (!v) return;
    if (!v.station) { leaveBase(false); C.landedAt = null; return; }
    if (v.station !== C.landedAt && !v.encounter && !v.battle && !v.mission && !v.outcome) {
      C.landedAt = v.station;
      if (walkOnDocking() && hasBase(v.station)) enterBase();
    }
  }

  function take(out) {
    C.view = out.view; C.routes = out.routes || []; C.log = out.log || C.log;
    if (out.world) C.world = out.world;
    if (out.info) {
      C.info = out.info;
      C.idx = indexInfo(out.info);
    }
    if (out.save) storage.setJson(SAVE_KEY, out.save);
    if (C.view && C.view.free_flight) {
      if (!C.manual) initManualFromView();
    } else {
      C.manual = null;
      if (C.view && C.view.station) C.autopilot = true;
    }
    updateNavUi();
    syncAudio();
    if (C.colony) {
      if (!C.view || C.view.station !== (C.baseInfo && C.baseInfo.station)) leaveBase(false);
      else colony.refresh(baseCrew());
    }
  }
  async function act(action) {
    if (C.ticking) await C.ticking;
    if (C.busy || C.anim) return;
    if (action.type !== "BattleOrder" && action.type !== "Yield" && battleUi.isBusy()) return;
    C.busy = true;
    const before = C.view;
    let out;
    try { out = await callJson("campaign_act", JSON.stringify(action)); }
    finally { C.busy = false; }
    if (out.error) {
      flash(out.error, true);
      if (C.view && C.view.battle) battleUi.show(null);
      return;
    }
    cueFor(action);
    if (action.type === "BattleOrder" || action.type === "Yield") {
      battleUi.resolve(before, out, action, () => finishBattle(before, out, action));
      return;
    }
    const moving = action.type === "Travel" || (action.type === "Choose" && before.transit) || (action.type === "Debrief" && before.transit);
    if (moving) animateFlight(before, out, action);
    else if ((action.type === "Wait" || action.type === "Jump") && out.view.day > before.day && !reduced()) animateWait(before, out);
    else { take(out); afterAct(out); }
  }
  function finishBattle(before, out, action) {
    const ended = !out.view.battle;
    const moving = ended && before.transit && !out.view.outcome && !out.view.mission;
    if (moving) animateFlight(before, out, action);
    else { take(out); afterAct(out); }
  }
  function animateWait(before, out) {
    const fromDay = before.day + C.clockFrac;
    const days = out.view.day - before.day;
    C.clockFrac = 0;
    const scale = C.speed >= 1 ? 0.25 : C.speed >= 0.25 ? 0.5 : 1;
    C.anim = {
      fromDay, toDay: out.view.day, start: performance.now(),
      ms: clamp(days * 110 * scale, 280, 1200),
      transit: null, k0: 0, k1: 1,
      done: () => { take(out); afterAct(out); },
    };
  }
  // The cue for a successful action: trade, fuel and repairs have their own, the rest a soft confirm.
  function cueFor(action) {
    switch (action.type) {
      case "Travel": return sfx.campaign(action.throttle === "burn" ? "ignition_burn" : "ignition");
      case "Undock": return sfx.campaign("ignition");
      case "Jump": return sfx.campaign("ignition_burn");
      case "Dock": return sfx.campaign("arrive");
      case "Buy": sfx.campaign("buy"); return void setTimeout(() => sfx.campaign("load"), 140);
      case "Sell": return sfx.campaign("sell");
      case "Refuel": case "Repair": return sfx.campaign("refuel");
      case "Choose": case "Debrief": case "FlyStep": case "BattleOrder": case "Yield": return;
      default: return sfx.campaign("confirm");
    }
  }
  function animateFlight(before, out, action) {
    let t;
    if (action.type === "Travel") {
      const r = C.routes.find((x) => x.dest === action.dest && x.throttle === action.throttle);
      t = { from: r.from, to: r.to, depart_day: before.day, days: r.days, origin: before.station, dest: r.dest, progress: 0 };
    } else {
      t = { ...before.transit };
    }
    const k0 = t.progress / t.days;
    const k1 = out.view.transit ? out.view.transit.progress / out.view.transit.days : 1;
    const days = out.view.day - before.day;
    C.sel = null;
    C.clockFrac = 0;
    // Every journey brings the camera back to the ship, even after the player panned away.
    C.follow = "ship";
    updateNavUi();
    side(true, t.dest);
    syncAudio(action.throttle === "burn" || (t.throttle === "burn") ? "burn" : true);
    const flightScale = C.speed >= 1 ? 0.3 : C.speed >= 0.25 ? 0.55 : 1;
    const minMs = C.speed >= 0.25 ? 350 : 900;
    C.anim = {
      fromDay: before.day, toDay: out.view.day, start: performance.now(), ms: clamp(days * 80 * flightScale, minMs, 4000), transit: { ...t }, k0, k1,
      done: () => { take(out); if (!out.view.transit && out.view.station) sfx.campaign("arrive"); afterAct(out); },
    };
  }
  function afterAct(out) {
    side();
    top();
    const v = C.view;
    if (v.outcome) return showOver();
    if (v.encounter) return showEncounter(out);
    if (v.battle) return showBattle(out);
    if (v.mission) return showMission(out);
    syncBase();
    const notes = (out.events || []).filter((e) => ["crew_healed", "contract_expired", "dock_refused", "arc_advanced", "gate_opened", "crew_wounded", "crew_killed"].includes(e.kind));
    if (C.report) { showReport(C.report, out); C.report = null; }
    else if (notes.length) flash(notes.map((e) => e.text).join(" "));
  }

  // ---- panels ------------------------------------------------------------------------------
  function top() {
    const v = C.view, sh = v.ship;
    setShipName(sh.name);
    const repEl = $("sp-stats").querySelector(".hud-rep");
    const repOpen = !!(repEl && repEl.open);
    const reps = Object.entries(v.rep);
    const pips = reps.map(([f, r]) => {
      const fc = C.info.factions[f];
      return `<span class="pip ${r > 0 ? "up" : r < 0 ? "down" : ""}" style="--c:${fc.colour}"></span>`;
    }).join("");
    const rows = reps.map(([f, r]) => {
      const fc = C.info.factions[f];
      return `<div class="rep-row" title="${esc(fc.text)}"><span class="dot" style="background:${fc.colour}"></span><span class="nm">${esc(fc.name)}</span><b class="${r > 0 ? "good" : r < 0 ? "bad" : ""}">${r > 0 ? "+" : ""}${r}</b></div>`;
    }).join("");
    $("sp-stats").innerHTML =
      `<span class="hud-cell day" title="Days since the campaign began"><span class="k">Day</span><b>${v.day}</b></span>`
      + `<span class="hud-cell cr ${v.credits < 0 ? "bad" : ""}" title="Credits${v.debt ? `, ${v.debt} cr owed` : ""}"><b>${v.credits.toLocaleString("en-GB")}</b><span class="k">cr</span></span>`
      + gauge("Fuel", sh.fuel, sh.fuel_max, "fuel") + gauge("Hull", sh.hull, sh.hull_max, "hull")
      + `<span class="hud-cell cargo" title="Cargo hold: ${sh.cargo_used} of ${sh.cargo_max} used"><span class="k">Cargo</span><b>${sh.cargo_used}</b><span class="of">/${sh.cargo_max}</span></span>`
      + `<details class="hud-rep"${repOpen ? " open" : ""}><summary title="Standing with each faction"><span class="k">Standing</span><span class="pips">${pips}</span></summary><div class="sp-pop">${rows}</div></details>`;
    const a = v.arc;
    $("space-story").innerHTML = a
      ? `<div class="k">${esc(C.info.title)} · job ${a.stage + 1} of ${a.of}${guideBtn("guide-jobs", "jobs")}</div><b>${esc(a.title)}</b><div>${a.held ? `Go to <b>${esc(C.info.stations[a.site].name)}</b> and launch the job.` : `Offered at <b>${esc(a.offer_name)}</b>.`}</div><div class="arc-steps">${Array.from({ length: a.of }, (_, i) => `<span class="${i < a.stage ? "done" : i === a.stage ? "now" : ""}"></span>`).join("")}</div>`
      : "";
    syncClock();
  }
  // A ten-segment gauge; the low end glows red.
  function gauge(label, x, max, cls) {
    const k = clamp(x / max, 0, 1);
    const lit = Math.round(k * 10);
    const low = k < 0.25;
    let segs = "";
    for (let i = 0; i < 10; i++) segs += `<i class="${i < lit ? "on" : ""}"></i>`;
    return `<span class="hud-cell gauge ${cls} ${low ? "low" : ""}" title="${label} ${x} of ${max}"><span class="k">${label}</span><span class="segs" aria-hidden="true">${segs}</span><b>${x}</b></span>`;
  }

  function side(flying = false, dest = null) {
    const el = $("space-side");
    const v = C.view;
    courseCard();
    if (v.outcome) {
      el.innerHTML = `${sceneHtml(v.outcome === "campaign_win" ? "campaign.win" : "campaign.lose")}<h2>${v.outcome === "campaign_win" ? "Campaign won" : "Campaign lost"}</h2><p class="muted">${esc(v.outcome_reason || "")}</p>
        <button class="primary" id="sp-again">New campaign</button>${logHtml()}`;
      mountScenes(el);
      $("sp-again").onclick = newRun;
      return;
    }
    if (C.colony && v.station && !flying) return colonySide();
    if (flying || (!v.station && !v.free_flight && !v.orbit)) {
      const d = dest || (v.transit && v.transit.dest);
      el.innerHTML = `${sceneHtml("transit", { cls: "slim" })}<h2>In flight</h2><p class="muted">Bound for <b>${esc(d && C.info.stations[d] ? C.info.stations[d].name : "orbital intercept")}</b>.</p>${newsBlock()}<h3>Log</h3>${logHtml()}`;
      mountScenes(el);
      return;
    }
    if (v.orbit) {
      renderOrbitSide();
      return;
    }
    if (v.free_flight) {
      renderManualSide();
      return;
    }
    const d = v.dock;
    const f = d.faction ? C.info.factions[d.faction] : null;
    codexNote(`visit:${v.station}`);
    const line = loreLine(`visit:${v.station}`);
    let h = sceneHtml(`station.${v.station}`);
    h += `<div class="st-head"><h2>${esc(d.name)}</h2><span class="chip" style="color:${f ? f.colour : "#9aa3b2"}">${esc(f ? f.name : "unclaimed")}</span></div>`;
    h += `<p class="muted small">${esc(d.text)}</p>`;
    if (line) h += `<p class="lore">${esc(line)}</p>`;
    if (d.refused) h += `<p class="warn">The ${esc(f.name)} will not deal with you here. Raise your standing elsewhere.</p>`;
    h += nextStepHtml(d);
    h += courseBox();
    if (v.charts && v.charts.length && !d.refused) {
      h += `<div class="course"><span><b>${v.charts.length}</b> orbital chart(s) ready (+${d.charts_value || v.charts_value} cr, +${d.charts_rep || 0} rep)</span><button class="primary" data-act='${JSON.stringify({ type: "SellCharts" })}'>Sell charts</button></div>`;
    }
    const orbitRow = orbitButtons(d);
    if (hasBase(v.station)) orbitRow.unshift(`<button class="primary" id="sp-walk" title="Walk round ${esc(d.name)} (the menus here do the same)">Walk the base<span class="c">berth, bar, market, board</span></button>`);
    if (orbitRow.length) h += `<div class="dock-actions">${orbitRow.join("")}</div>`;
    const hereJobs = jobsAt(v.station).length + d.offers.length;
    const tabs = [["jobs", hereJobs ? `Jobs <span class="badge">${hereJobs}</span>` : "Jobs"], ["market", "Market"], ["ship", "Ship"], ["crew", "Crew"], ["chrome", "Chrome"], ["traffic", "Traffic"], ["log", "Log"]];
    const tabGuide = { jobs: ["guide-jobs", "jobs"], market: ["guide-ship", "the market and the ship"], ship: ["guide-ship", "the ship"], crew: ["guide-crew", "the crew"], chrome: ["guide-ship", "chrome"], traffic: ["guide-traffic", "traffic and the news"], log: ["guide-campaign", "the campaign"] }[C.tab];
    h += `<div class="tabs" role="tablist">${tabs.map(([k, n]) => `<button role="tab" aria-selected="${C.tab === k}" data-tab="${k}" class="${C.tab === k ? "on" : ""}">${n}</button>`).join("")}${guideBtn(...tabGuide)}</div>`;
    h += `<div class="tab-body">${{ jobs: jobsTab, market: marketTab, ship: shipTab, crew: crewTab, chrome: chromeTab, traffic: trafficTab, log: logHtml }[C.tab]()}</div>`;
    h += `<div class="row foot"><button data-act='${JSON.stringify({ type: "Wait", days: 5 })}' title="Let wounds heal, prices change and new jobs come in">Wait 5 days</button><span class="muted small">Wages ${v.wage_bill} cr every 10 days (next day ${v.next_wage_day})${v.debt ? ` · owed ${v.debt} cr` : ""}</span></div>`;
    if (hasBase(v.station)) h += `<label class="small muted"><input type="checkbox" id="sp-quick" ${walkOnDocking() ? "checked" : ""}> Walk the base automatically on docking</label>`;
    el.innerHTML = h;
    bindPanel(el);
    el.querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => {
      C.tab = b.dataset.tab;
      side();
      const goTo = b.dataset.focus && $("space-side").querySelector(b.dataset.focus);
      if (goTo) goTo.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
    }));
    const undockBtn = el.querySelector("#sp-undock");
    if (undockBtn) undockBtn.onclick = () => toggleAutopilot();
    const walk = el.querySelector("#sp-walk");
    if (walk) walk.onclick = () => enterBase();
    const quick = el.querySelector("#sp-quick");
    if (quick) quick.onchange = () => storage.set(WALK_KEY, quick.checked ? "1" : "0");
  }

  // The one thing to do next, from the story and the contracts: launch a job here, take the story
  // job, or fly to where it waits. Uses the same actions as the rest of the panel.
  function nextStepHtml(d) {
    const v = C.view;
    const here = v.jobs.filter((j) => j.site === v.station);
    if (here.length) {
      const j = here.find((x) => x.arc) || here[0];
      return `<div class="next-step go"><span class="k">Ready to launch</span><span class="t"><b>${esc(j.title)}</b> · <span class="pay">${j.pay} cr</span></span><button class="primary" data-tab="jobs" data-focus=".job.here">Choose the crew ▸</button></div>`;
    }
    if (d.refused) return "";
    const arcOffer = d.offers.find((o) => o.arc);
    if (arcOffer) {
      return `<div class="next-step"><span class="k">Story job on offer</span><span class="t"><b>★ ${esc(arcOffer.title)}</b> · <span class="pay">${arcOffer.pay} cr</span></span><span class="small muted">At ${esc(arcOffer.site_name)}. Take it, then fly there and launch.</span><button class="primary" data-act='${JSON.stringify({ type: "Take", contract: arcOffer.id })}'>Take the job</button></div>`;
    }
    const a = v.arc;
    const target = a ? (a.held ? a.site : a.offer) : null;
    if (target && target !== v.station && C.info.stations[target]) {
      const name = C.info.stations[target].name;
      return `<div class="next-step"><span class="k">${a.held ? "Story job" : "Story job offered"}</span><span class="t"><b>${esc(a.title)}</b></span><span class="small muted">${a.held ? "Fly to" : "Offered at"} <b>${esc(name)}</b>.</span><button class="primary" data-plot="${target}">Plot a course to ${esc(name)} ▸</button></div>`;
    }
    return "";
  }

  // Buttons shared by the dock menu and the base's berth and bar: orbit, probes and leads.
  function orbitButtons(d, only = null) {
    const v = C.view;
    const want = (k) => !only || only.includes(k);
    const hereBody = C.info.stations[v.station].body;
    const hb = body(hereBody);
    const orbitRow = [];
    if (want("orbit") && hb && hb.surveyable) orbitRow.push(`<button data-act='${JSON.stringify({ type: "Orbit", body: hereBody, throttle: "cruise" })}'>Survey ${esc(hb.name)} orbit<span class="c">chart it for credits</span></button>`);
    if (want("orbit") && C.selBody && C.selBody !== hereBody && body(C.selBody)?.surveyable) {
      orbitRow.push(`<button class="primary" data-act='${JSON.stringify({ type: "Orbit", body: C.selBody, throttle: "cruise" })}'>Orbit ${esc(body(C.selBody).name)}<span class="c">fly out and survey</span></button>`);
    }
    if (want("probe") && d.probe_price && v.ship.probes < v.ship.probe_max) {
      orbitRow.push(`<button data-act='${JSON.stringify({ type: "BuyProbe", qty: 1 })}'>Buy probe<span class="c">${d.probe_price} cr · ${v.ship.probes}/${v.ship.probe_max} carried</span></button>`);
    }
    if (want("lead") && d.rumour_price) {
      orbitRow.push(`<button data-act='${JSON.stringify({ type: "BuyLead" })}'>Buy lead<span class="c">${d.rumour_price} cr · a rumour of work</span></button>`);
    }
    return orbitRow;
  }

  // Handlers for the buttons the dock panels share, in the menu and in the base.
  function bindPanel(el) {
    paintAll(el);
    mountScenes(el);
    el.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => act(JSON.parse(b.dataset.act))));
    el.querySelectorAll("[data-launch]").forEach((b) => (b.onclick = () => {
      const ids = [...el.querySelectorAll(`[data-pick="${b.dataset.launch}"]:checked`)].map((x) => x.value);
      act({ type: "Launch", contract: b.dataset.launch, crew: ids });
    }));
    el.querySelectorAll("[data-plot]").forEach((b) => (b.onclick = () => { leaveBase(false); selectDest(b.dataset.plot); side(); }));
    const sel = el.querySelector("#sp-outfit");
    if (sel) sel.onchange = () => { if (sel.value) act(JSON.parse(sel.value)); };
    const lo = el.querySelector("#sp-loadout");
    if (lo) lo.onclick = () => crewLoadout(null);
  }

  // The side panel while walking a base: where you stand, or where you can go.
  function colonySide() {
    const el = $("space-side");
    const v = C.view, d = v.dock, b = C.baseInfo;
    const f = d.faction ? C.info.factions[d.faction] : null;
    let h = sceneHtml(`station.${v.station}`, { cls: "slim" });
    h += `<div class="st-head"><h2>${esc(d.name)}</h2><span class="chip" style="color:${f ? f.colour : "#9aa3b2"}">${esc(f ? f.name : "unclaimed")}</span></div>`;
    if (d.refused) h += `<p class="warn">The ${esc(f.name)} will not deal with you here. Only the berth and the bar are open to you.</p>`;
    const pt = C.point && b.points[C.point];
    if (pt) {
      h += `<div class="place" style="border-color:${pt.colour}"><h3 style="color:${pt.colour}">${esc(pt.label)}</h3><p class="small muted">${esc(pt.text)}</p></div>`;
      h += `<div class="tab-body">${placePanel(pt.panel)}</div>`;
    } else {
      h += `<p class="muted">${esc(d.text)}</p>`;
      h += `<h3>Places</h3><div class="places">${Object.entries(b.points).map(([id, p]) => `<button data-walk="${id}" style="border-color:${p.colour}"><span class="dot" style="background:${p.colour}"></span>${esc(p.label)}</button>`).join("")}</div>`;
      h += `<p class="small muted">Click the floor to walk, a place to use it, or someone to talk to them. Q/E rotate, mouse wheel zooms, right-drag pans; on a touch screen, drag with one finger and pinch to zoom.</p>`;
    }
    h += `<div class="row foot"><button id="sp-leave-base" title="Back to the Solar System map and the station menus (Esc)">Systems map</button><button data-act='${JSON.stringify({ type: "Wait", days: 5 })}' title="Let wounds heal, prices change and new jobs come in">Wait 5 days</button></div>`;
    h += `<div class="muted small">Wages ${v.wage_bill} cr every 10 days (next day ${v.next_wage_day})${v.debt ? ` · owed ${v.debt} cr` : ""}</div>`;
    el.innerHTML = h;
    bindPanel(el);
    el.querySelectorAll("[data-walk]").forEach((x) => (x.onclick = () => colony.walkToPoint(x.dataset.walk)));
    $("sp-leave-base").onclick = () => leaveBase();
    const undockBtn = el.querySelector("#sp-undock");
    if (undockBtn) undockBtn.onclick = () => { leaveBase(false); toggleAutopilot(); };
  }
  function placePanel(panel) {
    const v = C.view, d = v.dock;
    switch (panel) {
      case "market": return marketTab();
      case "jobs": return jobsTab();
      case "crew": return crewTab();
      case "chrome": return chromeTab();
      case "bar": return barPanel();
      default: {
        const orbit = orbitButtons(d, ["orbit"]);
        let h = shipTab();
        h += `<h3>Leave</h3><p class="small muted">Plot a course on the systems map, or take the ship up into orbit.</p><div class="row" style="flex-wrap:wrap;gap:6px">${orbit.join("")}<button id="sp-undock" title="Turn off autopilot and fly manually under orbital mechanics">Manual helm</button></div>`;
        if (v.charts && v.charts.length && !d.refused) h += chartsRow(d);
        return h;
      }
    }
  }
  function chartsRow(d) {
    const v = C.view;
    return `<div class="course"><span><b>${v.charts.length}</b> orbital chart(s) ready (+${d.charts_value || v.charts_value} cr, +${d.charts_rep || 0} rep)</span><button class="primary" data-act='${JSON.stringify({ type: "SellCharts" })}'>Sell charts</button></div>`;
  }
  function barPanel() {
    const v = C.view, d = v.dock;
    if (d.refused) return `<p class="muted">Nobody here will talk to you.</p>`;
    let h = "";
    if (d.rumour_price) h += `<div class="row"><span>A surveyor will sell you a lead on an uncharted site.</span><button data-act='${JSON.stringify({ type: "BuyLead" })}'>Buy lead (${d.rumour_price} cr)</button></div>`;
    if (d.probe_price && v.ship.probes < v.ship.probe_max) h += `<div class="row"><span>Survey probes, ${v.ship.probes}/${v.ship.probe_max} aboard.</span><button data-act='${JSON.stringify({ type: "BuyProbe", qty: 1 })}'>Buy probe (${d.probe_price} cr)</button></div>`;
    if (v.charts && v.charts.length) h += chartsRow(d);
    if (!h) h = `<p class="muted">No surveyors drinking here today.</p>`;
    h += `<h3>Overheard</h3>${traffic.newsHtml(C.world && C.world.news)}`;
    h += `<h3>Log</h3>${logHtml()}`;
    return h;
  }

  function renderOrbitSide() {
    const el = $("space-side");
    const v = C.view;
    const orb = v.orbit;
    if (!orb) return;
    focusBody(orb.body, Math.max(C.tzoom, 3.8));
    const hr = String(orb.watch * 6).padStart(2, "0") + ":00";
    const badges = [];
    if (orb.tactical_env?.gravity === false) badges.push("ZERO-G");
    if (orb.tactical_env?.exterior === "dust") badges.push("CRYO DUST");
    if (orb.tactical_env?.exterior === "fog") badges.push("ACID FOG");
    if (orb.tactical_env?.unpressurised) badges.push("VACUUM VAULTS");
    if (orb.au >= 15) badges.push("MACHINE FRAMES");
    let h = `<div class="st-head"><h2>${esc(orb.name)}</h2><span class="chip">Watch ${orb.watch + 1}/${orb.watches_per_day} (${hr})</span></div>`;
    h += `<p class="muted">${esc(orb.world_class)} · ${orb.au.toFixed(2)} AU · Sector ${orb.sector}/${orb.sectors - 1}${badges.length ? " · <b>" + badges.join(" · ") + "</b>" : ""}</p>`;
    if (orb.hazard !== "none") {
      h += `<p class="warn"><b>${esc(orb.hazard.toUpperCase())}</b> in sectors ${orb.hazard_sectors.join(", ")} (−${orb.hazard_hull} hull in low orbit; next watch: ${orb.next_hazard_sectors.join(", ")}).</p>`;
    }
    h += `<div class="row" style="flex-wrap:wrap;gap:6px;margin-bottom:8px">`
      + `<button class="primary" data-act='${JSON.stringify({ type: "Survey", mode: "drift" })}'>Drift &amp; Integrate (1w)</button>`
      + `<button data-act='${JSON.stringify({ type: "Survey", mode: "skim", sector: orb.sector })}'>Skim sec ${orb.sector} (1w, 2 fuel)</button>`
      + (v.ship.probes > 0 ? `<button data-act='${JSON.stringify({ type: "Survey", mode: "probe", sector: orb.sector })}'>Probe sec ${orb.sector} (${v.ship.probes} left)</button>` : "")
      + (orb.can_skim_fuel ? `<button data-act='${JSON.stringify({ type: "SkimFuel", sector: orb.sector })}'>Skim fuel (+${orb.skim_yield}, 2w)</button>` : "")
      + `</div>`;
    // Sector quick-skim strip
    h += `<div class="small muted" style="margin-bottom:6px">Skim/probe specific sector: `
      + Array.from({ length: orb.sectors }, (_, i) => `<button data-act='${JSON.stringify({ type: "Survey", mode: v.ship.probes > 0 ? "probe" : "skim", sector: i })}' style="padding:2px 6px;margin:2px">${i}${orb.hazard_sectors.includes(i) ? "!" : ""}</button>`).join("")
      + `</div>`;
    if (orb.telemetry.length) {
      h += `<h3>Telemetry signatures</h3>`;
      for (const t of orb.telemetry) {
        h += `<div class="card small"><b>${esc(t.signatures.join(" + ").toUpperCase())}</b> · sector${t.sectors.length > 1 ? "s" : ""} ${t.sectors.join("–")} <span class="muted">(${t.narrowed ? "isolated" : "blurred"})</span></div>`;
      }
    }
    if (orb.sites.length) {
      h += `<h3>Pinpointed sites</h3>`;
      for (const st of orb.sites) {
        h += `<div class="card"><b>${esc(st.name)}</b> <span class="muted">(${esc(st.title)} · sec ${st.sector} · ${esc(st.mode)})</span>`;
        if (st.state === "pinpointed") {
          h += `<div class="row" style="gap:6px;margin-top:6px"><button class="primary" data-act='${JSON.stringify({ type: "ExploreSite", slot: st.slot, entry: "main" })}'>Drop skiff (2w, 2 fuel)</button>`;
          if (st.mode === "tactical" && st.flank_unlocked) {
            h += `<button data-act='${JSON.stringify({ type: "ExploreSite", slot: st.slot, entry: "flank" })}'>Flank drop</button>`;
          }
          h += `</div>`;
        } else {
          h += `<div class="small muted">Cleared</div>`;
        }
        h += `</div>`;
      }
    }
    const navBtns = [];
    for (const sid of orb.stations_here || []) {
      navBtns.push(`<button class="primary" data-act='${JSON.stringify({ type: "Travel", dest: sid, throttle: "cruise" })}'>Dock at ${esc(C.info.stations[sid].name)}</button>`);
    }
    navBtns.push(`<button id="sp-orbit-undock">Break orbit (Manual helm)</button>`);
    if (C.selBody && C.selBody !== orb.body && body(C.selBody)?.surveyable) {
      navBtns.push(`<button data-act='${JSON.stringify({ type: "Orbit", body: C.selBody, throttle: "cruise" })}'>Orbit ${esc(body(C.selBody).name)}<span class="c">fly out and survey</span></button>`);
    }
    h += `<div class="row" style="flex-wrap:wrap;gap:6px;margin:8px 0">${navBtns.join("")}</div>`;
    h += `<p class="small muted">Click any station on the map to plot a return leg, or click another moon to orbit it.</p>`;
    h += newsBlock();
    h += `<h3>Log</h3>${logHtml()}`;
    el.innerHTML = h;
    el.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => act(JSON.parse(b.dataset.act))));
    const ub = el.querySelector("#sp-orbit-undock");
    if (ub) ub.onclick = () => toggleAutopilot();
  }

  function renderManualSide() {
    const el = $("space-side");
    const v = C.view;
    if (!v || !v.free_flight) return;
    const manualOn = !C.autopilot;
    let h = `<div class="st-head"><h2>${manualOn ? "Manual helm" : "Free space"}</h2><button id="sp-side-ap" class="${manualOn ? "" : "primary"}">${manualOn ? "Autopilot ON (G)" : "Manual helm (G)"}</button></div>`;
    if (!manualOn) {
      h += `<div class="course hint"><span>${C.sel ? `Course plotted to <b>${esc(C.info.stations[C.sel].name)}</b>. Engage from the card on the map.` : "Autopilot ready. Click any station on the map to plot a course from here."}</span></div>`;
    }
    h += `<div id="sp-dock-box"></div>`;
    h += `<div id="sp-helm-telemetry" class="helm-grid"></div>`;
    if (manualOn) {
      const sas = C.manual ? C.manual.sas : "free";
      const modes = [["free", "Free (C)"], ["prograde", "Prograde (Z)"], ["retrograde", "Retro (X)"], ["radial_out", "Rad +"], ["radial_in", "Rad −"]];
      h += `<h3>Attitude hold (SAS)</h3><div class="sas-row">${modes.map(([k, lbl]) => `<button data-sas="${k}" class="${sas === k ? "on" : ""}">${lbl}</button>`).join("")}</div>`;
      h += `<div class="helm-keys"><kbd>W</kbd>/<kbd>↑</kbd> thrust · <kbd>S</kbd>/<kbd>↓</kbd> retro · <kbd>A</kbd>/<kbd>D</kbd> steer · <kbd>Shift</kbd> hard burn · <kbd>Space</kbd> pause · <kbd>[</kbd>/<kbd>]</kbd> warp · <kbd>E</kbd> dock</div>`;
    }
    h += newsBlock();
    h += `<h3>Log</h3>${logHtml()}`;
    el.innerHTML = h;
    const ap = el.querySelector("#sp-side-ap");
    if (ap) ap.onclick = () => toggleAutopilot();
    el.querySelectorAll("[data-sas]").forEach((b) => (b.onclick = () => setSas(b.dataset.sas)));
    updateManualPanel();
  }

  function updateManualPanel() {
    const v = C.view;
    if (!v || !v.free_flight) return;
    const tel = $("sp-helm-telemetry");
    const dockBox = $("sp-dock-box");
    if (!tel || !dockBox) return;
    const pos = C.manual ? C.manual.pos : v.free_flight.pos;
    const vel = C.manual ? C.manual.vel : v.free_flight.vel;
    const day = currentDay();
    const el = orbitalElementsLocal(pos, vel);
    const orb = C.info.orbital;
    const kms = el.speed * AU_DAY_TO_KMS;
    const sunHot = el.r <= orb.sun_danger_au;
    const peHot = el.perihelion <= orb.sun_danger_au;
    const apTxt = el.escaped || el.aphelion === null ? "ESCAPE" : `${el.aphelion.toFixed(2)} AU`;
    const perTxt = el.escaped || el.period === null ? "Hyperbolic" : fmtPeriod(el.period);
    tel.innerHTML =
      `<div class="helm-cell"><span class="k">Speed</span><b>${kms.toFixed(1)} km/s</b><div class="small muted">${el.speed.toFixed(4)} AU/d</div></div>`
      + `<div class="helm-cell ${sunHot ? "warn" : ""}"><span class="k">Sun distance</span><b>${el.r.toFixed(2)} AU</b><div class="small muted">${sunHot ? "HEAT WARNING" : "heliocentric"}</div></div>`
      + `<div class="helm-cell ${peHot ? "warn" : ""}"><span class="k">Perihelion (Pe)</span><b>${el.perihelion.toFixed(2)} AU</b><div class="small muted">e = ${el.e.toFixed(3)}</div></div>`
      + `<div class="helm-cell"><span class="k">Aphelion (Ap)</span><b>${apTxt}</b><div class="small muted">${perTxt}</div></div>`;

    const apps = localApproaches(pos, vel, day);
    const inRange = apps.filter((x) => x.in_range);
    const nearest = apps[0];
    if (inRange.length) {
      const a = inRange[0];
      if (a.can_dock) {
        dockBox.innerHTML = `<div class="dock-card"><div><b>${esc(a.name)}</b> in docking range (${a.dist.toFixed(2)} AU · ${(a.rel_speed * AU_DAY_TO_KMS).toFixed(1)} km/s rel)</div><button class="primary wide" id="sp-dock-btn">Dock at ${esc(a.name)} (E)</button></div>`;
        const db = $("sp-dock-btn");
        if (db) db.onclick = () => dockAt(a.id);
      } else if (a.refused) {
        dockBox.innerHTML = `<div class="dock-card warn"><b>${esc(a.name)}</b> refuses docking (${a.dist.toFixed(2)} AU).</div>`;
      } else {
        dockBox.innerHTML = `<div class="dock-card warn"><b>${esc(a.name)}</b> nearby (${a.dist.toFixed(2)} AU) — slow down to dock (${(a.rel_speed * AU_DAY_TO_KMS).toFixed(1)} km/s; max ${(orb.dock_max_speed * AU_DAY_TO_KMS).toFixed(0)} km/s).</div>`;
      }
    } else if (nearest) {
      dockBox.innerHTML = `<div class="small muted">Nearest port: <b>${esc(nearest.name)}</b> · ${nearest.dist.toFixed(2)} AU · ${(nearest.rel_speed * AU_DAY_TO_KMS).toFixed(1)} km/s rel</div>`;
    } else {
      dockBox.innerHTML = "";
    }
    const sas = C.manual ? C.manual.sas : "free";
    document.querySelectorAll("#space-side [data-sas]").forEach((b) => b.classList.toggle("on", b.dataset.sas === sas));
  }

  function courseBox() {
    if (!C.sel) return `<div class="course hint"><span>Click a station on the map to plot a course.</span><button id="sp-undock" title="Turn off autopilot and fly manually under orbital mechanics (G)">Manual helm</button></div>`;
    return `<div class="course hint"><span>Course plotted to <b>${esc(C.info.stations[C.sel].name)}</b>. Engage from the card on the map.</span></div>`;
  }

  function jobsTab() {
    const v = C.view, d = v.dock;
    const fit = v.crew.filter((m) => m.status === "ok").map((m) => m.id);
    let h = "";
    const here = v.jobs.filter((j) => j.site === v.station);
    for (const j of here) {
      h += `<div class="job here ${j.arc ? "arc" : ""}"><div class="row"><b>${j.arc ? "★ " : ""}${esc(j.title)}</b><span class="pay">${j.pay} cr</span></div>
        <div class="meta"><span>${esc(j.map.replace(/-/g, " "))}</span><span class="${j.alert ? "alert" : ""}">guards ${j.alert ? "alert" : "normal"}</span></div>
        <details class="brief"><summary>Briefing</summary><div>${esc(j.brief)}</div></details>
        <div class="small muted">Who goes?</div>
        <div class="pick">${v.crew.filter((m) => m.status !== "dead").map((m) => `<label><input type="checkbox" data-pick="${j.id}" value="${m.id}" ${fit.includes(m.id) || !fit.length ? "checked" : ""}> ${esc(m.name.split(" ")[0])} (${ROLE_NAME[m.role] || m.role}${m.status === "wounded" ? ", wounded" : ""})</label>`).join("")}</div>
        <button class="primary wide" data-launch="${j.id}">Launch mission ▶</button></div>`;
    }
    if (d.offers.length) h += `<h3>On offer here</h3>`;
    for (const o of d.offers) {
      h += `<div class="job ${o.arc ? "arc" : ""}"><div class="row"><b>${o.arc ? "★ " : ""}${esc(o.title)}</b><span class="pay">${o.pay} cr</span></div>
        <div class="meta"><span>At ${esc(o.site_name)}</span>${o.arc ? "<span>story job</span>" : `<span>by day ${o.deadline}</span>`}<span class="${o.alert ? "alert" : ""}">guards ${o.alert ? "alert" : "normal"}</span></div>
        <details class="brief"${o.brief.length < 140 ? " open" : ""}><summary>Briefing</summary><div>${esc(o.brief)}</div></details>
        <button class="${o.arc ? "primary" : ""}" data-act='${JSON.stringify({ type: "Take", contract: o.id })}'>Take the job</button></div>`;
    }
    const away = v.jobs.filter((j) => j.site !== v.station);
    if (away.length) h += `<h3>Contracts held</h3>` + away.map((j) => `<div class="job held"><div class="row"><b>${j.arc ? "★ " : ""}${esc(j.title)}</b><span class="pay">${j.pay} cr</span></div><div class="row"><span class="small muted">At <b>${esc(j.site_name)}</b> · ${esc(jobDue(j))}</span><button class="small" data-plot="${j.site}" title="Plot a course to ${esc(j.site_name)}">Plot course</button></div></div>`).join("");
    return h || `<p class="muted">No work here. Try another port, or wait for new offers.</p>`;
  }

  function marketTab() {
    const v = C.view, d = v.dock, sh = v.ship;
    let h = "";
    if (d.fuel_price !== undefined) h += `<div class="row"><span>Fuel ${d.fuel_price} cr a unit</span><button ${sh.fuel >= sh.fuel_max ? "disabled" : ""} data-act='${JSON.stringify({ type: "Refuel", amount: null })}'>Fill up (${d.fill_cost} cr)</button></div>`;
    if (!d.market) return h + `<p class="muted">No market here.</p>`;
    h += `<table class="mkt"><tr><th>Good</th><th>Hold</th><th>Buy</th><th>Sell</th><th></th></tr>`;
    const space = sh.cargo_max - sh.cargo_used;
    for (const [gid, p] of Object.entries(d.market)) {
      const have = sh.cargo[gid] || 0;
      const base = C.info.goods[gid].price;
      const cheap = p.buy < base * 0.85 ? "good" : p.buy > base * 1.25 ? "bad" : "";
      const dear = p.sell > base * 1.15 ? "good" : "";
      const canBuy = Math.min(space, Math.floor(v.credits / p.buy));
      h += `<tr><td>${esc(p.name)}</td><td>${have}</td><td class="${cheap}">${p.buy}</td><td class="${dear}">${p.sell}</td><td class="btns">`
        + `<button ${canBuy < 1 ? "disabled" : ""} data-act='${JSON.stringify({ type: "Buy", good: gid, qty: 1 })}'>+1</button>`
        + `<button ${canBuy < 1 ? "disabled" : ""} data-act='${JSON.stringify({ type: "Buy", good: gid, qty: Math.max(1, canBuy) })}'>+${Math.max(0, canBuy)}</button>`
        + `<button ${have < 1 ? "disabled" : ""} data-act='${JSON.stringify({ type: "Sell", good: gid, qty: Math.max(1, have) })}'>Sell all</button></td></tr>`;
    }
    return h + `</table><p class="small muted">Green: cheap to buy or good to sell here, against the system’s usual price.</p>`;
  }

  function shipTab() {
    const v = C.view, d = v.dock, sh = v.ship;
    let h = `<div class="row"><span><b>${esc(sh.name)}</b> · hull ${sh.hull}/${sh.hull_max} · fuel ${sh.fuel}/${sh.fuel_max} · cargo ${sh.cargo_max} · cruise ${sh.speed.cruise.toFixed(2)} AU a day</span><button data-ship-preview title="Look her over in 3D">View ship</button></div>`;
    if (sh.upgrades.length) h += `<div class="small muted">Fitted: ${sh.upgrades.map((u) => esc(C.info.upgrades[u].name)).join(", ")}</div>`;
    const cover = sh.strain_cover || {};
    const strainNames = (pred) => Object.entries(cover).filter(([, m]) => pred(m)).map(([id]) => esc(C.info.strains[id].name)).join(", ");
    if (Object.keys(cover).length) {
      h += `<div class="small muted">Protected from: ${strainNames((m) => m === 0) || "nothing yet"}`;
      if (strainNames((m) => m > 0 && m < 1)) h += ` · eased: ${strainNames((m) => m > 0 && m < 1)}`;
      h += `</div>`;
    }
    if (d.repair_price !== undefined) h += `<div class="row"><span>Repairs ${d.repair_price} cr a point</span><button ${sh.hull >= sh.hull_max ? "disabled" : ""} data-act='${JSON.stringify({ type: "Repair", amount: null })}'>Repair (${d.repair_all} cr)</button></div>`;
    if (d.fuel_price !== undefined) h += `<div class="row"><span>Fuel ${d.fuel_price} cr a unit</span><button ${sh.fuel >= sh.fuel_max ? "disabled" : ""} data-act='${JSON.stringify({ type: "Refuel", amount: null })}'>Fill up (${d.fill_cost} cr)</button></div>`;
    h += gatesBlock(d);
    if (d.upgrades) {
      h += `<h3>Shipyard</h3>`;
      for (const u of d.upgrades) {
        const label = u.owned ? "Fitted" : u.locked ? `Needs ${esc(C.info.upgrades[u.requires].name)}` : `${u.cost} cr`;
        h += `<div class="row"><span><b>${esc(u.name)}</b> <span class="small muted">${esc(u.text)}</span></span><button ${u.owned || u.locked || u.cost > v.credits ? "disabled" : ""} data-act='${JSON.stringify({ type: "Upgrade", upgrade: u.id })}'>${label}</button></div>`;
      }
    }
    return h;
  }

  // G2, G4: the jump gates at this station, open or shut.
  function gatesBlock(d) {
    if (!d.gates || !d.gates.length) return "";
    const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
    let h = `<h3>Jump gates</h3>`;
    for (const g of d.gates) {
      const info = C.info.gates && C.info.gates[g.id];
      const what = g.open ? `${g.days} days · ${g.fuel} fuel · ${g.toll} cr toll` : `Shut until ${esc(g.opens_with || "the story moves on")} is won`;
      const why = g.open && g.blocked ? ` title="${esc(g.blocked)}"` : "";
      h += `<div class="row"><span><b>${esc(cap(g.name))}</b> to ${esc(g.dest_name)} <span class="small muted">${what}${info && info.text ? `. ${esc(info.text)}` : ""}</span></span>`;
      h += `<button class="primary" ${g.open && !g.blocked ? "" : "disabled"}${why} data-act='${JSON.stringify({ type: "Jump", gate: g.id })}'>${g.open ? "Jump" : "Shut"}</button></div>`;
    }
    return h;
  }

  function crewTab() {
    const v = C.view, d = v.dock, vet = C.info.veteran;
    let h = "";
    const opts = [];
    for (const m of v.crew) {
      const st = m.status === "dead" ? "dead" : m.status === "wounded" ? `wounded (heals day ${m.heal_day})` : "fit";
      const kit = Object.entries(m.kit).filter(([, n]) => n).map(([k, n]) => `${n} ${KIT_NAME[k]}${n > 1 ? "s" : ""}`).join(", ");
      const vetTip = vet ? `Veteran: +${vet.station_bonus} ship station, +${Math.round(vet.check_bonus * 100)}% role checks while fit` : "Veteran";
      const vetBadge = m.veteran ? ` <span class="vet-tag" title="${esc(vetTip)}">★ Veteran</span>` : "";
      const missText = m.missions
        ? (!m.veteran && m.status !== "dead" && vet ? ` · ${m.missions}/${vet.missions} missions` : ` · ${m.missions} mission${m.missions > 1 ? "s" : ""}`)
        : "";
      h += `<div class="crew-card ${m.status}"><div class="crew-id">${portraitHtml(m, 44)}<div class="grow"><div class="row"><b>${esc(m.name)}${vetBadge}</b><span class="small">${ROLE_NAME[m.role] || m.role}</span></div>
        <div class="small bio">${esc(m.bio || bioFor(m.name, m.role))}</div></div></div>
        <div class="small ${m.status === "ok" ? "muted" : "warn"}">${st}${missText}</div>
        <div class="small muted">${m.status === "dead" ? "" : `${esc(C.info.weapons[m.weapon]?.name || m.weapon)} · ${kit || "no kit"} · ${m.item ? m.item.replace(/_/g, " ") : "no escape item"}`}</div>`;
      if (m.augments.length && m.status !== "dead") h += `<div class="small">Chrome: ${m.augments.map((a) => esc(C.info.augments[a].name)).join(", ")}</div>`;
      if (m.status === "wounded" && d.medbay_price !== undefined) h += `<button data-act='${JSON.stringify({ type: "Heal", crew: m.id })}'>Treat (${d.medbay_price} cr)</button>`;
      if (m.status === "dead" && d.hire_price !== undefined) h += `<button data-act='${JSON.stringify({ type: "Hire", crew: m.id })}'>Hire a new ${ROLE_NAME[m.role].toLowerCase()} (${d.hire_price} cr)</button>`;
      h += `</div>`;
      if (m.status === "dead" || !d.kit_prices) continue;
      const load = Object.entries(m.kit).reduce((t, [k, n]) => t + (C.info.kit_size[k] ?? 1) * n, 0);
      for (const [k, kit] of Object.entries(C.info.kits)) {
        // E1: anyone may carry any kit that fits their kit capacity.
        if (m.kit[k] >= kit.max || load + (C.info.kit_size[k] ?? 1) > C.info.kit_capacity) continue;
        opts.push([JSON.stringify({ type: "Outfit", crew: m.id, kit: k, qty: 1 }), `${m.name.split(" ")[0]}: +1 ${KIT_NAME[k]} (${d.kit_prices[k]} cr)`]);
      }
      if (!m.item) for (const it of ITEMS) opts.push([JSON.stringify({ type: "Outfit", crew: m.id, kit: `item:${it}`, qty: 1 }), `${m.name.split(" ")[0]}: ${it.replace(/_/g, " ")} (${d.item_price} cr)`]);
    }
    // C10: the locker, and the loadout screen that swaps with it.
    const locker = Object.entries(v.locker || {}).map(([k, n]) => `${n} ${k.startsWith("weapon:") ? (C.info.weapons[k.slice(7)]?.name || k.slice(7)).toLowerCase() : k.startsWith("item:") ? k.slice(5).replace(/_/g, " ") : (KIT_NAME[k] || k) + (n > 1 ? "s" : "")}`).join(", ");
    h += `<h3>Locker</h3><div class="small muted">${esc(locker || "Empty.")}</div><button id="sp-loadout" title="Weapons, escape items and kit for each crew member">Loadout…</button>`;
    if (d.kit_prices) {
      for (const [w, price] of Object.entries(d.weapon_prices || {})) {
        const name = C.info.weapons[w]?.name || w;
        opts.push([JSON.stringify({ type: "Outfit", crew: null, kit: `weapon:${w}`, qty: 1 }), `Locker: ${name} (${price} cr)`]);
        for (const m of v.crew) if (m.status !== "dead" && m.weapon !== w) opts.push([JSON.stringify({ type: "Outfit", crew: m.id, kit: `weapon:${w}`, qty: 1 }), `${m.name.split(" ")[0]}: ${name}, old one to the locker (${price} cr)`]);
      }
      for (const k of Object.keys(C.info.kits)) opts.push([JSON.stringify({ type: "Outfit", crew: null, kit: k, qty: 1 }), `Locker: +1 ${KIT_NAME[k]} (${d.kit_prices[k]} cr)`]);
      for (const it of ITEMS) opts.push([JSON.stringify({ type: "Outfit", crew: null, kit: `item:${it}`, qty: 1 }), `Locker: ${it.replace(/_/g, " ")} (${d.item_price} cr)`]);
    }
    if (opts.length) h += `<h3>Outfitter</h3><select id="sp-outfit"><option value="">Buy kit…</option>${opts.map(([v_, t]) => `<option value='${v_}'>${esc(t)}</option>`).join("")}</select>`;
    if (d.medbay_price === undefined && v.crew.some((m) => m.status === "wounded")) h += `<p class="small muted">No medbay here: wounds heal with time, or find a medbay.</p>`;
    return h;
  }

  // U5 to U9: the clinic here, and what is owed to each faction (collected anywhere).
  function chromeTab() {
    const v = C.view, d = v.dock;
    const L = C.info.loan;
    let h = "";
    const owed = Object.entries(v.loans);
    if (owed.length) {
      h += `<h3>Debts</h3>`;
      for (const [fid, ln] of owed) {
        const f = C.info.factions[fid];
        const miss = ln.missed ? ` · <span class="warn">${ln.missed} missed (collectors after ${L.repossess})</span>` : "";
        h += `<div class="row"><span><b style="color:${f.colour}">${esc(f.short)}</b> ${ln.balance} cr · ${ln.instalment} cr due day ${ln.due_day}${miss}</span>`
          + `<button ${v.credits <= 0 || d.refused ? "disabled" : ""} data-act='${JSON.stringify({ type: "Repay", faction: fid, amount: null })}'>Repay ${Math.min(ln.balance, Math.max(0, v.credits))} cr</button></div>`;
      }
      h += `<p class="small muted">Instalments are taken every ${L.days} days wherever you are. A missed one adds ${Math.round(L.missed_fee * 100)}% (never above ${L.missed_cap} cr) and costs ${L.missed_rep} reputation; ${L.repossess} in a row and they cut the chrome back out.</p>`;
    }
    // U11: skip out on the creditor at a Free Port.
    if (d.skip) {
      const cr = C.info.factions[L.creditor], sf = C.info.factions[L.skip_faction];
      h += `<h3>Skip out</h3><p class="small">The ${esc(sf.short)} ask no questions. Walk away from the ${d.skip.owed} cr you owe the ${esc(cr.short)}${d.skip.cash ? ` and ${d.skip.cash} cr of back pay` : ""}, chrome and all. `
        + `The ${esc(cr.short)} will not forget: reputation falls to ${L.skip_rep}, their stations close to you and their patrols hunt you. Nobody covers your debts after this: go ${L.debt_limit} cr into the red again and the campaign is lost.</p>`
        + `<button class="warn" ${d.skip.blocked ? `disabled title="${esc(d.skip.blocked)}"` : ""} data-act='${JSON.stringify({ type: "Skip" })}'>Skip out on the ${esc(cr.short)}</button>`
        + (d.skip.blocked ? ` <span class="small muted">${esc(d.skip.blocked)}</span>` : "");
    }
    if (!d.clinic) {
      const clinics = Object.values(C.info.stations).filter((s) => s.services.includes("clinic")).map((s) => s.name);
      return h + `<p class="muted">No clinic here. Chrome is fitted at ${esc(clinics.join(", "))}.</p>`;
    }
    const slots = C.info.augment_slots;
    h += `<h3>Clinic</h3>`;
    for (const a of d.clinic) {
      h += `<div class="job"><div class="row"><b>${esc(a.name)}</b><span class="pay">${a.price} cr</span></div><div class="small">${esc(a.text)}</div>`;
      h += `<div class="small muted">${a.finance_blocked ? esc(a.finance_blocked) : `On credit: ${a.finance} cr owed to the ${esc(C.info.factions[d.faction].short)}`}</div><table class="mkt">`;
      for (const m of v.crew) {
        if (m.status === "dead") continue;
        const who = `${esc(m.name.split(" ")[0])} <span class="muted">(${ROLE_NAME[m.role] || m.role})</span>`;
        let cell;
        if (m.augments.includes(a.id)) cell = `<span class="muted">fitted</span>`;
        else if (m.augments.length >= slots) cell = `<span class="muted">no room (${slots} at most)</span>`;
        else cell = `<button ${a.price > v.credits ? "disabled" : ""} data-act='${JSON.stringify({ type: "Augment", crew: m.id, augment: a.id, finance: false })}'>Cash</button>`
          + `<button ${a.finance_blocked ? "disabled" : ""} data-act='${JSON.stringify({ type: "Augment", crew: m.id, augment: a.id, finance: true })}'>Credit</button>`;
        h += `<tr><td class="small">${who}</td><td class="btns">${cell}</td></tr>`;
      }
      h += `</table></div>`;
    }
    return h;
  }

  // W5, W6: the station's arrivals and departures, then the news
  function trafficTab() {
    const w = C.world || {};
    return `${traffic.boardHtml(w.board, C.view.day)}<h3>News</h3>${traffic.newsHtml(w.news)}`;
  }
  const newsBlock = () => `<h3>Traffic and news</h3>${traffic.newsHtml(C.world && C.world.news)}`;
  function logHtml() {
    const items = C.log.slice(-40).reverse().filter((e) => e.text && e.kind !== "check_rolled");
    return `<div class="sp-log">${items.map((e) => `<div class="ev ${logClass(e)}"><span class="d">${e.day}</span> ${esc(e.text)}</div>`).join("")}</div>`;
  }
  function logClass(e) {
    if (["crew_killed", "crew_wounded", "contract_failed", "contract_expired", "dock_refused", "loan_instalment_missed", "augment_repossessed", "debt_taken_over", "debt_skipped"].includes(e.kind)) return "bad";
    if (["contract_paid", "arc_advanced", "gate_opened", "crew_healed", "crew_hired", "crew_veteran"].includes(e.kind)) return "good";
    if (e.kind === "encounter" || e.kind === "battle_started") return "info";
    return "";
  }

  // ---- dialogs ------------------------------------------------------------------------------
  const battleUi = initBattleUi({
    dialogEl: $("space-dialog"),
    sfx,
    onCommit: (a) => act(a),
    onYield: (a) => act(a),
    getContext: () => C,
  });
  function dialog(html, buttons) {
    const d = $("space-dialog");
    if (d.classList.contains("battle-mode")) battleUi.close();
    d.innerHTML = html + `<div class="row end">${buttons.map((b, i) => `<button data-i="${i}" class="${[b.primary ? "primary" : "", b.cls || ""].filter(Boolean).join(" ")}" ${b.disabled ? "disabled" : ""} title="${esc(b.title || "")}">${b.label}</button>`).join("")}</div>`;
    d.querySelectorAll("[data-i]").forEach((el) => (el.onclick = () => { const b = buttons[+el.dataset.i]; if (b.keep) return b.run(); d.close(); b.run && b.run(); }));
    if (!d.open) d.showModal();
    paintAll(d);
    mountScenes(d);
    d.querySelectorAll("[data-ship-badge]").forEach((cv) => drawShipBadge(cv, cv.dataset.shipBadge, cv.dataset.shipAccent));
  }
  function showEncounter(out) {
    const e = C.view.encounter;
    sfx.campaign("sting", e.id);
    codexNote(`encounter:${e.id}`);
    const recent = (out.events || []).filter((x) => x.kind === "choice_made" && x.data.outcome).map((x) => `<p class="outcome">${esc(x.text)}</p>`).join("");
    const fightChoice = e.choices.find((c) => c.engagement);
    const en = fightChoice && fightChoice.engagement;
    const scanHtml = en ? (() => {
      const bands = C.info.battle_bands || ["Grapple", "Close", "Medium", "Long"];
      const pref = en.preferred[0] === en.preferred[1]
        ? bands[en.preferred[0]]
        : `${bands[en.preferred[0]]}–${bands[en.preferred[1]]}`;
      const r = C.view.ship.ratings || {};
      return `<div class="enc-scan"><canvas class="enc-ship" width="120" height="56" data-ship-badge="${esc(en.silhouette || "gunship")}" data-ship-accent="${esc(en.accent || "#ff7a5c")}"></canvas><div class="enc-scan-info"><b>Scanner contact: ${esc(en.name)}</b><div>Hull <b>${en.hull}</b> · Helm <b>${en.helm}</b> (yours ${r.helm ?? "?"}) · Guns <b>${en.guns}</b> (yours ${r.guns ?? "?"})</div><div class="muted">Preferred range: ${esc(pref)}</div></div></div>`;
    })() : "";
    dialog(
      `${sceneHtml(`encounter.${e.id}`)}${recent}<div class="k">${e.region === "faction" && e.faction ? esc(C.info.factions[e.faction].name) + " space" : e.region === "belt" ? "The belt" : "Open space"} · day ${C.view.day}</div><h2>${esc(e.title)}</h2><p>${esc(e.text)}</p>${scanHtml}`,
      e.choices.map((c, i) => ({
        label: `${esc(c.label)}${c.chance !== null ? ` <span class="pct">${Math.round(c.chance * 100)}%</span>` : ""}${c.boards ? " <span class='pct'>boarding</span>" : ""}`,
        disabled: !!c.blocked, title: c.blocked || "", primary: false,
        run: () => act({ type: "Choose", choice: i }),
      })),
    );
    $("space-dialog").oncancel = (ev) => ev.preventDefault();
  }
  function showBattle(out) { battleUi.show(out); }
  function showMission(out) {
    const m = C.view.mission;
    codexNote(`map:${m.map}`);
    const line = loreLine(`map:${m.map}`);
    const recent = (out.events || []).filter((x) => x.kind === "choice_made" && x.data.outcome).map((x) => `<p class="outcome">${esc(x.text)}</p>`).join("");
    const crew = m.crew.map((c) => {
      const who = C.view.crew.find((x) => x.id === c.id);
      return `<span class="going">${portraitHtml(who, 52)}<span>${esc(who.name.split(" ")[0])}${c.status === "wounded" ? "<br><i>wounded</i>" : ""}</span></span>`;
    }).join("");
    dialog(
      `${sceneHtml(`map.${m.map}`)}${recent}<div class="k">${m.defend ? "Repel boarders" : m.boarding ? "Boarding action" : "Mission"}</div><h2>${esc(m.title)}</h2>${line ? `<p class="lore">${esc(line)}</p>` : ""}<p>${m.defend ? "They are aboard your ship and making for the helm. Down every boarder, or keep them off the helm until the last turn." : m.boarding ? "Fight it out aboard." : "Reach the console marked green (OBJECTIVE) and start it: that wins the mission. Salvage and transmitter side jobs are optional extras, so do them first."} Guards: ${m.guards === "ai" ? "normal" : "<b>alert</b>"}. ${guideLink("guide-goal", "How missions work")}</p><div class="going-in">${crew}</div><p class="small muted">Wounds and deaths carry over. You can withdraw at any time: crew in the dock get away, anyone outside is left behind.</p>`,
      [
        { label: "Loadout…", title: "Weapons, escape items and kit for this mission, from the ship's locker", run: () => crewLoadout(m.crew.map((c) => c.id), "Begin ▶").then(() => { if (C.view.mission && !$("space-dialog").open) showMission({ events: [] }); }) },
        { label: "Begin ▶", primary: true, run: launch },
      ],
    );
    $("space-dialog").oncancel = (ev) => ev.preventDefault();
  }
  // C10: the loadout screen for some of the crew, drawing on the ship's locker. Sends one
  // EquipAll so crew members can swap gear; resolves true if anything was sent.
  async function crewLoadout(ids, goLabel = "Done ✓") {
    const v = C.view, I = C.info;
    const crew = v.crew.filter((m) => m.status !== "dead" && (!ids || ids.includes(m.id)))
      .map((m) => ({ id: m.id, role: m.role, name: m.name, weapon: m.weapon, item: m.item, kit: { ...m.kit } }));
    if (!crew.length) return false;
    const out = await openLoadout({
      title: v.ship.name,
      subtitle: `Swap weapons, escape items and kit with the ship's locker. Kit capacity ${I.kit_capacity}; a breach charge takes ${I.kit_size.charges ?? 2}. Buy more at an outfitter.`,
      goLabel,
      crew,
      weapons: I.weapons,
      items: I.items,
      kitSize: I.kit_size,
      capacity: I.kit_capacity,
      kitMax: Object.fromEntries(Object.entries(I.kits).map(([k, x]) => [k, x.max])),
      stock: v.locker || {},
    });
    if (!out) return false;
    const changed = out.filter((o) => {
      const was = crew.find((c) => c.id === o.id);
      return was.weapon !== o.weapon || (was.item || null) !== (o.item || null) || Object.keys(o.kit).some((k) => (o.kit[k] || 0) !== (was.kit[k] || 0));
    });
    if (!changed.length) return false;
    await act({ type: "EquipAll", loadouts: changed.map((o) => ({ crew: o.id, weapon: o.weapon, item: o.item || "", kit: o.kit })) });
    return true;
  }
  async function launch() {
    C.busy = true;
    try {
      const out = await callJson("campaign_launch");
      if (out.error) { flash(out.error, true); return; }
      close();
      onLaunch(out);
    } finally { C.busy = false; }
  }
  function showReport(res, out) {
    const lines = (out.events || []).filter((e) => e.text && !["check_rolled", "contracts_offered"].includes(e.kind)).map((e) => `<div class="ev ${logClass(e)}">${esc(e.text)}</div>`).join("");
    dialog(`<div class="k">Debrief</div><h2>${res}</h2><div class="sp-log">${lines}</div>`, [{ label: "Back to the ship", primary: true }]);
  }
  function showOver() {
    const v = C.view;
    const win = v.outcome === "campaign_win";
    const arcDone = C.log.filter((e) => e.kind === "arc_advanced").map((e) => `<p class="outcome">${esc(e.text)}</p>`).join("");
    dialog(
      `${sceneHtml(win ? "campaign.win" : "campaign.lose")}<div class="k">Day ${v.day}</div><h2>${win ? "CAMPAIGN WON" : "CAMPAIGN LOST"}</h2><p>${esc(v.outcome_reason || "")}</p>${win ? arcDone : ""}<p class="alpha-nudge">Alpha playtest — tell us how the campaign felt (takes about two minutes).</p>`,
      [{ label: "New campaign", primary: true, run: newRun }, { label: "Give feedback", cls: "alpha-cta", keep: true, run: onFeedback }, { label: "Skirmish", run: exit }],
    );
  }
  let flashTimer = null;
  function flash(text, bad = false) {
    if (bad) sfx.ui("deny");
    const el = $("space-flash");
    el.textContent = text; el.hidden = false;
    clearTimeout(flashTimer);
    flashTimer = setTimeout(() => (el.hidden = true), 4200);
  }

  // ---- open, close, start ------------------------------------------------------------------
  function open() {
    $("space").hidden = false;
    refreshTopH();
    C.clockLast = performance.now();
    C.open = true;
    scheduleDraw();
    updateNavUi();
    syncAudio();
    sfx.bed(false);
  }
  // Leaving for a mission or the skirmish: the mission tracks return and the ship falls quiet.
  function close() {
    battleUi.close();
    C.resumeBase = C.colony;
    leaveBase(false);
    $("space").hidden = true; C.open = false; keys.clear(); tip(null); $("space-course").hidden = true;
    if (sysRaf) { cancelAnimationFrame(sysRaf); sysRaf = 0; }
    C.cardX = NaN; C.cardY = NaN;
    C.clockFrac = 0; C.clockLast = 0; updateNavUi();
    music.setScene("mission");
    ambience.set({ active: false });
    sfx.bed(true);
  }
  function exit() { close(); onExit(); }
  async function start(fresh = false, identity = null) {
    battleUi.close();
    open();
    setStatus("Loading the campaign…");
    const saved = !fresh && storage.get(SAVE_KEY);
    let out = saved ? await callJson("campaign_load", saved).catch(() => null) : null;
    if (!out) {
      const seed = Math.floor(Math.random() * 1e6);
      out = await callJson("campaign_new", seed, identity ? JSON.stringify(identity) : "");
      C.log = [];
    }
    C.sel = null; C.tab = "jobs"; C.follow = null; C.landedAt = null;
    leaveBase(false);
    C.autopilot = !(out.view && out.view.free_flight);
    C.lastSpeed = DEFAULT_SPEED; C.helmSpeed = HELM_SPEED;
    C.speed = C.autopilot ? DEFAULT_SPEED : HELM_SPEED; C.clockFrac = 0; C.clockLast = 0;
    C.manual = null;
    snapCamera(1, 0, 0);
    updateNavUi();
    take(out);
    // Open centred on the ship and keep following it until the player pans or picks a body.
    focusShip(1);
    snapCamera(C.tzoom, C.tpanX, C.tpanY);
    afterAct({ events: out.log && !saved ? out.log : [] });
    if (!saved || fresh) dialog(`<div class="k">${esc(C.info.title)}</div><h2>The ${esc(C.view.ship.name)}</h2><p>${esc((out.log[0] || {}).text || "")}</p><p class="small muted">Click a station to plot a course. Missions use the usual tactical screen; wounds, deaths and kit carry over between them.</p>`, [{ label: "Begin", primary: true, run: () => { if (!onboardingSeen()) runOnboarding(); } }]);
    setStatus("Campaign");
  }
  async function afterMission(out) {
    open();
    const win = (out.events || []).some((e) => e.kind === "mission_ended" && e.data.win);
    if (out.error) { flash(out.error, true); return; }
    if (out.view.transit || out.view.encounter) {
      C.report = win ? "Mission complete" : "Mission failed";
      take(out);
      showReport(C.report, out);
      C.report = null;
      afterActLater(out);
      return;
    }
    take(out);
    side(); top();
    if (out.view.outcome) return showOver();
    showReport(win ? "Mission complete" : "Mission failed", out);
    if (C.resumeBase && out.view.station) enterBase();
    C.resumeBase = false;
  }
  function afterActLater(out) {
    const d = $("space-dialog");
    const go = () => { d.removeEventListener("close", go); afterAct({ events: [] }); };
    d.addEventListener("close", go);
  }

  $("colony-back").onclick = () => leaveBase();
  $("colony-rl").onclick = () => colony.rotate(-1);
  $("colony-rr").onclick = () => colony.rotate(1);
  const closeMenus = () => document.querySelectorAll("#space-top details[open]").forEach((d) => d.removeAttribute("open"));
  document.addEventListener("pointerdown", (ev) => { if (C.open && !ev.target.closest("#space-top details")) closeMenus(); });
  $("sp-skirmish").onclick = () => { closeMenus(); exit(); };
  $("sp-new").onclick = async () => { closeMenus(); if (await ask("Start a new campaign? The current one is lost.", { yes: "New campaign" })) newRun(); };
  $("sp-help").onclick = () => $("space-help").showModal();
  $("onboard-again").onclick = () => { $("space-help").close(); runOnboarding(); };
  $("sp-help-m").onclick = () => { closeMenus(); $("space-help").showModal(); };
  $("sp-codex-m").onclick = () => { closeMenus(); openCodex(); };
  $("sp-codex").onclick = () => openCodex();
  loadScenes();
  document.addEventListener("click", (ev) => { if (ev.target.closest("[data-close]")) selectDest(null); });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      if (sysRaf) { cancelAnimationFrame(sysRaf); sysRaf = 0; }
    } else if (C.open && !sysRaf) {
      C.clockLast = performance.now();
      C.lastFrame = 0;
      scheduleDraw();
    }
  });

  return {
    start, open, close, afterMission, isOpen: () => C.open, state: C, hasSave: () => !!storage.get(SAVE_KEY),
    screenOf: (sid) => stationScreen(sid, currentDay()), // for automated checks
    bodyScreenOf: (bid) => bodyScreen(bid, currentDay()),
    focusBody, setPreset, setSpeed, toggleAutopilot, dockAt,
    colony, enterBase, leaveBase,
  };
}

const COLOR_CACHE_MAX = 1024;
const hexACache = new Map();
function hexA(hex, a) {
  const k = `${hex}|${a}`;
  let out = hexACache.get(k);
  if (out !== undefined) return out;
  const n = parseInt(hex.slice(1), 16);
  out = `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
  if (hexACache.size >= COLOR_CACHE_MAX) hexACache.clear();
  hexACache.set(k, out);
  return out;
}
const lightenCache = new Map();
function lighten(hex, k = 0.45) {
  const key = `${hex}|${k}`;
  let out = lightenCache.get(key);
  if (out !== undefined) return out;
  const n = parseInt(hex.slice(1), 16);
  const f = (c) => Math.min(255, Math.round(c + (255 - c) * k));
  out = `rgb(${f((n >> 16) & 255)},${f((n >> 8) & 255)},${f(n & 255)})`;
  if (lightenCache.size >= COLOR_CACHE_MAX) lightenCache.clear();
  lightenCache.set(key, out);
  return out;
}
const darkenCache = new Map();
function darken(hex, k = 0.5) {
  const key = `${hex}|${k}`;
  let out = darkenCache.get(key);
  if (out !== undefined) return out;
  const n = parseInt(hex.slice(1), 16);
  const f = (c) => Math.max(0, Math.round(c * (1 - k)));
  out = `rgb(${f((n >> 16) & 255)},${f((n >> 8) & 255)},${f(n & 255)})`;
  if (darkenCache.size >= COLOR_CACHE_MAX) darkenCache.clear();
  darkenCache.set(key, out);
  return out;
}
