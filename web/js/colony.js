// Walkable colony bases (docs/browser-build.md, "Colony bases"). Presentation only: the crew
// walk round the docked station's base and each point opens a dock panel, whose buttons are
// the usual campaign actions in system.js. Walking changes no rule and is not saved.

import { Camera } from "./iso.js";
import { draw } from "./render.js";
import { touchGestures } from "./touch.js";

const WALK = 4.2;            // squares a second
const STROLL = 1.7;          // squares a second for people going about their business
const PAUSE = [2.5, 8];      // seconds a person stands before moving on
const DIRS = [[1, 0], [-1, 0], [0, 1], [0, -1]];
const key = (p) => `${p[0]},${p[1]}`;

export function initColony({ canvas, onPoint, onLeave, onTalk = () => {}, sfx = { ui() {} }, sideWidth = () => 380 }) {
  const ctx = canvas.getContext("2d");
  const K = {
    open: false, info: null, infoView: null, viewStatic: null, visibleRows: null, darkRows: null,
    gridStrings: null, objects: [], doorEntries: [], pointEntries: [], emptyMap: new Map(), emptyArr: [],
    cam: null, grid: null, units: [], npcs: [], at: null, goal: null,
    hover: null, drag: null, dragged: false, last: 0, raf: 0, talk: null, pointAt: new Map(), kioskColour: new Map(),
  };
  const W = () => canvas.clientWidth || innerWidth;
  const H = () => canvas.clientHeight || innerHeight;

  // ---- the floor plan ----------------------------------------------------------------------
  const passable = (x, y) => {
    const b = K.info;
    return x >= 0 && y >= 0 && x < b.width && y < b.height && b.blocked[y][x] === "0";
  };
  function bfs(from, to) {
    const goal = key(to);
    const prev = new Map([[key(from), null]]);
    const todo = [from];
    let head = 0;
    while (head < todo.length) {
      const p = todo[head++];
      if (key(p) === goal) {
        const path = [];
        for (let q = p; q; q = prev.get(key(q))) path.push(q);
        path.pop();
        return path.reverse();
      }
      for (const [dx, dy] of DIRS) {
        const q = [p[0] + dx, p[1] + dy];
        const kq = key(q);
        if (!prev.has(kq) && passable(q[0], q[1])) { prev.set(kq, p); todo.push(q); }
      }
    }
    return null;
  }
  // Floor squares nearest `p` (by walking), for the rest of the crew to gather on.
  function around(p, n, avoid) {
    const out = [];
    const seen = new Set([key(p)]);
    const todo = [p];
    let head = 0;
    while (head < todo.length && out.length < n) {
      const c = todo[head++];
      for (const [dx, dy] of DIRS) {
        const q = [c[0] + dx, c[1] + dy];
        const kq = key(q);
        if (seen.has(kq) || !passable(q[0], q[1])) continue;
        seen.add(kq);
        todo.push(q);
        if (!avoid.has(kq) && K.info.static[q[1]][q[0]] === ".") out.push(q);
        if (out.length >= n) break;
      }
    }
    return out;
  }
  const tileOf = (u) => [Math.round(u.pos[0]), Math.round(u.pos[1])];
  const leader = () => K.units[0];

  // ---- people going about their business (campaign rule W4; presentation only) -------------
  // Residents walk round their room (or the base, or stand still, per bases.toml); crews of
  // craft in port (`info.crowd`) come off the berth and roam the base. A seeded generator
  // keeps the same base on the same day looking the same.
  function seeded(text) {
    let h = 2166136261;
    for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
    return () => {
      h = (h + 0x6d2b79f5) | 0;
      let t = Math.imul(h ^ (h >>> 15), 1 | h);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  const roomOf = (p) => K.info.room_grid[p[1]] && K.info.room_grid[p[1]][p[0]];
  function floorTiles() {
    const out = [];
    for (let y = 0; y < K.info.height; y++) {
      for (let x = 0; x < K.info.width; x++) if (passable(x, y) && K.info.static[y][x] === ".") out.push([x, y]);
    }
    return out;
  }
  function makePeople(info) {
    const rnd = seeded(`${info.station}:${info.day || 0}`);
    const people = info.npcs.map((n, i) => ({
      ...n, id: `npc${i}`, line: 0, pos: [...n.pos], home: [...n.pos],
      wander: passable(n.pos[0], n.pos[1]) ? n.wander || "room" : "still",
    }));
    const berth = (info.points.berth && info.points.berth.pos) || info.spawn;
    const taken = new Set(people.map((n) => key(n.pos)));
    const spots = around(berth, (info.crowd || []).length + 2, taken);
    (info.crowd || []).forEach((c, i) => {
      const at = spots[(i + 2) % Math.max(1, spots.length)] || berth;
      people.push({
        id: `visitor${i}`, name: `${c.role} ${c.name}`, ship: c.ship, colour: c.colour, lines: c.lines, line: 0,
        pos: [...at], home: [...at], wander: "base", visitor: true,
      });
    });
    for (const n of people) { n.path = []; n.wait = 1 + rnd() * PAUSE[1]; n.moving = false; n.vel = null; }
    K.rnd = rnd;
    K.floor = floorTiles();
    return people;
  }
  function nextGoal(n) {
    const rnd = K.rnd;
    let pool;
    if (n.wander === "room") {
      const r = roomOf(n.home);
      pool = K.floor.filter((p) => roomOf(p) === r);
    } else if (rnd() < 0.5) {
      // somewhere with something to do: beside a point or a counter
      pool = Object.values(K.info.points).flatMap((p) => around(p.pos, 3, new Set([key(p.pos)])));
    } else {
      pool = K.floor;
    }
    const busy = new Set(K.npcs.filter((m) => m !== n).map((m) => key(m.path.length ? m.path[m.path.length - 1] : tileOf(m))));
    for (const u of K.units) busy.add(key(tileOf(u)));
    pool = pool.filter((p) => !busy.has(key(p)));
    for (let tries = 0; tries < 6 && pool.length; tries++) {
      const q = pool[Math.floor(rnd() * pool.length)];
      const path = bfs(tileOf(n), q);
      if (path && path.length) return path.slice(0, 18);
    }
    return [];
  }
  function stepPeople(dt) {
    const talking = K.talk && K.talk.npc;
    for (const n of K.npcs) {
      if (n.wander === "still") continue;
      if (n.id === talking || n.held) { n.moving = false; n.vel = null; if (!n.path.length) continue; }
      if (!n.path.length) {
        n.moving = false; n.vel = null;
        n.wait -= dt;
        if (n.wait > 0 || n.id === talking || n.held) continue;
        n.path = nextGoal(n);
        n.wait = PAUSE[0] + K.rnd() * (PAUSE[1] - PAUSE[0]);
        continue;
      }
      const [tx, ty] = n.path[0];
      // give way to the crew: wait rather than walk through them
      if (K.units.some((u) => key(tileOf(u)) === key([tx, ty]))) { n.moving = false; n.wait = 0.4; n.path = []; continue; }
      const dx = tx - n.pos[0], dy = ty - n.pos[1];
      const d = Math.hypot(dx, dy);
      const go = STROLL * dt;
      n.moving = true;
      n.vel = [dx, dy];
      if (d <= go) { n.pos = [tx, ty]; n.path.shift(); }
      else n.pos = [n.pos[0] + (dx / d) * go, n.pos[1] + (dy / d) * go];
    }
  }
  const personAt = (p) => K.npcs.find((n) => key(tileOf(n)) === key(p));

  // ---- open and close ---------------------------------------------------------------------
  function scheduleLoop() {
    if (K.open && !document.hidden && !K.raf) K.raf = requestAnimationFrame(loop);
  }
  function open(info, crew) {
    K.info = info;
    K.infoView = { width: info.width, height: info.height, room_grid: info.room_grid, rooms: info.rooms, extraction_room: info.extraction_room };
    K.grid = info.static.map((r) => r.split(""));
    K.gridStrings = K.grid.map((r) => r.join(""));
    K.visibleRows = Array.from({ length: info.height }, () => "1".repeat(info.width));
    K.darkRows = Array.from({ length: info.height }, () => "0".repeat(info.width));
    K.doorEntries = Object.entries(info.doors);
    K.pointEntries = Object.entries(info.points);
    K.pointAt = new Map(K.pointEntries.map(([id, p]) => [key(p.pos), id]));
    K.kioskColour = new Map();
    for (const o of info.objects) {
      if (o.kind !== "kiosk") continue;
      let best = null, bd = 3; // a counter for a service this station lacks stays dark
      for (const p of Object.values(info.points)) {
        const d = Math.abs(p.pos[0] - o.pos[0]) + Math.abs(p.pos[1] - o.pos[1]);
        if (d < bd) { bd = d; best = p.colour; }
      }
      K.kioskColour.set(key(o.pos), best || "#55606e");
    }
    K.objects = info.objects.map((o) => ({ ...o, colour: o.kind === "kiosk" ? K.kioskColour.get(key(o.pos)) : undefined }));
    K.viewStatic = {
      grid: K.gridStrings, visible: K.visibleRows, dark: K.darkRows, markers: K.emptyArr, turn: 0,
      env: { doors: {}, windows: {}, pipes: {}, power: {}, objective_done: true },
    };
    const spawn = info.spawn;
    const spots = [spawn, ...around(spawn, 4, new Set([key(spawn)]))];
    K.units = crew.map((m, i) => ({ ...m, pos: [...spots[i % spots.length]], path: [], moving: false, vel: null }));
    K.npcs = makePeople(info);
    K.at = null; K.goal = null; K.talk = null; K.hover = null;
    K.cam = new Camera(info.width, info.height);
    frame();
    canvas.hidden = false;
    K.open = true;
    K.last = performance.now();
    scheduleLoop();
  }
  function close() {
    K.open = false;
    if (K.raf) { cancelAnimationFrame(K.raf); K.raf = 0; }
    canvas.hidden = true;
    K.info = null; K.infoView = null; K.viewStatic = null; K.visibleRows = null; K.darkRows = null;
    K.gridStrings = null; K.objects = K.emptyArr; K.doorEntries = K.emptyArr; K.pointEntries = K.emptyArr;
  }
  // The crew changed (healed, hired, wounded): keep everyone where they stand.
  function refresh(crew) {
    if (!K.open) return;
    const by = new Map(K.units.map((u) => [u.id, u]));
    const taken = new Set(K.units.map((u) => key(tileOf(u))));
    const spare = around(tileOf(leader() || { pos: K.info.spawn }), crew.length, taken);
    K.units = crew.map((m) => {
      const u = by.get(m.id);
      return u ? { ...u, ...m } : { ...m, pos: [...(spare.shift() || K.info.spawn)], path: [], moving: false };
    });
  }
  function frame() {
    const vw = W() - sideWidth(), vh = H() - 60;
    K.cam.frame(vw, vh);
    K.cam.panY += 52;
  }

  // ---- walking ------------------------------------------------------------------------------
  // Walk the leader to a square (a point, a person or any floor); the others gather round.
  function walkTo(target, goal = null) {
    const L = leader();
    if (!L) return false;
    const path = bfs(tileOf(L), target);
    if (!path) { sfx.ui("deny"); return false; }
    L.path = path;
    K.goal = goal;
    if (K.at) { K.at = null; onPoint(null); }
    if (!goal || !goal.npc) for (const m of K.npcs) m.held = false;
    const spots = around(target, K.units.length - 1, new Set([key(target)]));
    K.units.slice(1).forEach((u, i) => {
      const to = spots[i];
      const p = to && bfs(tileOf(u), to);
      u.path = p || [];
    });
    if (!path.length) arrive();
    return true;
  }
  function walkToPoint(pid) {
    const p = K.info && K.info.points[pid];
    return p ? walkTo(p.pos, { point: pid }) : false;
  }
  function walkToNpc(n) {
    const L = leader();
    // they finish the square they are on and wait for you
    for (const m of K.npcs) m.held = false;
    n.held = true;
    n.path = n.path.slice(0, 1);
    const at = n.path.length ? n.path[0] : tileOf(n);
    const opts = DIRS.map(([dx, dy]) => [at[0] + dx, at[1] + dy]).filter(([x, y]) => passable(x, y));
    let best = null;
    for (const q of opts) {
      const p = bfs(tileOf(L), q);
      if (p && (!best || p.length < best.len)) best = { q, len: p.length };
    }
    if (best) walkTo(best.q, { npc: n.id });
  }
  function arrive() {
    const g = K.goal;
    K.goal = null;
    if (!g) return;
    if (g.point) {
      K.at = g.point;
      sfx.ui("tick");
      onPoint(g.point);
    } else if (g.npc) {
      const n = K.npcs.find((x) => x.id === g.npc);
      if (n) n.held = false;
      if (n && n.lines.length) {
        K.talk = { npc: n.id, text: n.lines[n.line % n.lines.length], until: performance.now() + 5000 };
        n.line++;
        n.wait = Math.max(n.wait, 6);
        onTalk(n.ship ? `${n.name} (${n.ship})` : n.name, K.talk.text);
      }
    }
  }
  function step(dt) {
    for (const u of K.units) {
      if (!u.path.length) { u.moving = false; u.vel = null; continue; }
      const [tx, ty] = u.path[0];
      const dx = tx - u.pos[0], dy = ty - u.pos[1];
      const d = Math.hypot(dx, dy);
      const go = WALK * dt * (u.status === "wounded" ? 0.7 : 1);
      u.moving = true;
      u.vel = [dx, dy];
      if (d <= go) {
        u.pos = [tx, ty];
        u.path.shift();
        if (!u.path.length && u === leader()) arrive();
      } else {
        u.pos = [u.pos[0] + (dx / d) * go, u.pos[1] + (dy / d) * go];
      }
    }
    stepPeople(dt);
    // doors slide open while anyone is beside or in them
    for (const [, p] of K.doorEntries) {
      const px = p[0], py = p[1];
      let near = false;
      for (let i = 0; i < K.units.length; i++) {
        const u = K.units[i];
        if (Math.abs(u.pos[0] - px) + Math.abs(u.pos[1] - py) < 1.6) { near = true; break; }
      }
      if (!near) {
        for (let i = 0; i < K.npcs.length; i++) {
          const n = K.npcs[i];
          if (Math.abs(n.pos[0] - px) + Math.abs(n.pos[1] - py) < 1.6) { near = true; break; }
        }
      }
      const ch = near ? "'" : "+";
      if (K.grid[py][px] !== ch) {
        K.grid[py][px] = ch;
        K.gridStrings[py] = K.grid[py].join("");
      }
    }
  }

  // ---- drawing ------------------------------------------------------------------------------
  function scene(t) {
    const marks = new Map();
    const badges = [];
    const hoverKey = K.hover ? key(K.hover) : null;
    for (let i = 0; i < K.pointEntries.length; i++) {
      const [id, p] = K.pointEntries[i];
      const pk = key(p.pos);
      const on = K.at === id || hoverKey === pk;
      const a = on ? 0.5 : 0.22 + 0.1 * Math.sin(t / 400);
      marks.set(pk, { x: p.pos[0], y: p.pos[1], fill: hexA(p.colour, a), stroke: hexA(p.colour, 0.9), lw: on ? 3 : 2 });
      badges.push({ pos: p.pos, text: p.label, colour: hexA(p.colour, K.at === id ? 1 : 0.85), ink: "#0b0f18", z: 64 });
    }
    const units = K.units.map((u, i) => ({
      id: u.id, kind: "unit", side: "crew", role: u.role, status: u.status, pos: u.pos, glyph: "",
      moving: u.moving, vel: u.vel, selected: i === 0, label: "",
    }));
    for (const n of K.npcs) {
      units.push({ id: n.id, kind: "unit", side: "npc", pos: n.pos, status: "ok", body: n.colour, badge: "…", badgeColour: n.colour, noPips: true, moving: n.moving, vel: n.vel });
      if (K.talk && K.talk.npc === n.id) {
        if (t > K.talk.until) K.talk = null;
        else badges.push({ pos: n.pos, text: `${n.name}: ${K.talk.text}`, colour: "rgba(240,244,255,.95)", ink: "#0b0f18", z: 80 });
      } else if (hoverKey && hoverKey === key(tileOf(n))) {
        badges.push({ pos: n.pos, text: n.ship ? `${n.name} · ${n.ship}` : n.name, colour: hexA(n.colour, 0.9), ink: "#0b0f18", z: 70 });
      }
    }
    const paths = [];
    const L = leader();
    if (L && L.path.length) paths.push({ pts: [L.pos, ...L.path], colour: "rgba(95,211,230,.55)", width: 3, dash: [6, 6] });
    return {
      info: K.infoView,
      view: K.viewStatic,
      doorAt: K.emptyMap, pipeAt: K.emptyMap, windowAt: K.emptyMap,
      marks, paths, lines: K.emptyArr, badges, ghosts: K.emptyArr, units, objects: K.objects, lastKnown: K.emptyArr,
      showLabels: false, hoverKey, hover: K.hover,
      hoverColour: "rgba(255,255,255,.7)",
    };
  }
  function loop(now) {
    K.raf = 0;
    if (!K.open || document.hidden) return;
    const dt = Math.min(0.1, (now - K.last) / 1000);
    K.last = now;
    const dpr = devicePixelRatio || 1;
    const w = W(), h = H();
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
      frame();
    }
    step(dt);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    draw(ctx, K.cam, scene(now), w, h, now);
    scheduleLoop();
  }

  // ---- input ----------------------------------------------------------------------------------
  const pick = (ev) => {
    const r = canvas.getBoundingClientRect();
    return K.cam && K.cam.pick(ev.clientX - r.left, ev.clientY - r.top);
  };
  canvas.addEventListener("contextmenu", (ev) => ev.preventDefault());
  canvas.addEventListener("mousedown", (ev) => {
    if (ev.button === 2 || ev.button === 1) { K.drag = { x: ev.clientX, y: ev.clientY, px: K.cam.panX, py: K.cam.panY }; ev.preventDefault(); }
  });
  window.addEventListener("mouseup", () => { K.drag = null; });
  canvas.addEventListener("mousemove", (ev) => {
    if (!K.open) return;
    if (K.drag) {
      K.cam.panX = K.drag.px + ev.clientX - K.drag.x;
      K.cam.panY = K.drag.py + ev.clientY - K.drag.y;
      return;
    }
    K.hover = pick(ev);
    const hk = K.hover && key(K.hover);
    const over = hk && (K.pointAt.has(hk) || personAt(K.hover) || pointOfKiosk(K.hover));
    canvas.style.cursor = over ? "pointer" : "default";
  });
  canvas.addEventListener("mouseleave", () => { K.hover = null; });
  // A kiosk or counter stands for the point beside it.
  function pointOfKiosk(p) {
    if (!K.info.objects.some((o) => o.kind === "kiosk" && key(o.pos) === key(p))) return null;
    let best = null, bd = 3;
    for (const [id, q] of Object.entries(K.info.points)) {
      const d = Math.abs(q.pos[0] - p[0]) + Math.abs(q.pos[1] - p[1]);
      if (d < bd) { bd = d; best = id; }
    }
    return best;
  }
  canvas.addEventListener("click", (ev) => {
    if (!K.open) return;
    const p = pick(ev);
    if (!p) return;
    const pid = K.pointAt.get(key(p)) || pointOfKiosk(p);
    if (pid) return void walkToPoint(pid);
    const n = personAt(p);
    if (n) return walkToNpc(n);
    if (passable(p[0], p[1])) walkTo(p);
    else sfx.ui("deny");
  });
  canvas.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const f = ev.deltaY < 0 ? 1.15 : 1 / 1.15;
    const r = canvas.getBoundingClientRect();
    const mx = ev.clientX - r.left, my = ev.clientY - r.top;
    const z = Math.max(0.4, Math.min(2.6, K.cam.zoom * f));
    const k = z / K.cam.zoom;
    K.cam.panX = mx - (mx - K.cam.panX) * k;
    K.cam.panY = my - (my - K.cam.panY) * k;
    K.cam.zoom = z;
  }, { passive: false });
  touchGestures(canvas, {
    enabled: () => K.open && !!K.cam,
    pan(dx, dy) { K.cam.panX += dx; K.cam.panY += dy; },
    zoom(f, x, y) {
      const r = canvas.getBoundingClientRect();
      const mx = x - r.left, my = y - r.top;
      const z = Math.max(0.4, Math.min(2.6, K.cam.zoom * f));
      const k = z / K.cam.zoom;
      K.cam.panX = mx - (mx - K.cam.panX) * k;
      K.cam.panY = my - (my - K.cam.panY) * k;
      K.cam.zoom = z;
    },
  });
  function rotate(d) {
    K.cam.rot = (K.cam.rot + d + 4) % 4;
    frame();
  }
  window.addEventListener("keydown", (ev) => {
    if (!K.open || document.querySelector("dialog[open]") || ev.target.closest("input, select, textarea")) return;
    const k = ev.key.toLowerCase();
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    if (k === "q") rotate(-1);
    else if (k === "e") rotate(1);
    else if (k === "home" || k === "0") frame();
    else if (k === "escape") { ev.preventDefault(); onLeave(); }
  });
  window.addEventListener("resize", () => { if (K.open) frame(); });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      if (K.raf) { cancelAnimationFrame(K.raf); K.raf = 0; }
    } else if (K.open && !K.raf) {
      K.last = performance.now();
      scheduleLoop();
    }
  });

  return {
    open, close, refresh, walkTo, walkToPoint, rotate,
    isOpen: () => K.open,
    at: () => K.at,
    // for automated checks (window.__cold_orbit.colony)
    state: K,
    leaderTile: () => (leader() ? tileOf(leader()) : null),
    screenOf: (p) => K.cam.toScreen(p[0], p[1], 0),
  };
}

function hexA(hex, a) {
  if (!hex.startsWith("#")) return hex;
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}
