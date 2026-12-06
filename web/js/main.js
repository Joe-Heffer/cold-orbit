// Cold Orbit browser front end. All rules run in Python inside worker.js; this module
// draws what the crew can see, builds the crew's plan and plays back each turn.

import { Camera } from "./iso.js";
import { draw, ROLE_COLOUR, ROLE_LETTER } from "./render.js";
import { BeatAnim, BEAT_MS, END_HOLD } from "./anim.js";
import { initMusic } from "./music.js";
import { sprites, loadSprites, setSpritesEnabled } from "./sprites.js";
import { initSfx } from "./sfx.js";
import { initAmbience } from "./ambience.js";
import { initVoice } from "./voice.js";
import { Trauma, Bursts, approach, reducedMotion } from "./feel.js";
import { initSpace, SAVE_KEY } from "./system.js";
import { initFeedback } from "./feedback.js";
import { openManifest } from "./manifest.js";
import { playIntro } from "./intro.js";
import { initVista } from "./vista.js";
import { ask } from "./ask.js";
import { portraitHtml, paintAll } from "./portrait.js";

const $ = (id) => document.getElementById(id);
const key = (p) => `${p[0]},${p[1]}`;
const same = (a, b) => a && b && a[0] === b[0] && a[1] === b[1];
const cheb = (a, b) => Math.max(Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1]));
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const ROLE_NAME = { engineer: "Engineer", gunner: "Gunner", scout: "Scout", leader: "Leader" };
const ROLE_ABOUT = {
  engineer: "Works gravity, power and doors at consoles; blows holes in walls",
  gunner: "Bank shots off walls, slow grenades",
  scout: "Listen, tag guards, plant decoys",
  leader: "Orders: shift an ally’s action to another beat",
};

// ---- worker bridge ------------------------------------------------------------------
const worker = new Worker(new URL("../worker.js", import.meta.url));
const pending = new Map();
let nextId = 1;
let readyRes, readyRej;
const ready = new Promise((res, rej) => { readyRes = res; readyRej = rej; });
worker.onmessage = ({ data }) => {
  if (data.progress) { setStatus(data.progress); $("loading-text").textContent = data.progress; }
  else if (data.ready) readyRes(data.maps);
  else if (data.fatal) { setStatus("Could not start: " + data.fatal); $("loading-text").textContent = "Could not start: " + data.fatal; readyRej(data.fatal); }
  else if (pending.has(data.id)) {
    const { res, rej } = pending.get(data.id);
    pending.delete(data.id);
    data.error ? rej(new Error(data.error)) : res(data.result);
  }
};
function call(fn, ...args) {
  return new Promise((res, rej) => {
    const id = nextId++;
    pending.set(id, { res, rej });
    worker.postMessage({ id, fn, args });
  });
}
const callJson = async (fn, ...args) => JSON.parse(await call(fn, ...args));
const setStatus = (t) => ($("status").textContent = t);

// ---- state --------------------------------------------------------------------------
const S = {
  info: null, view: null, plan: {}, sel: null, beat: 0, tool: null, step: null,
  opts: new Map(), previews: new Map(), reach: new Map(),
  hover: null, shift: false, problems: [], validateToken: 0, busy: false,
  pb: null, showLabels: false, log: [], gait: "run",
};
let cam = null;
// Game feel (feel.js): screen shake, planning ripples, and timings of small reactions.
const trauma = new Trauma();
const bursts = new Bursts();
const FEEL = { hop: null, selAt: 0, denyAt: -1e9, just: null, hoverDraw: null, lastNow: 0 };

const unitById = (uid) => S.view.units.find((u) => u.id === uid);
const alive = (u) => u && (u.status === "ok" || u.status === "wounded");
const livingUnits = () => S.view.units.filter(alive);
const guardsInSight = () => S.view.entities.filter((e) => e.kind === "unit" && e.side === "guard" && e.status !== "dead");

function emptyPlan() {
  S.plan = {};
  for (const u of livingUnits()) S.plan[u.id] = Array(S.info.rules.beats).fill(null);
}

function atFor(uid, idx) {
  let at = unitById(uid).pos;
  for (let i = 0; i < idx; i++) {
    const a = S.plan[uid][i];
    if (a && a.type === "Move" && S.view.env.gravity) at = a.path[a.path.length - 1];
  }
  return at;
}
// B1 to B3: the stance a unit will have at the start of beat `idx`, by the plan.
const GAIT_STANCE = { run: "stand", sneak: "crouch", crawl: "prone" };
const STANCE_NAME = { stand: "standing", crouch: "crouching", prone: "prone" };
function stanceFor(uid, idx) {
  let st = unitById(uid).stance || "stand";
  for (let i = 0; i < idx; i++) {
    const a = S.plan[uid][i];
    if (a && a.type === "Move") st = GAIT_STANCE[a.gait || "run"];
    else if (a && a.type === "Stance") st = a.stance;
  }
  return st;
}
// Stance during beat `idx` (after phase 1 and 2): what shots on that beat use.
function stanceDuring(uid, idx) {
  const a = S.plan[uid][idx];
  if (a && a.type === "Move") return GAIT_STANCE[a.gait || "run"];
  if (a && a.type === "Stance") return a.stance;
  return stanceFor(uid, idx);
}
const gaitRange = (g) => ({ run: S.info.rules.move_range, sneak: S.info.rules.sneak_range, crawl: S.info.rules.crawl_range }[g] ?? S.info.rules.move_range);
const apUsed = (uid) => S.plan[uid].filter((a) => a && a.type !== "Wait").length;
const apLeft = (uid) => unitById(uid).ap - apUsed(uid);

const ACTION_INFO = {
  Move: { ic: "➜", name: "Move" }, Shoot: { ic: "⌖", name: "Shoot" }, Aim: { ic: "⊕", name: "Aim" }, Overwatch: { ic: "◎", name: "Overwatch" },
  Bank: { ic: "↯", name: "Bank shot" }, Throw: { ic: "●", name: "Grenade" }, Interact: { ic: "⚙", name: "Use" },
  Shove: { ic: "✋", name: "Shove" }, Listen: { ic: "◉", name: "Listen" }, Tag: { ic: "⌑", name: "Tag" },
  PlantDecoy: { ic: "◈", name: "Decoy" }, PlantCharge: { ic: "✸", name: "Breach charge" }, UseItem: { ic: "✚", name: "Item" }, Command: { ic: "★", name: "Order" },
  Wait: { ic: "…", name: "Wait" }, Stance: { ic: "▾", name: "Stance" },
};

// X3: when a charge planted on beat index `i` goes off.
function chargeBlows(i) {
  const n = S.info.rules.beats, at = i + 1 + (S.info.rules.charge_fuse ?? 1);
  return at <= n ? { idx: at - 1, text: `beat ${at}` } : { idx: null, text: at - n === 1 ? "next turn, beat 1" : `next turn, beat ${at - n}` };
}
// Crew members the plan puts inside the blast of a charge planted on beat index `i`.
function chargeVictims(blast, i) {
  const det = chargeBlows(i).idx;
  const pos = det === null
    ? Object.fromEntries(Object.keys(S.plan).map((u) => [u, atFor(u, S.info.rules.beats)]))
    : crewPositionsAt(det);
  return Object.entries(pos).filter(([, p]) => blast.some((b) => same(b, p))).map(([u]) => u);
}
function chargeInfo(uid, i, wall) {
  const o = optsNow(uid, i);
  return o && o.charges ? o.charges.find((c) => same(c.wall, wall)) : null;
}
function chargeDanger(uid, i) {
  const a = S.plan[uid][i];
  if (!a || a.type !== "PlantCharge") return [];
  const c = chargeInfo(uid, i, a.wall);
  return c ? chargeVictims(c.blast, i) : [];
}
function chargesLeft(u) {
  const planned = S.plan[u.id] ? S.plan[u.id].filter((a) => a && a.type === "PlantCharge").length : 0;
  return (u.charges || 0) - planned;
}
const roomName = (r) => (r ? r.replace(/_/g, " ") : "the next room");
const nameList = (ids) => ids.map((id) => ROLE_NAME[unitById(id).role]).join(" and ");

function describe(a, i = null) {
  if (!a) return "";
  const p = (q) => (q ? `${q[0]},${q[1]}` : "");
  switch (a.type) {
    case "Move": return `${{ run: "Move", sneak: "Sneak", crawl: "Crawl" }[a.gait || "run"]} → ${p(a.path[a.path.length - 1])}`;
    case "Stance": return { stand: "Stand up", crouch: "Crouch", prone: "Go prone" }[a.stance] || a.stance;
    case "Shoot": return `Shoot ${p(a.aim)}`;
    case "Aim": return "Aim";
    case "Overwatch": return `Overwatch → ${p(a.aim)}`;
    case "Bank": return `Bank via ${p(a.bounce)}`;
    case "Throw": return `${a.slow ? "Slow gren." : "Grenade"} ${p(a.aim)}`;
    case "Interact": return `${a.feature.replace("power:", "power ")} ${a.value}`;
    case "Shove": return `Shove ${a.dirName || p(a.dir)}`;
    case "Listen": return "Listen";
    case "Tag": return `Tag ${a.target}`;
    case "PlantDecoy": return `Decoy ${p(a.aim)}`;
    case "PlantCharge": return i === null ? `Charge ${p(a.wall)}` : `Charge ${p(a.wall)} · blows ${chargeBlows(i).text.replace("next turn, ", "next turn ")}`;
    case "UseItem": return "Use item";
    case "Command": return `Order ${a.ally}: ${a.from_beat}→${a.to_beat}`;
    case "Wait": return "Wait";
  }
  return a.type;
}

// ---- async helpers with caches -------------------------------------------------------
async function getOpts(uid = S.sel, idx = S.beat) {
  const at = atFor(uid, idx);
  const k = `${uid}@${key(at)}`;
  if (!S.opts.has(k)) S.opts.set(k, await callJson("options", uid, JSON.stringify(at)));
  return S.opts.get(k);
}
function optsNow(uid = S.sel, idx = S.beat) {
  if (!uid || !S.plan[uid]) return null;
  const k = `${uid}@${key(atFor(uid, idx))}`;
  if (!S.opts.has(k)) { getOpts(uid, idx).catch(() => {}); return null; }
  return S.opts.get(k);
}
// Where each crew member stands after the movement phase of beat `idx`, by the plan.
// Shots are traced from there (S1), so this is what a preview must assume.
function crewPositionsAt(idx) {
  const out = {};
  for (const uid of Object.keys(S.plan)) {
    const a = S.plan[uid][idx];
    out[uid] = a && a.type === "Move" && S.view.env.gravity ? a.path[a.path.length - 1] : atFor(uid, idx);
  }
  return out;
}
function preview(kind, uid, at, aim, bounce = null, idx = S.beat) {
  const pos = kind === "throw" ? null : crewPositionsAt(idx);
  const st = kind === "throw" ? null : Object.fromEntries(Object.keys(S.plan).map((u) => [u, stanceDuring(u, idx)]));
  const k = `${kind}|${uid}|${key(at)}|${key(aim)}|${bounce ? key(bounce) : ""}|${pos ? JSON.stringify(pos) : ""}|${st ? JSON.stringify(st) : ""}`;
  if (S.previews.has(k)) return S.previews.get(k);
  S.previews.set(k, null);
  const req = kind === "throw"
    ? callJson("preview_throw", JSON.stringify(at), JSON.stringify(aim))
    : callJson("preview_shot", uid, JSON.stringify(at), JSON.stringify(aim), JSON.stringify(bounce), JSON.stringify(pos), JSON.stringify(st));
  req.then((r) => { S.previews.set(k, r); if (!S.pb) drawTimeline(); }).catch(() => {});
  return null;
}
// M2, M3, M6 among the crew's own planned moves on beat `idx`: who will be blocked by whom.
// Guards can block too, but their plans are secret; this only checks what the player controls.
function crewBumps(idx) {
  const pos = {}, path = {};
  for (const uid of Object.keys(S.plan)) {
    pos[uid] = atFor(uid, idx);
    const a = S.plan[uid][idx];
    path[uid] = a && a.type === "Move" && S.view.env.gravity ? a.path.slice(0, S.info.rules.move_range) : [];
  }
  const stopped = {};
  for (let k = 0; k < S.info.rules.move_range; k++) {
    const want = {};
    for (const u of Object.keys(pos)) if (!stopped[u] && path[u][k]) want[u] = path[u][k];
    let blocked = {};
    let changed = true;
    while (changed) {
      changed = false;
      for (const u of Object.keys(want)) {
        if (blocked[u]) continue;
        const w = want[u];
        for (const v of Object.keys(pos)) {
          if (v === u) continue;
          const vMoving = want[v] && !blocked[v];
          const clash = (want[v] && same(want[v], w))                              // M2
            || (vMoving && same(want[v], pos[u]) && same(pos[v], w))               // M3
            || (same(pos[v], w) && !vMoving);                                       // M6
          if (clash) { blocked[u] = v; changed = true; break; }
        }
      }
    }
    for (const u of Object.keys(want)) {
      if (blocked[u]) { stopped[u] = blocked[u]; continue; }
      pos[u] = want[u];
    }
  }
  return stopped;   // uid -> ally it bumps into
}

// A planned shot that would hit one of our own, given the plan: the ally's id, or null.
function friendlyFire(uid, i) {
  const a = S.plan[uid][i];
  if (!a || !["Shoot", "Bank", "Overwatch"].includes(a.type)) return null;
  const pv = preview("shot", uid, atFor(uid, i), a.aim, a.bounce || null, i);
  if (!pv || !pv.stop || pv.stop.kind !== "unit") return null;
  return S.plan[pv.stop.ref] ? pv.stop.ref : null;
}
function guardReach(pos) {
  const k = key(pos);
  if (S.reach.has(k)) return S.reach.get(k);
  S.reach.set(k, null);
  callJson("reach", JSON.stringify(pos)).then((r) => S.reach.set(k, r)).catch(() => {});
  return null;
}

// ---- targeting -------------------------------------------------------------------------
function squaresWithin(at, range) {
  const out = [];
  for (let y = 0; y < S.info.height; y++)
    for (let x = 0; x < S.info.width; x++) {
      const d = cheb(at, [x, y]);
      if (d > 0 && d <= range) out.push([x, y]);
    }
  return out;
}

// What clicking `p` would do right now, for the hint and the click handler.
function intentAt(p) {
  if (!p || S.pb || S.view.outcome) return null;
  const crewHere = S.view.units.find((u) => alive(u) && same(u.pos, p));
  if (crewHere && (!S.tool || crewHere.id !== S.sel) && !["shoot", "watch", "bank2", "throw", "slow", "item", "charge"].includes(S.tool))
    return { kind: "select", uid: crewHere.id, text: `Select <b>${ROLE_NAME[crewHere.role]}</b>` };
  if (!S.sel || !S.plan[S.sel]) return null;
  const u = unitById(S.sel);
  const at = atFor(S.sel, S.beat);
  const r = S.info.rules;
  const beatTxt = `on beat ${S.beat + 1}`;
  if (S.plan[S.sel][S.beat] === null && apLeft(S.sel) <= 0)
    return { kind: "none", text: `${ROLE_NAME[u.role]} has no actions left this turn. Clear one in the timeline first.` };
  const guard = guardsInSight().find((g) => same(g.pos, p));
  const tool = S.tool || (S.shift ? "watch" : guard ? "shoot" : "move");
  switch (tool) {
    case "move": {
      const o = optsNow();
      if (!o) return null;
      const path = o.moves[key(p)];
      const gait = S.gait || "run";
      if (!path || path.length > gaitRange(gait)) return null;
      const verb = { run: "Run", sneak: "Sneak (crouched, silent)", crawl: "Crawl (prone, silent)" }[gait];
      return { kind: "move", path, gait, text: `${verb} here ${beatTxt}` + (gait === "run" && path.length >= r.run_threshold ? " (running is loud)" : "") };
    }
    case "shoot": case "watch": {
      if (cheb(at, p) === 0 || cheb(at, p) > r.shot_range) return null;
      const pv = preview("shot", S.sel, at, p);
      let what = "";
      const pct = (c) => `${Math.round(100 * c)}%`;
      const odds = pv && pv.chance != null
        ? ` (<b>${pct(pv.chance)}</b> to hit, ${pct(pv.aimed_chance)} after Aim)` : "";
      if (pv && pv.stop) {
        const s = pv.stop;
        what = s.kind === "unit" ? (s.ref.startsWith("g")
          ? (pv.cover ? ` – <b>guard ${s.ref.slice(1)}</b> is in cover: pins it (−${r.pinned_ap_loss} AP next turn), no wound${odds}. Flank it to wound` : ` – hits <b>guard ${s.ref.slice(1)}</b> if it stays put${odds}`)
          : ` – <b style="color:#ff8a80">would hit your ${ROLE_NAME[unitById(s.ref)?.role] || s.ref}, who will be in the way</b>`)
          : s.kind === "screen" ? (s.ref === S.sel ? " – <b style=\"color:#ff8a80\">your own low wall takes the shot: stand up first</b>" : " – stops on the low wall: whoever is there is keeping low")
          : s.kind === "wall" ? " – stops at a wall" : ` – hits the ${s.kind}`;
      }
      if (tool === "watch") return { kind: "watch", aim: p, pv, text: `<b>Overwatch</b> this line ${beatTxt}: fires at the first guard that walks into it` };
      return { kind: "shoot", aim: p, pv, text: `<b>Shoot</b> ${beatTxt}${what}${guard ? ". Guards that move on this beat dodge – Shift-click for overwatch" : ""}` };
    }
    case "bank": {
      const o = optsNow();
      if (!o || !o.banks.some((b) => same(b, p))) return null;
      return { kind: "bank1", bounce: p, text: "Bounce off this wall" };
    }
    case "bank2": {
      const b = S.step;
      if (!b || same(p, b) || cheb(at, b) + cheb(b, p) > r.shot_range) return null;
      return { kind: "bank", bounce: b, aim: p, pv: preview("shot", S.sel, at, p, b), text: `Bank shot via ${key(b)}` };
    }
    case "throw": case "slow": {
      if (cheb(at, p) === 0 || cheb(at, p) > r.throw_range) return null;
      return { kind: tool, aim: p, pv: preview("throw", S.sel, at, p), text: tool === "slow" ? "Slow grenade: goes off a beat later" : `Grenade ${beatTxt}: wounds everything in the blast` };
    }
    case "decoy":
      if (cheb(at, p) === 0 || cheb(at, p) > r.decoy_range) return null;
      return { kind: "decoy", aim: p, text: "Plant a decoy: fake noise for a few beats" };
    case "shove": {
      if (cheb(at, p) !== 1) return null;
      return { kind: "shove", dir: [p[0] - at[0], p[1] - at[1]], text: "Shove whatever is on this square" };
    }
    case "charge": {
      const c = chargeInfo(S.sel, S.beat, p);
      if (!c) return null;
      const when = chargeBlows(S.beat).text;
      const hurt = chargeVictims(c.blast, S.beat);
      const later = chargeBlows(S.beat).idx === null;
      const warn = !hurt.length ? " Anyone next to it on either side is caught in the blast."
        : later ? ` <b style="color:#ffcc80">${nameList(hurt)} must move away on beat 1 next turn.</b>`
        : ` <b style="color:#ff8a80">⚠ ${nameList(hurt)} will be in the blast: plant earlier so there is time to step away.</b>`;
      const what = c.hull
        ? `<b style="color:#ff8a80">Hull wall</b>: opens ${roomName(c.room)} to space. The room vents and pulls loose things out through the hole.`
        : `Opens a way into <b>${roomName(c.into)}</b>.`;
      return { kind: "charge", wall: p, info: c, hurt, text: `<b>Breach charge</b> – blows on ${when}. ${what}${warn}` };
    }
    case "tag":
      return guard ? { kind: "tag", target: guard.id, text: `Tag guard ${guard.id.slice(1)}: you see it for 2 turns` } : null;
    case "item": {
      if (u.item === "smoke" && cheb(at, p) <= r.throw_range && cheb(at, p) > 0) return { kind: "item", aim: p, text: "Smoke here" };
      if (u.item === "breach_seal" && cheb(at, p) <= 1 && Object.values(S.info.windows).some((w) => same(w, p))) return { kind: "item", aim: p, text: "Seal this window" };
      if (u.item === "medical_foam" && cheb(at, p) <= 1) return { kind: "item", aim: same(p, at) ? null : p, text: "Treat a wound" };
      return null;
    }
  }
  return null;
}

function applyIntent(it) {
  if (!it) return;
  switch (it.kind) {
    case "select": selectUnit(it.uid); return;
    case "move": place(it.gait && it.gait !== "run" ? { type: "Move", path: it.path, gait: it.gait } : { type: "Move", path: it.path }); return;
    case "shoot": place({ type: "Shoot", aim: it.aim }); return;
    case "watch": place({ type: "Overwatch", aim: it.aim }); return;
    case "bank1": S.tool = "bank2"; S.step = it.bounce; drawSide(); return;
    case "bank": place({ type: "Bank", bounce: it.bounce, aim: it.aim }); return;
    case "throw": case "slow": place({ type: "Throw", aim: it.aim, slow: it.kind === "slow" }); return;
    case "decoy": place({ type: "PlantDecoy", aim: it.aim }); return;
    case "shove": {
      const names = { "0,-1": "n", "1,-1": "ne", "1,0": "e", "1,1": "se", "0,1": "s", "-1,1": "sw", "-1,0": "w", "-1,-1": "nw" };
      place({ type: "Shove", dir: it.dir, dirName: names[key(it.dir)] });
      return;
    }
    case "tag": place({ type: "Tag", target: it.target }); return;
    case "item": place({ type: "UseItem", aim: it.aim }); return;
    case "charge": place({ type: "PlantCharge", wall: it.wall }); return;
  }
}

// Where on the map an action lands, for the click ripple.
function actionTarget(uid, idx, a) {
  if (a.type === "Move") return a.path[a.path.length - 1];
  if (a.aim) return a.aim;
  return atFor(uid, idx);
}

function place(action) {
  if (!S.sel) return;
  S.plan[S.sel][S.beat] = action;
  const now = performance.now();
  bursts.spawn({ pos: actionTarget(S.sel, S.beat, action), colour: ROLE_COLOUR[unitById(S.sel).role] });
  FEEL.hop = { uid: S.sel, at: now };
  FEEL.just = { key: `${S.sel}:${S.beat}`, at: now };
  sfx.ui("place");
  const next = S.plan[S.sel].findIndex((a, i) => i > S.beat && !a);
  if (next >= 0 && apLeft(S.sel) > 0) S.beat = next;
  S.tool = null; S.step = null;
  planChanged();
  coachEvent("placed");
}

function selectUnit(uid) {
  const u = unitById(uid);
  if (!alive(u) || !S.plan[uid]) return;
  if (S.sel !== uid) {
    FEEL.selAt = performance.now();
    FEEL.hop = { uid, at: FEEL.selAt };
    sfx.ui("select");
  }
  S.sel = uid;
  const free = S.plan[uid].findIndex((a) => !a);
  S.beat = free >= 0 ? free : 0;
  S.tool = null; S.step = null;
  getOpts().then(drawHud).catch(() => {});
  drawHud();
  coachEvent("selected");
}

function setTool(name) {
  S.tool = S.tool === name ? null : name;
  S.step = null;
  const u = unitById(S.sel);
  if (S.tool === "listen") return place({ type: "Listen" });
  if (S.tool === "aim") return place({ type: "Aim" });
  if (S.tool === "wait") return place({ type: "Wait" });
  if (S.tool === "item" && u && (u.item === "tether")) return place({ type: "UseItem", aim: null });
  drawSide();
}

// ---- HUD ------------------------------------------------------------------------------
const TOOLS = [
  ["move", "Move", "➜", "M", "Run up to 3 squares (loud), sneak 2 crouched or crawl 1 prone (silent)."],
  ["stance", "Stance", "▾", "K", "Stand, crouch or go prone on the spot. Crouched or prone behind a low wall, you are hidden from that side."],
  ["shoot", "Shoot", "⌖", "F", "Fire at a square. A guard that moves on the same beat dodges; long shots often miss."],
  ["aim", "Aim", "⊕", "A", "Steady your next shot this turn: better odds. Lost if you move first."],
  ["watch", "Overwatch", "◎", "O", "Cover a line for one beat: shoot the first guard that walks into it."],
  ["bank", "Bank shot", "↯", "B", "Ricochet a shot off a wall (gunner)."],
  ["throw", "Grenade", "●", "G", "Blast everything around where it lands."],
  ["slow", "Slow grenade", "◐", "H", "Goes off a beat later (gunner)."],
  ["interact", "Use", "⚙", "I", "Doors, consoles and the drill, from the next square."],
  ["shove", "Shove", "✋", "X", "Push a crate or unit next to you."],
  ["listen", "Listen", "◉", "L", "Hear further and more precisely this beat (scout)."],
  ["tag", "Tag", "⌑", "T", "Mark a guard in sight; you see it for 2 turns (scout)."],
  ["decoy", "Decoy", "◈", "D", "Fake noise to pull guards away (scout)."],
  ["charge", "Breach charge", "✸", "N", "Stick a charge on a wall straight next to you. It blows on the next beat: a gap into the next room, or a hull breach that vents the room (engineer)."],
  ["item", "Item", "✚", "U", "Use the escape item."],
  ["command", "Order", "★", "C", "If something happens, move an ally’s action to another beat (leader)."],
  ["wait", "Wait", "…", "W", "Do nothing on this beat (free)."],
];

function toolAvailable(u, t) {
  const ab = u.abilities;
  switch (t) {
    case "watch": return S.info.rules.overwatch !== false;
    case "aim": return !!S.info.rules.accuracy;
    case "stance": return S.info.rules.stance !== false;
    case "bank": return ab.includes("bank_shot");
    case "throw": return u.grenades > 0;
    case "slow": return u.slow_grenades > 0;
    case "listen": return ab.includes("listen");
    case "tag": return ab.includes("tag");
    case "decoy": return ab.includes("decoy") && u.decoys > 0;
    case "charge": return ab.includes("breach_charge") && (chargesLeft(u) > 0 || (S.plan[u.id] && S.plan[u.id][S.beat] && S.plan[u.id][S.beat].type === "PlantCharge"));
    case "item": return !!u.item;
    case "command": return ab.includes("command");
    default: return true;
  }
}

function drawSide() {
  const u = S.sel && unitById(S.sel);
  const planning = !S.pb && !S.view.outcome && alive(u);
  $("sel-title").innerHTML = planning
    ? `<span style="color:${ROLE_COLOUR[u.role]}">●</span> ${ROLE_NAME[u.role]} <span class="beat">beat <b>${S.beat + 1}</b> · ${apLeft(u.id)} action${apLeft(u.id) === 1 ? "" : "s"} left</span>`
    : S.pb ? "Watching the turn" : S.view.outcome ? "Mission over" : "Select a crew member";
  const box = $("actions");
  box.innerHTML = "";
  if (planning) {
    for (const [name, label, ic, k, tip] of TOOLS) {
      if (!toolAvailable(u, name)) continue;
      const b = document.createElement("button");
      b.innerHTML = `<span class="ic">${ic}</span>${label}<span class="k">${k}</span>`;
      b.title = tip;
      b.className = (S.tool === name || (S.tool === "bank2" && name === "bank") ? "on " : "") + (name === "watch" ? "watch" : "");
      b.onclick = () => setTool(name);
      box.appendChild(b);
    }
  }
  drawPrompt(u, planning);
  const lock = S.busy || !!S.pb || !!S.view.outcome;
  $("end").disabled = $("auto").disabled = $("clear").disabled = lock;
  $("replay-last").disabled = S.busy || !!S.pb || !S.lastPb;
}

function drawPrompt(u, planning) {
  const pr = $("prompt");
  pr.innerHTML = "";
  if (!planning) return;
  const r = S.info.rules;
  const choice = (items) => {
    const row = document.createElement("div");
    row.className = "choices";
    for (const [label, fn] of items) {
      const b = document.createElement("button");
      b.textContent = label;
      b.onclick = fn;
      row.appendChild(b);
    }
    pr.appendChild(row);
  };
  const text = {
    move: "Pick a gait, then click a lit square.",
    shoot: `Click a square up to ${r.shot_range} away. Hover to see what the shot hits.`,
    watch: "Click a square to cover the line to it for this beat.",
    bank: "Click a highlighted wall square to bounce off.",
    bank2: "Now click the square to aim at.",
    throw: `Click a square up to ${r.throw_range} away.`,
    slow: `Click a square up to ${r.throw_range} away.`,
    decoy: `Click a square up to ${r.decoy_range} away.`,
    shove: "Click a square next to you, or pick a direction.",
    tag: "Click a guard in sight.",
    charge: "Click a marked wall straight next to you (not diagonal). It blows on the next beat, so plan a move away.",
    item: u.item === "breach_seal" ? "Click a window next to you to seal it." : u.item === "smoke" ? "Click a square for smoke." : "Click yourself or an adjacent ally.",
  }[S.tool];
  const gaitRow = () => {
    if (r.stance === false) return;
    const row = document.createElement("div");
    row.className = "choices gaits";
    for (const [g, label, tip] of [["run", "Run", `stand, up to ${r.move_range}, loud`], ["sneak", "Sneak", `crouch, up to ${r.sneak_range}, silent`], ["crawl", "Crawl", `prone, up to ${r.crawl_range}, silent`]]) {
      const b = document.createElement("button");
      b.textContent = label;
      b.title = tip;
      b.dataset.gait = g;
      if ((S.gait || "run") === g) b.className = "on";
      b.onclick = () => { S.gait = g; drawSide(); };
      row.appendChild(b);
    }
    pr.appendChild(row);
  };
  if (!S.tool) {
    pr.innerHTML = `${STANCE_NAME[stanceFor(u.id, S.beat)] ? `<i>${ROLE_NAME[u.role]} is ${STANCE_NAME[stanceFor(u.id, S.beat)]}.</i> ` : ""}Click a lit square to move, a guard to shoot, or <kbd>Shift</kbd>-click for overwatch. Or pick an action.`;
    gaitRow();
    return;
  }
  if (text) pr.textContent = text;
  if (S.tool === "move") gaitRow();
  if (S.tool === "stance") {
    pr.textContent = `${ROLE_NAME[u.role]} is ${STANCE_NAME[stanceFor(u.id, S.beat)]}. Set a stance (1 action):`;
    choice([["Stand", () => place({ type: "Stance", stance: "stand" })], ["Crouch", () => place({ type: "Stance", stance: "crouch" })], ["Prone", () => place({ type: "Stance", stance: "prone" })]]);
  }
  if (S.tool === "interact") {
    getOpts().then((o) => {
      if (S.tool !== "interact") return;
      const items = o.interacts.map((i) => [`${i.feature.replace("power:", "power ")} ${i.value}`, () => place({ type: "Interact", feature: i.feature, value: i.value })]);
      pr.textContent = items.length ? "Choose:" : "Nothing here to use. Move next to a door or console on an earlier beat first.";
      choice(items);
    });
  } else if (S.tool === "shove") {
    getOpts().then((o) => choice(Object.entries(o.dirs).map(([n, d]) => [n.toUpperCase(), () => place({ type: "Shove", dir: d, dirName: n })])));
  } else if (S.tool === "charge") {
    getOpts().then((o) => {
      if (S.tool !== "charge") return;
      if (!o.charges.length) { pr.textContent = "No plain wall straight next to you here. Move beside one on an earlier beat first."; return; }
      // Wall blocks stand up off the floor, so offer each wall as a button too; hovering one previews it.
      const row = document.createElement("div");
      row.className = "choices";
      for (const c of o.charges) {
        const b = document.createElement("button");
        b.textContent = c.hull ? `Hull ${key(c.wall)} (vents)` : `Wall ${key(c.wall)} → ${roomName(c.into)}`;
        if (c.hull) b.style.color = "#ff8a80";
        b.onmouseenter = () => { S.hover = c.wall; };
        b.onmouseleave = () => { S.hover = null; };
        b.onclick = () => { S.hover = null; place({ type: "PlantCharge", wall: c.wall }); };
        row.appendChild(b);
      }
      pr.appendChild(row);
    });
  } else if (S.tool === "tag") {
    getOpts().then((o) => { if (!o.tags.length) pr.textContent = "No guard in sight to tag."; choice(o.tags.map((t) => [t, () => place({ type: "Tag", target: t })])); });
  } else if (S.tool === "command") {
    commandForm(u, pr);
  }
}

function commandForm(u, pr) {
  const mk = (opts, val) => {
    const s = document.createElement("select");
    for (const [v, t] of opts) s.add(new Option(t, v));
    if (val !== undefined) s.value = val;
    return s;
  };
  const beats = [...Array(S.info.rules.beats)].map((_, i) => [i + 1, `beat ${i + 1}`]);
  const ally = mk(Object.keys(S.plan).filter((id) => id !== u.id).map((id) => [id, ROLE_NAME[unitById(id).role]]));
  const from = mk(beats, Math.min(S.info.rules.beats, S.beat + 2));
  const to = mk(beats, Math.min(S.info.rules.beats, S.beat + 3));
  const cond = mk(S.info.conditions.map((c) => [c, c.replace(/_/g, " ")]));
  const area = mk([["", "any room"], ...S.info.rooms.map((r) => [r, r])]);
  const go = document.createElement("button");
  go.textContent = "Set order";
  go.className = "primary";
  go.onclick = () => place({
    type: "Command", ally: ally.value, from_beat: +from.value, to_beat: +to.value, condition: cond.value,
    area: cond.value === "noise_in_area" && area.value ? area.value : null,
  });
  pr.innerHTML = "If the condition happens during the turn, the ally’s action moves to the other beat.";
  const row = document.createElement("div");
  row.className = "choices";
  row.append(ally, "from", from, "to", to, "if", cond, area, go);
  pr.appendChild(row);
}

function drawCrew() {
  const el = $("crew");
  el.innerHTML = "";
  S.view.units.forEach((u, i) => {
    const ok = alive(u);
    const d = document.createElement("div");
    d.className = "card" + (S.sel === u.id && !S.pb ? " sel" : "") + (ok ? "" : " dead");
    const used = ok && S.plan[u.id] ? apUsed(u.id) : 0;
    const hp = u.status === "ok" ? 2 : u.status === "wounded" ? 1 : 0;
    const pips = [0, 1].map((i) => `<span class="pip ${i < hp ? (hp === 2 ? "hp" : "hurt") : ""}"></span>`).join("")
      + "&nbsp;" + [...Array(u.ap)].map((_, i) => `<span class="pip ${i < u.ap - used ? "ap" : "used"}"></span>`).join("");
    const kit = [];
    if (u.grenades) kit.push(`${u.grenades} grenade${u.grenades > 1 ? "s" : ""}`);
    if (u.slow_grenades) kit.push(`${u.slow_grenades} slow`);
    if (u.decoys) kit.push(`${u.decoys} decoy${u.decoys > 1 ? "s" : ""}`);
    if (u.charges) kit.push(`${u.charges} breach charge${u.charges > 1 ? "s" : ""}`);
    if (u.item) kit.push(u.item.replace("_", " "));
    if (ok && u.stance && u.stance !== "stand") kit.unshift(STANCE_NAME[u.stance]);
    const who = S.campaign && S.campaign.crew[u.id];
    d.innerHTML = (who
      ? `<span class="badge face" style="border-color:${ROLE_COLOUR[u.role]}">${portraitHtml({ ...who, role: u.role, status: u.status }, 24)}</span>`
      : `<span class="badge" style="border-color:${ROLE_COLOUR[u.role]};color:${ROLE_COLOUR[u.role]}">${ROLE_LETTER[u.role]}</span>`)
      + `<span class="name">${who ? `${esc(who.name.split(" ")[0])} <span class="role-tag" style="color:${ROLE_COLOUR[u.role]}">${ROLE_NAME[u.role]}</span>` : ROLE_NAME[u.role]} ${ok ? (u.pinned ? `<span style="color:#ffcc4d" title="Pinned by fire from behind cover: fewer actions this turn">(pinned)</span>` : "") : `<span style="color:#ff8a80">(${u.status})</span>`}<span class="pips" title="health · actions left">${ok ? pips : ""}</span></span>`
      + `<span class="meta" title="${ROLE_ABOUT[u.role]}">${ok ? kit.join(" · ") || ROLE_ABOUT[u.role] : ""}</span>`;
    d.title = `${ROLE_ABOUT[u.role]} (F${i + 1} or Shift+${i + 1})`;
    if (ok) d.onclick = () => !S.pb && selectUnit(u.id);
    el.appendChild(d);
  });
  if (S.campaign) paintAll(el);
}

function problemsByCell() {
  const cells = new Map();
  const general = [];
  for (const p of S.problems) {
    const m = /^(\w+) beat (\d+): (.*)$/.exec(p);
    if (m) cells.set(`${m[1]}:${+m[2] - 1}`, m[3]);
    else general.push(p);
  }
  return { cells, general };
}

function drawTimeline() {
  const el = $("timeline");
  const n = S.info.rules.beats;
  const curBeat = S.pb ? S.pb.i : S.beat;
  const { cells, general } = problemsByCell();
  const bumps = [...Array(n)].map((_, i) => (S.pb ? {} : crewBumps(i)));
  let h = `<table><tr><th class="who"></th>${[...Array(n)].map((_, i) => `<th class="${i === curBeat ? "cur" : ""}">Beat ${i + 1}${S.pb && i === curBeat ? " ▶" : ""}</th>`).join("")}</tr>`;
  for (const u of S.view.units) {
    if (!S.plan[u.id]) continue;
    const left = apLeft(u.id);
    h += `<tr><td class="who" data-u="${u.id}" style="color:${ROLE_COLOUR[u.role]}">${ROLE_LETTER[u.role]} ${ROLE_NAME[u.role].slice(0, 5)}</td>`;
    S.plan[u.id].forEach((a, i) => {
      const cls = ["slot"];
      if (a) cls.push("full");
      if (a && a.type === "Overwatch") cls.push("watch");
      if (!S.pb && S.sel === u.id && S.beat === i) cls.push("cur");
      if (!a && left <= 0) cls.push("noap");
      if (FEEL.just && FEEL.just.key === `${u.id}:${i}` && performance.now() - FEEL.just.at < 350) cls.push("just");
      const ff = friendlyFire(u.id, i);
      const bump = a && a.type === "Move" ? bumps[i][u.id] : null;
      const boom = chargeDanger(u.id, i);
      const bad = cells.get(`${u.id}:${i}`)
        || (boom.length && chargeBlows(i).idx !== null ? `${nameList(boom)} will be next to the wall when this charge blows (${chargeBlows(i).text}) and will be hurt. Plan a move away.` : null)
        || (ff ? `This shot would hit your ${ROLE_NAME[unitById(ff).role]}, who will be in the line of fire on this beat.` : null)
        || (bump ? `${ROLE_NAME[u.role]} will bump into ${ROLE_NAME[unitById(bump).role]} and stop short. Everyone moves at once: plan paths that don’t cross or share a square.` : null);
      if (bad) cls.push("bad");
      const inf = a ? ACTION_INFO[a.type] : null;
      const warnBoom = boom.length && chargeBlows(i).idx !== null;
      const body = a ? `${ff || bump || warnBoom ? "⚠ " : inf.ic} ${esc(describe(a, i))}` : left <= 0 && !S.pb ? "no actions left" : "—";
      h += `<td class="${cls.join(" ")}" data-u="${u.id}" data-b="${i}" title="${esc(bad || describe(a, i) || "Empty: click to plan this beat")}">${body}${a && !S.pb ? '<span class="x" data-x="1">✕</span>' : ""}</td>`;
    });
    h += "</tr>";
  }
  h += "</table>";
  h += `<div class="note">Everyone acts at once on each beat. ${S.pb ? "" : "Click a cell to plan it."}</div>`;
  el.innerHTML = h;
  el.querySelectorAll("td.slot").forEach((td) => {
    td.onclick = (ev) => {
      if (S.pb) return;
      const uid = td.dataset.u, i = +td.dataset.b;
      if (ev.target.dataset.x) { S.plan[uid][i] = null; planChanged(); return; }
      S.sel = uid; S.beat = i; S.tool = null; S.step = null;
      getOpts().then(drawHud).catch(() => {});
      drawHud();
    };
  });
  el.querySelectorAll("td.who").forEach((td) => (td.onclick = () => !S.pb && selectUnit(td.dataset.u)));
  $("problems").innerHTML = general.map(esc).join("<br>") + (cells.size ? `${general.length ? "<br>" : ""}${cells.size} planned action${cells.size > 1 ? "s" : ""} won’t work (orange in the timeline; hover for why). A unit with a problem does nothing.` : "");
}

function drawTop() {
  const v = S.view;
  const done = v.env.objective_done;
  $("objective").innerHTML = `<span class="step ${done ? "done" : "now"}">1 Start the drill</span> · <span class="step ${done ? "now" : ""}">2 Everyone to the dock</span>`;
  const t = Math.min(v.turn, S.info.rules.max_turns);
  const left = S.info.rules.max_turns - t;
  $("turn").innerHTML = `Turn <b>${t}</b>/${S.info.rules.max_turns}` + ` · guards left ${v.enemy_roster.length}`
    + (v.env.gravity ? "" : " · <b>gravity off</b>")
    + Object.entries(v.env.power).filter(([, on]) => !on).map(([c]) => ` · <b>${c} dark</b>`).join("");
  $("turn").className = "chip" + (left <= 3 ? " late" : "");
  $("labels").className = "icon" + (S.showLabels ? " on" : "");
  $("art").className = "icon" + (sprites.enabled ? " on" : "");
  $("art").hidden = sprites.failed;
}

function toggleArt() {
  setSpritesEnabled(!sprites.enabled);
  if (S.view) drawTop();
}

function drawHud() {
  if (!S.view) return;
  drawTop(); drawSide(); drawCrew(); drawTimeline();
  const over = !!S.view.outcome && !S.pb;
  $("banner").hidden = !over;
  if (over) {
    const win = S.view.outcome === "crew_win";
    $("banner").className = S.view.outcome;
    if (S.campaign) {
      $("banner").innerHTML = `<h2>${win ? "MISSION COMPLETE" : "MISSION FAILED"}</h2><p>${esc(S.view.outcome_reason || "")}</p>`
        + `<button class="primary" id="to-ship">Return to the ship ▶</button> <button id="fb-end">Give feedback</button> <button id="dl">Download replay</button>`;
      $("to-ship").onclick = returnToShip;
    } else {
      $("banner").innerHTML = `<h2>${win ? "MISSION COMPLETE" : "MISSION FAILED"}</h2><p>${esc(S.view.outcome_reason || "")}</p>`
        + `<button class="primary" id="again">Play again</button> <button id="next-seed">New station layout seed</button> <button id="fb-end">Give feedback</button> <button id="dl">Download replay</button>`;
      $("again").onclick = () => newGame();
      $("next-seed").onclick = () => { $("seed").value = (+$("seed").value || 0) + 1; newGame(); };
    }
    $("dl").onclick = downloadReplay;
    $("fb-end").onclick = () => feedback.open();
  }
}

// ---- log ------------------------------------------------------------------------------
function logClass(e) {
  const crew = new Set(S.view.units.map((u) => u.id));
  if (e.kind === "wounded" || e.kind === "killed" || e.kind === "vacuum" || e.kind === "ejected") return crew.has(e.target) ? "bad" : "good";
  if (e.kind === "objective") return "good";
  if (["heard", "spotted", "overwatch_fired", "window_broken", "pipe_broken", "ignited"].includes(e.kind)) return "info";
  return "";
}
const LOG_SKIP = new Set(["moved", "lost_sight", "overwatch_set", "noise"]);
function hitText(e, beatEvents) {
  const cause = beatEvents.find((c) => (e.caused_by || []).includes(c.id) && ["shot", "bank_shot", "overwatch_fired", "detonated"].includes(c.kind));
  const crew = new Set(S.view.units.map((u) => u.id));
  if (!cause) return null;
  const by = cause.actor || "";
  if (cause.kind === "detonated") return `${e.target} is caught in a blast`;
  if (crew.has(by) && crew.has(e.target)) return `Friendly fire: ${by}’s shot hits ${e.target}`;
  return `${by}${cause.kind === "overwatch_fired" ? " (overwatch)" : ""} hits ${e.target}`;
}
function appendLog(turn, beats) {
  const log = $("log");
  const block = document.createElement("div");
  let h = `<div class="turn">Turn ${turn}</div>`;
  let any = false;
  for (const b of beats) {
    const evs = b.events.filter((e) => !LOG_SKIP.has(e.kind) && (e.kind !== "hit" || hitText(e, b.events)));
    if (!evs.length) continue;
    any = true;
    h += `<div class="beat">Beat ${b.beat}</div>` + evs.map((e) => {
      const txt = e.kind === "hit" ? hitText(e, b.events) : e.text;
      const cls = e.kind === "hit" && txt.startsWith("Friendly") ? "bad" : logClass(e);
      return `<div class="ev ${cls}">${esc(txt)}</div>`;
    }).join("");
  }
  if (!any) h += '<div class="ev">Moves only. Nothing else you could see or hear.</div>';
  block.innerHTML = h;
  log.prepend(block);
}

// ---- plan checks ----------------------------------------------------------------------
async function planChanged() {
  drawHud();
  const token = ++S.validateToken;
  try {
    const errs = await callJson("validate", JSON.stringify(cleanPlan()));
    if (token === S.validateToken) { S.problems = errs; drawTimeline(); }
  } catch (e) { setStatus(String(e)); }
}
function cleanPlan() {
  const out = {};
  for (const [uid, slots] of Object.entries(S.plan)) out[uid] = slots.map((a) => {
    if (!a) return null;
    const { dirName, ...rest } = a;
    void dirName;
    return rest;
  });
  return out;
}

// ---- scene ----------------------------------------------------------------------------
function baseScene(view) {
  return {
    info: S.info, view,
    doorAt: new Map(Object.entries(S.info.doors).map(([id, p]) => [key(p), id])),
    pipeAt: new Map(Object.entries(S.info.pipes || {}).map(([id, p]) => [key(p), id])),
    windowAt: new Map(Object.entries(S.info.windows || {}).map(([id, p]) => [key(p), id])),
    marks: new Map(), paths: [], lines: [], badges: [], ghosts: [], units: [], objects: [], lastKnown: [],
    showLabels: S.showLabels, hoverKey: S.hover ? key(S.hover) : null,
  };
}

function entityItems(view) {
  const crew = new Map(view.units.map((u) => [u.id, u]));
  const units = [], objects = [];
  for (const e of view.entities) {
    if (e.kind === "unit") {
      const c = crew.get(e.id);
      units.push({ ...e, role: c ? c.role : null, label: e.side === "guard" ? e.id.replace(/^g/, "") : e.glyph, selected: !S.pb && S.sel === e.id });
    } else objects.push(e);
  }
  return { units, objects };
}

function planningScene() {
  const sc = baseScene(S.view);
  const { units, objects } = entityItems(S.view);
  const now = performance.now();
  for (const u of units) {
    if (FEEL.hop && FEEL.hop.uid === u.id && !reducedMotion()) {
      const k = (now - FEEL.hop.at) / 320;
      if (k < 1) u.hop = k;
    }
    if (u.selected) u.selK = Math.min(1, (now - FEEL.selAt) / 260);
  }
  sc.units = units; sc.objects = objects;
  sc.bursts = bursts.live(now);
  sc.lastKnown = S.view.last_known;
  const mark = (p, fill, stroke, lw) => sc.marks.set(key(p), { fill, stroke, lw });
  // charges already on the walls, with when they blow
  for (const o of objects) {
    if (o.kind !== "charge" || !o.blows) continue;
    const now = o.blows.turn === S.view.turn;
    o.urgent = now && o.blows.beat === 1;
    sc.badges.push({ pos: o.pos, text: now ? `✸ blows beat ${o.blows.beat}` : "✸ blows next turn", colour: "#ff7043", ink: "#1a0d00", z: 64 });
    const r = S.info.rules.blast_radius ?? 1;
    for (let dy = -r; dy <= r; dy++) for (let dx = -r; dx <= r; dx++) {
      const q = [o.pos[0] + dx, o.pos[1] + dy];
      if (q[0] < 0 || q[1] < 0 || q[0] >= S.info.width || q[1] >= S.info.height || (dx === 0 && dy === 0)) continue;
      if (!"#+WX=~".includes(S.view.grid[q[1]][q[0]])) mark(q, "rgba(255,90,40,.14)", "rgba(255,90,40,.45)", 1);
    }
  }
  if (S.view.outcome) return sc;

  // planned actions of every crew member
  const bumps = [...Array(S.info.rules.beats)].map((_, i) => crewBumps(i));
  for (const [uid, slots] of Object.entries(S.plan)) {
    const u = unitById(uid);
    const col = ROLE_COLOUR[u.role];
    slots.forEach((a, i) => {
      if (!a) return;
      const at = atFor(uid, i);
      const dim = S.sel === uid ? 1 : 0.55;
      const c = col + (dim === 1 ? "" : "99");
      if (a.type === "Move") {
        sc.paths.push({ pts: [at, ...a.path], colour: c, width: 4, arrow: true });
        sc.badges.push({ pos: a.path[a.path.length - 1], text: `${i + 1}`, colour: col, z: 4 });
        if (bumps[i][uid]) sc.badges.push({ pos: a.path[a.path.length - 1], text: `⚠ bumps ${ROLE_NAME[unitById(bumps[i][uid]).role]}`, colour: "#ffb74d", ink: "#1a1000", z: 26 });
      } else if (a.type === "Shoot" || a.type === "Bank" || a.type === "Overwatch") {
        const pv = preview("shot", uid, at, a.aim, a.bounce || null, i);
        const end = pv ? pv.end : a.aim;
        const ff = friendlyFire(uid, i);
        if (ff) sc.badges.push({ pos: end, text: `⚠ hits ${ROLE_NAME[unitById(ff).role]}`, colour: "#ff5252", ink: "#fff", z: 52 });
        const pts = a.bounce ? [at, a.bounce, end] : [at, end];
        if (a.type === "Overwatch") {
          if (pv) for (const p of pv.squares) mark(p, "rgba(255,154,60,.22)", null);
          sc.lines.push({ pts, colour: "rgba(255,154,60,.95)", width: 2.5, dash: [8, 5] });
          sc.badges.push({ pos: at, text: `◎${i + 1}`, colour: "#ff9a3c", z: 70 });
        } else {
          sc.lines.push({ pts, colour: "rgba(255,90,90,.95)", width: 2.5, dash: [6, 4], endMark: true });
          sc.badges.push({ pos: end, text: `⌖${i + 1}`, colour: "#ff8a80", z: 30 });
        }
      } else if (a.type === "PlantCharge") {
        const c = chargeInfo(uid, i, a.wall);
        if (c) for (const p of c.blast) if (!sc.marks.has(key(p))) mark(p, c.hull ? "rgba(255,70,70,.16)" : "rgba(255,140,40,.16)", "rgba(255,140,40,.55)", 1);
        sc.objects.push({ kind: "charge", pos: a.wall, alpha: 0.55 });
        sc.badges.push({ pos: a.wall, text: `✸${i + 1} → ${chargeBlows(i).text}`, colour: "#ffab40", ink: "#1a0d00", z: 64 });
        const boom = chargeDanger(uid, i);
        if (boom.length) {
          const later = chargeBlows(i).idx === null;
          sc.badges.push({ pos: a.wall, text: later ? `${nameList(boom)}: move away next turn` : `⚠ ${nameList(boom)} in blast`, colour: later ? "#ffcc80" : "#ff5252", ink: later ? "#1a1000" : "#fff", z: 84 });
        }
      } else if (a.type === "Throw") {
        const pv = preview("throw", uid, at, a.aim);
        if (pv) for (const p of pv.blast) mark(p, "rgba(255,110,40,.25)", "rgba(255,110,40,.6)", 1);
        sc.lines.push({ pts: [at, pv ? pv.land : a.aim], colour: "rgba(255,170,60,.9)", width: 2, dash: [3, 4], z: 30 });
        sc.badges.push({ pos: pv ? pv.land : a.aim, text: `●${i + 1}`, colour: "#ffab40", z: 8 });
      } else {
        sc.badges.push({ pos: at, text: `${ACTION_INFO[a.type].ic}${i + 1}`, colour: col, z: 72 + i * 14 });
      }
    });
    const endPos = atFor(uid, S.info.rules.beats);
    if (!same(endPos, u.pos)) sc.ghosts.push({ pos: endPos, colour: col, text: ROLE_LETTER[u.role], alpha: 0.6 });
  }

  // the selected unit: where it starts this beat, and what it can reach
  if (S.sel && S.plan[S.sel]) {
    const at = atFor(S.sel, S.beat);
    const u = unitById(S.sel);
    // allies that will have moved by this beat: show where they will stand
    if (S.beat > 0) for (const [cid, p] of Object.entries(crewPositionsAt(S.beat))) {
      const c = unitById(cid);
      if (cid !== S.sel && !same(p, c.pos)) sc.ghosts.push({ pos: p, colour: ROLE_COLOUR[c.role], text: `${ROLE_LETTER[c.role]}`, alpha: 0.75 });
    }
    if (!same(at, u.pos)) sc.ghosts.push({ pos: at, colour: "#ffffff", text: `${S.beat + 1}`, alpha: 0.8 });
    const tool = S.tool || (S.shift ? "watch" : "move");
    if (tool === "move" && apLeft(S.sel) + (S.plan[S.sel][S.beat] ? 1 : 0) > 0) {
      const o = optsNow();
      const reach = gaitRange(S.gait || "run");
      if (o) for (const [k, path] of Object.entries(o.moves)) if (path.length <= reach) mark(k.split(",").map(Number), "rgba(95,224,160,.22)", "rgba(95,224,160,.6)", 1.2);
    } else if (tool === "bank") {
      const o = optsNow();
      if (o) for (const b of o.banks) mark(b, "rgba(177,140,255,.25)", "rgba(177,140,255,.8)", 1.5);
    } else if (tool === "charge") {
      const o = optsNow();
      if (o) for (const c of o.charges) {
        sc.badges.push({ pos: c.wall, text: c.hull ? "✸ hull" : "✸", colour: c.hull ? "#ff8a80" : "#ffab40", ink: "#1a0d00", z: 46 });
        const side = [2 * c.wall[0] - at[0], 2 * c.wall[1] - at[1]];
        if (!c.hull) mark(side, "rgba(255,170,60,.12)", "rgba(255,170,60,.5)", 1);
      }
    } else if (["throw", "slow", "decoy"].includes(tool)) {
      const r = tool === "decoy" ? S.info.rules.decoy_range : S.info.rules.throw_range;
      for (const p of squaresWithin(at, r)) if (S.view.grid[p[1]][p[0]] !== "#") mark(p, "rgba(255,170,60,.06)", null);
    }
  }

  // hover: what the click would do
  const it = intentAt(S.hover);
  if (it && S.sel) {
    const at = atFor(S.sel, S.beat);
    if (it.kind === "move") {
      sc.paths.push({ pts: [at, ...it.path], colour: "#ffffff", width: 3, dash: [6, 5], arrow: true });
      sc.ghosts.push({ pos: it.path[it.path.length - 1], colour: "#ffffff", alpha: 0.8 });
    } else if (it.kind === "shoot" || it.kind === "watch" || it.kind === "bank") {
      const pv = it.pv;
      if (pv) {
        if (it.kind === "watch") for (const p of pv.squares) mark(p, "rgba(255,154,60,.28)", "rgba(255,154,60,.6)", 1);
        const pts = it.bounce ? [at, it.bounce, pv.end] : [at, pv.end];
        sc.lines.push({ pts, colour: it.kind === "watch" ? "#ffb066" : "#ff6b6b", width: 3, endMark: it.kind !== "watch" });
      }
    } else if (it.kind === "charge") {
      const c = it.info;
      for (const p of c.blast) mark(p, c.hull ? "rgba(255,70,70,.32)" : "rgba(255,140,40,.32)", c.hull ? "rgba(255,90,90,.9)" : "rgba(255,140,40,.85)", 1.5);
      sc.objects.push({ kind: "charge", pos: it.wall, alpha: 0.85 });
      const beyond = [2 * it.wall[0] - at[0], 2 * it.wall[1] - at[1]];
      sc.paths.push({ pts: [at, it.wall, ...(c.hull ? [] : [beyond])], colour: c.hull ? "#ff6b6b" : "#ffab40", width: 3, dash: [4, 4], arrow: !c.hull });
      const det = chargeBlows(S.beat).idx;
      for (const v of it.hurt) sc.badges.push({ pos: det === null ? atFor(v, S.info.rules.beats) : crewPositionsAt(det)[v], text: det === null ? "move away next turn" : "⚠ in blast", colour: det === null ? "#ffcc80" : "#ff5252", ink: det === null ? "#1a1000" : "#fff", z: 52 });
    } else if ((it.kind === "throw" || it.kind === "slow") && it.pv) {
      for (const p of it.pv.blast) mark(p, "rgba(255,110,40,.35)", "rgba(255,110,40,.8)", 1.5);
      sc.lines.push({ pts: [at, it.pv.land], colour: "#ffab40", width: 2.5, dash: [3, 4], z: 30 });
    }
  }
  // hovering a guard: where it could walk this beat
  const g = S.hover && guardsInSight().find((e) => same(e.pos, S.hover));
  if (g) {
    const reach = guardReach(g.pos);
    if (reach) for (const p of reach) if (!sc.marks.has(key(p))) mark(p, "rgba(229,72,77,.16)", "rgba(229,72,77,.35)", 1);
  }
  sc.hover = S.hover && S.hover;
  sc.hoverDraw = FEEL.hoverDraw;
  const deny = 1 - (now - FEEL.denyAt) / 260;
  if (deny > 0) sc.hoverDeny = deny;
  sc.hoverColour = it && it.kind !== "none" ? "#ffffff" : "rgba(255,255,255,.35)";
  return sc;
}

function hintFor() {
  if (S.pb) {
    const b = S.pb.beats[S.pb.i];
    return `Turn ${S.pb.turn}, beat ${b.beat} of ${S.info.rules.beats}: everyone acts at once. Captions show what happened.`;
  }
  if (!S.view || S.view.outcome) return "";
  const it = intentAt(S.hover);
  if (it) return it.text;
  const g = S.hover && guardsInSight().find((e) => same(e.pos, S.hover));
  if (g) return `Guard ${g.id.slice(1)}${g.status === "wounded" ? " (wounded)" : ""}${g.pinned ? " (pinned)" : ""}${g.stance && g.stance !== "stand" ? ` (${STANCE_NAME[g.stance]})` : ""}. Red squares: where it could walk this beat.`;
  const lk = S.hover && S.view.last_known.find((l) => same(l.pos, S.hover));
  if (lk) return `Guard ${lk.id.slice(1)} was last seen here on turn ${lk.turn}. It has probably moved.`;
  if (!S.sel) return "Click a crew member to plan their actions.";
  return "";
}

// ---- render loop ------------------------------------------------------------------------
const canvas = $("stage");
const ctx2d = canvas.getContext("2d");
let lastHint = null;
let lastBeatShown = -1;

function resize() {
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(innerWidth * dpr);
  canvas.height = Math.round(innerHeight * dpr);
  ctx2d.setTransform(dpr, 0, 0, dpr, 0, 0);
  if (cam) frameCamera();
}
function frameCamera() {
  cam.zoomTarget = null;
  const wide = innerWidth > 900;
  const left = 10, top = 52, right = wide ? 320 : 10, bottom = wide ? 180 : innerHeight * 0.46 + 120;
  cam.frame(innerWidth - left - right, innerHeight - top - bottom);
  cam.panX += left; cam.panY += top;
}

function frame(now) {
  requestAnimationFrame(frame);
  const dt = Math.min(100, now - (FEEL.lastNow || now));
  FEEL.lastNow = now;
  if (!S.view || !cam) return;
  feelCamera(dt, now);
  let sc;
  if (S.pb) {
    const pb = S.pb;
    const anim = pb.anims[pb.i];
    // hit-stop: time nearly freezes for a moment when a hit lands
    const slow = pb.stopUntil && now < pb.stopUntil ? 0.1 : 1;
    if (!pb.paused) pb.k += (now - (pb.last || now)) * pb.speed * slow * anim.rate(pb.k) / BEAT_MS;
    pb.last = now;
    if (pb.k >= anim.done + END_HOLD && !pb.paused) {
      if (pb.i < pb.beats.length - 1) { pb.i++; pb.k = 0; }
      else { finishPlayback(); return; }
    }
    if (pb.i !== lastBeatShown) {
      lastBeatShown = pb.i;
      drawPlayback(); drawTimeline();
      if (!pb.paused) {
        syncMissionMusic(pb.anims[pb.i].prev, "watch");
        music.onBeat(pb.beats[pb.i].beat);
      }
    }
    const k = Math.min(1, pb.k);
    if (pb.cueBeat !== pb.i || k < pb.cueK) { pb.cueBeat = pb.i; pb.cueK = -1; }
    if (!pb.paused) for (const c of anim.cues) if (c.t > pb.cueK && c.t <= k) sfx.play(c.clip);
    if (!pb.paused) for (const b of anim.barks) if (b.t > pb.cueK && b.t <= k) { voice.play(b.speaker, b.cue); if (voice.on) music.duck(1100, 0.58); }
    if (!pb.paused) {
      for (const cm of anim.combos) if (cm.t > pb.cueK && cm.t <= k) music.onCombo(cm.depth);
      for (const mc of anim.musicCues) if (mc.t > pb.cueK && mc.t <= k) {
        if (mc.kind === "listen") music.duck(1400, 0.42);
        else if (mc.kind === "extraction") music.onExtraction();
        else if (mc.kind === "vacuum") music.setMissionState({ vacuum: true });
        else if (mc.kind === "gravity") music.setMissionState({ zeroG: !mc.on });
        else if (mc.kind === "power") music.setMissionState({ powerOff: !mc.on });
      }
      for (const sh of anim.shakes) if (sh.t > pb.cueK && sh.t <= k) trauma.add(sh.amount, sh.dir && screenDir(sh.dir));
      if (!reducedMotion()) for (const st of anim.stops) if (st.t > pb.cueK && st.t <= k) pb.stopUntil = Math.max(pb.stopUntil || 0, now + st.ms);
    }
    pb.cueK = k;
    const f = anim.frame(k);
    sc = baseScene(f.view);
    sc.units = f.units.map((u) => {
      const crew = f.view.units.find((c) => c.id === u.id);
      return { ...u, role: crew ? crew.role : null, label: u.side === "guard" ? u.id.replace(/^g/, "") : u.glyph };
    });
    sc.objects = f.objects;
    sc.lastKnown = f.view.last_known.filter((l) => !sc.units.some((u) => u.id === l.id));
    sc.fx = f.fx;
  } else {
    sc = planningScene();
  }
  trauma.update(dt, now);
  cam.shakeX = trauma.x; cam.shakeY = trauma.y; cam.shakeRot = trauma.rot;
  // the hover cursor glides to the square under the pointer
  if (!S.hover) FEEL.hoverDraw = null;
  else if (!FEEL.hoverDraw || reducedMotion()) FEEL.hoverDraw = [...S.hover];
  else FEEL.hoverDraw = [approach(FEEL.hoverDraw[0], S.hover[0], 28, dt), approach(FEEL.hoverDraw[1], S.hover[1], 28, dt)];
  const hint = hintFor();
  if (hint !== lastHint) { $("hint").innerHTML = hint; lastHint = hint; }
  draw(ctx2d, cam, sc, innerWidth, innerHeight, now);
}

// A map direction as a screen direction, for shake kicks along a shot.
function screenDir(d) {
  const [ax, ay] = cam.toScreen(0, 0, 0), [bx, by] = cam.toScreen(d[0], d[1], 0);
  return [bx - ax, by - ay];
}

// Camera feel: zoom eases to its target about the pointer, a released drag coasts to a stop,
// and a rotation settles in with a small scale.
function feelCamera(dt, now) {
  if (cam.zoomTarget && Math.abs(cam.zoomTarget - cam.zoom) > 1e-4) {
    const z = reducedMotion() ? cam.zoomTarget : approach(cam.zoom, cam.zoomTarget, 18, dt);
    const k = z / cam.zoom;
    const [ax, ay] = cam.zoomAnchor;
    cam.panX = ax - (ax - cam.panX) * k;
    cam.panY = ay - (ay - cam.panY) * k;
    cam.zoom = z;
  }
  if (!drag && FEEL.coast) {
    const [vx, vy] = FEEL.coast;
    cam.panX += vx * dt; cam.panY += vy * dt;
    const decay = Math.exp(-dt / 140);
    FEEL.coast = Math.hypot(vx, vy) * decay < 0.02 ? null : [vx * decay, vy * decay];
  }
  const sk = (now - (FEEL.rotAt || -1e9)) / 160;
  cam.settle = sk < 1 && !reducedMotion() ? 0.97 + 0.03 * (1 - (1 - sk) * (1 - sk)) : 1;
}

// ---- input ------------------------------------------------------------------------------
let drag = null;
canvas.addEventListener("mousemove", (ev) => {
  if (drag) {
    const t = performance.now();
    const nx = drag.px + ev.clientX - drag.x, ny = drag.py + ev.clientY - drag.y;
    const dt = Math.max(1, t - (drag.t || t - 16));
    drag.v = [(nx - cam.panX) / dt, (ny - cam.panY) / dt];
    drag.t = t;
    cam.panX = nx; cam.panY = ny;
    drag.moved = true;
    return;
  }
  S.shift = ev.shiftKey;
  const was = S.hover;
  S.hover = cam ? cam.pick(ev.clientX, ev.clientY) : null;
  const it = intentAt(S.hover);
  canvas.style.cursor = it ? "pointer" : "default";
  if (it && !same(was, S.hover)) sfx.ui("hover");
});
canvas.addEventListener("mouseleave", () => { S.hover = null; });
canvas.addEventListener("mousedown", (ev) => {
  if (ev.button === 2 || ev.button === 1) {
    FEEL.coast = null;
    cam.zoomTarget = null;
    drag = { x: ev.clientX, y: ev.clientY, px: cam.panX, py: cam.panY, moved: false };
  }
});
window.addEventListener("mouseup", (ev) => {
  if (drag && (ev.button === 2 || ev.button === 1)) {
    if (!drag.moved) cancel();
    // let the map coast on if it was flung, unless the pointer had stopped
    else if (drag.v && performance.now() - drag.t < 60 && !reducedMotion()) FEEL.coast = drag.v;
    drag = null;
  }
});
canvas.addEventListener("contextmenu", (ev) => ev.preventDefault());
canvas.addEventListener("click", (ev) => {
  if (S.pb || !S.view || S.view.outcome) return;
  S.shift = ev.shiftKey;
  const p = cam.pick(ev.clientX, ev.clientY);
  const it = intentAt(p);
  if (it) applyIntent(it);
  else if (S.tool) {
    setStatus("You can’t target that square with this action.");
    FEEL.denyAt = performance.now();
    sfx.ui("deny");
  }
});
canvas.addEventListener("wheel", (ev) => {
  ev.preventDefault();
  const f = Math.exp(-ev.deltaY * 0.0015);
  // zoom eases towards its target about the pointer (feelCamera)
  cam.zoomTarget = Math.max(0.4, Math.min(2.5, (cam.zoomTarget || cam.zoom) * f));
  cam.zoomAnchor = [ev.clientX, ev.clientY];
}, { passive: false });

function cancel() {
  if (S.tool) { S.tool = null; S.step = null; drawSide(); }
}

function rotate(d) {
  cam.rot = (cam.rot + d + 4) % 4;
  FEEL.rotAt = performance.now();
  FEEL.coast = null;
  cam.zoomTarget = null;
  frameCamera();
}

// The campaign screen covers the header, so it has its own copies of the music and sound switches.
const music = initMusic({ buttons: [$("music"), $("sp-music")], sliders: [$("volume"), $("sp-volume")] });
const sfx = initSfx({ buttons: [$("sfx"), $("sp-sfx")] });
const ambience = initAmbience({ isOn: sfx.isOn, onChange: sfx.onChange });
const voice = initVoice({ button: $("voice") });

window.addEventListener("keydown", (ev) => {
  if (!$("title").hidden) return;
  if (ev.target.closest("input, select, dialog[open]")) return;
  // Music and sound switches also work on the campaign screen; the rest are for missions.
  if (ev.key.toLowerCase() === "p" && !ev.ctrlKey && !ev.metaKey) return music.toggle();
  if (ev.key.toLowerCase() === "m" && !ev.ctrlKey && !ev.metaKey) return sfx.toggle();
  if (space.isOpen()) return;
  if (ev.key === "Shift") S.shift = true;
  if (ev.key.toLowerCase() === "v" && !ev.ctrlKey && !ev.metaKey) return voice.toggle();
  if (S.pb) {
    if (ev.key === " ") { ev.preventDefault(); togglePause(); }
    else if (ev.key === "ArrowRight") stepBeat();
    else if (ev.key === "Enter") finishPlayback();
    return;
  }
  const crewKey = /^F([1-9])$/.exec(ev.key) || (ev.shiftKey && /^Digit([1-9])$/.exec(ev.code));
  if (crewKey) {
    // F1–F4 (or Shift+1–4) pick a crew member by roster position; plain digits pick a beat.
    ev.preventDefault();
    const u = S.view && !S.view.outcome && S.view.units[+crewKey[1] - 1];
    if (u) selectUnit(u.id);
    return;
  }
  const k = ev.key.toLowerCase();
  if (k === "q") return rotate(-1);
  if (k === "a" && !ev.ctrlKey && !ev.metaKey) return toggleArt();
  if (k === "e" && !ev.ctrlKey) return rotate(1);
  if (k === "?") return $("help").showModal();
  if (k === "r" && !ev.ctrlKey && !ev.metaKey) return replayLast();
  if (!S.view || S.view.outcome) return;
  if (k === "escape") return cancel();
  if (k === "enter") return endTurn();
  if (k === "tab") {
    ev.preventDefault();
    const ids = livingUnits().map((u) => u.id).filter((id) => S.plan[id]);
    const i = ids.indexOf(S.sel);
    selectUnit(ids[(i + (ev.shiftKey ? ids.length - 1 : 1)) % ids.length]);
    return;
  }
  if (["1", "2", "3", "4", "5", "6"].includes(k) && +k <= S.info.rules.beats && S.sel) {
    S.beat = +k - 1; S.tool = null; drawHud(); return;
  }
  const t = TOOLS.find((x) => x[3].toLowerCase() === k);
  const u = S.sel && unitById(S.sel);
  if (t && u && toolAvailable(u, t[0])) setTool(t[0]);
});
window.addEventListener("keyup", (ev) => { if (ev.key === "Shift") S.shift = false; });

// ---- turn flow --------------------------------------------------------------------------
async function newGame() {
  S.busy = true;
  $("loading").hidden = false;
  setStatus("Starting a game…");
  $("log").innerHTML = "";
  Object.assign(S, { pb: null, lastPb: null, problems: [], opts: new Map(), previews: new Map(), reach: new Map(), tool: null, step: null });
  $("playback").hidden = true;
  const out = await callJson("start", $("map").value, Number($("seed").value) || 0);
  S.campaign = null;
  begin(out);
}

// Campaign missions start here too (system.js launches them with the roster).
function beginCampaignMission(out) {
  S.busy = true;
  $("log").innerHTML = "";
  Object.assign(S, { pb: null, lastPb: null, problems: [], opts: new Map(), previews: new Map(), reach: new Map(), tool: null, step: null });
  $("playback").hidden = true;
  S.campaign = { title: out.title, crew: out.crew || {} };
  begin(out);
}

function campaignControls() {
  const on = !!S.campaign;
  for (const id of ["map", "new"]) $(id).hidden = on;
  $("seed").parentElement.hidden = on;
  $("withdraw").hidden = !on;
  $("campaign-btn").hidden = on;
}

function syncMissionMusic(view, phase) {
  if (!view) return;
  const env = view.env || {};
  const vacuum = Object.values(env.windows || {}).some((w) => w.state === "broken")
    || (env.holes || []).some((h) => h.hull);
  const powerOff = Object.values(env.power || {}).some((on) => !on);
  const zeroG = env.gravity === false;
  const extracting = !!env.objective_done;
  music.setMissionState({
    phase: view.outcome && phase !== "watch" ? "end" : phase,
    vacuum, powerOff, zeroG, extracting,
  });
}

function begin(out) {
  campaignControls();
  S.info = out.info; S.view = out.view;
  if (!S.view.env.objective_done && music.wanted === "extraction") music.setScene("mission");
  syncMissionMusic(S.view, "plan");
  cam = new Camera(S.info.width, S.info.height);
  frameCamera();
  emptyPlan();
  S.busy = false;
  $("loading").hidden = true;
  setStatus(S.campaign ? `Campaign · ${S.campaign.title}` : `${S.info.name} · seed ${S.info.seed}`);
  selectUnit(livingUnits()[0].id);
  planChanged();
  coachStart();
  clockStart();
}

// ---- planning time ----------------------------------------------------------------------
// How long the player plans each turn goes into the replay (the target is under two
// minutes). Watching a replayed turn, a hidden tab and the feedback form do not count.
const clock = { t0: 0, paused: 0, since: null };
function clockStart() { clock.t0 = performance.now(); clock.paused = 0; clock.since = null; }
function clockPause() { if (clock.since === null) clock.since = performance.now(); }
function clockResume() {
  if (clock.since !== null) { clock.paused += performance.now() - clock.since; clock.since = null; }
}
function planSeconds() { clockResume(); return Math.max(0, (performance.now() - clock.t0 - clock.paused) / 1000); }
document.addEventListener("visibilitychange", () => {
  if (document.hidden) clockPause();
  else if (!S.pb && !$("feedback").open) clockResume();
});

async function endTurn() {
  if (S.busy || S.pb || S.view.outcome) return;
  const planned = Object.values(S.plan).some((sl) => sl.some((a) => a));
  if (!planned && !(await ask("No one has an action planned. End the turn anyway?", { yes: "End turn" }))) return;
  S.busy = true; drawSide();
  setStatus("The guards are planning…");
  try {
    const out = await callJson("resolve", JSON.stringify(cleanPlan()), planSeconds());
    if (out.error) { setStatus(out.error); S.busy = false; drawHud(); return; }
    appendLog(out.turn, out.beats);
    S.problems = out.dropped && out.dropped.length ? out.dropped : [];
    const anims = [];
    let prev = S.view;
    for (const b of out.beats) { anims.push(new BeatAnim(prev, b, S.info)); prev = b.view; }
    S.pb = { turn: out.turn, beats: out.beats, anims, i: 0, k: 0, paused: false, speed: +$("pb-speed").value, last: null, ended: false };
    S.lastPb = { turn: out.turn, beats: out.beats, anims, plan: S.plan };
    S.opts = new Map(); S.previews = new Map(); S.reach = new Map();
    S.tool = null;
    lastBeatShown = -1;
    $("playback").hidden = false;
    setStatus(`Turn ${out.turn} playing`);
    syncMissionMusic(S.view, "watch");
    music.onCommit();
    drawHud(); drawPlayback();
    coachEvent("turn");
  } catch (e) { setStatus(String(e)); }
  S.busy = false;
}

function drawPlayback() {
  const pb = S.pb;
  if (!pb) return;
  $("pb-label").textContent = `Turn ${pb.turn} · beat ${pb.beats[pb.i].beat} of ${S.info.rules.beats}`;
  $("pb-pause").textContent = pb.paused && !pb.ended ? "▶" : "⏸";
  $("pb-pause").disabled = pb.ended;
  $("pb-step").disabled = pb.ended;
  drawSide();
}
function togglePause() {
  if (!S.pb || S.pb.ended) return;
  S.pb.paused = !S.pb.paused;
  drawPlayback();
}
function stepBeat() {
  const pb = S.pb;
  if (!pb) return;
  if (pb.i < pb.beats.length - 1) { pb.i++; pb.k = 0; pb.paused = true; }
  else return finishPlayback();
  drawPlayback();
}
function replayTurn() {
  const pb = S.pb;
  if (!pb) return;
  Object.assign(pb, { i: 0, k: 0, paused: false, ended: false, last: null, stopUntil: 0 });
  lastBeatShown = -1;
  syncMissionMusic(pb.anims[0].prev, "watch");
  drawPlayback();
}
function finishPlayback() {
  const pb = S.pb;
  if (!pb) return;
  S.view = pb.beats[pb.beats.length - 1].view;
  S.pb = null;
  $("playback").hidden = true;
  syncMissionMusic(S.view, S.view.outcome ? "end" : "plan");
  if (pb.restore) {
    // a replay of the last turn: go back to the plan being made, untouched
    Object.assign(S, pb.restore);
    clockResume();
    setStatus(S.view.outcome ? "Mission over" : `Turn ${S.view.turn}: plan your moves`);
    drawHud(); planChanged();
    return;
  }
  emptyPlan();
  clockStart();
  const keep = livingUnits().find((u) => u.id === S.sel) || livingUnits()[0];
  S.sel = keep ? keep.id : null;
  setStatus(S.view.outcome ? "Mission over" : `Turn ${S.view.turn}: plan your moves`);
  if (S.sel && !S.view.outcome) selectUnit(S.sel); else drawHud();
  planChanged();
}

function replayLast() {
  const last = S.lastPb;
  if (!last || S.pb || S.busy) return;
  const restore = { plan: S.plan, sel: S.sel, beat: S.beat, tool: S.tool, step: S.step };
  S.tool = null; S.step = null; S.plan = last.plan;
  clockPause();
  S.pb = { ...last, i: 0, k: 0, paused: false, speed: +$("pb-speed").value, last: null, ended: false, restore };
  lastBeatShown = -1;
  $("playback").hidden = false;
  syncMissionMusic(S.pb.anims[0].prev, "watch");
  setStatus(`Replaying turn ${last.turn}`);
  drawHud(); drawPlayback();
}

async function downloadReplay() {
  const json = await call("replay_json");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([json], { type: "application/json" }));
  a.download = `cold-orbit-${S.info.name.toLowerCase()}-${S.info.seed}.json`;
  a.click();
}

$("pb-pause").onclick = togglePause;
$("pb-step").onclick = stepBeat;
$("pb-replay").onclick = replayTurn;
$("pb-done").onclick = finishPlayback;
$("replay-last").onclick = replayLast;
$("pb-speed").onchange = () => { if (S.pb) S.pb.speed = +$("pb-speed").value; };
$("end").onclick = endTurn;
$("clear").onclick = () => { emptyPlan(); S.problems = []; S.tool = null; planChanged(); };
$("auto").onclick = async () => {
  S.busy = true; drawSide();
  setStatus("Thinking of a plan…");
  const p = await callJson("auto_plan");
  emptyPlan();
  for (const [uid, slots] of Object.entries(p)) if (S.plan[uid]) S.plan[uid] = slots;
  S.busy = false;
  setStatus("Suggested plan: check it in the timeline, then End turn.");
  planChanged();
};
$("new").onclick = () => newGame().catch((e) => setStatus(String(e)));

// ---- campaign ------------------------------------------------------------------------------
const space = initSpace({
  callJson,
  setStatus,
  onLaunch: beginCampaignMission,
  ui: (kind) => sfx.ui(kind),
  onExit: () => { S.campaign = null; newGame().catch((e) => setStatus(String(e))); },
  onNew: () => { space.close(); newCampaign().catch((e) => { setStatus(String(e)); showTitle(); }); },
  audio: { music, sfx, ambience },
});
async function returnToShip() {
  if (S.busy) return;
  S.busy = true;
  try {
    const out = await callJson("campaign_debrief");
    S.campaign = null;
    campaignControls();
    $("banner").hidden = true;
    await space.afterMission(out);
  } finally { S.busy = false; }
}
// ---- feedback (docs/feedback-loop.md) ------------------------------------------------------
const savedCampaign = () => { try { return JSON.parse(localStorage.getItem(SAVE_KEY) || "null"); } catch { return null; } };
async function feedbackContext() {
  if (space.isOpen()) {
    const v = space.state.view || {};
    return { mode: "campaign", campaign_day: v.day, replay: null, campaign_save: savedCampaign() };
  }
  let replay = null;
  try { replay = JSON.parse(await call("replay_json")); } catch { replay = null; }
  const v = S.view || {};
  return {
    mode: S.campaign ? "campaign-mission" : "skirmish",
    map: S.info && S.info.name, seed: S.info && S.info.seed, turn: v.turn,
    outcome: v.outcome || null, outcome_reason: v.outcome_reason || null,
    mission_title: S.campaign ? S.campaign.title : null,
    campaign_day: S.campaign && space.state.view ? space.state.view.day : null,
    replay, campaign_save: S.campaign ? savedCampaign() : null,
  };
}
const feedback = initFeedback({ callJson, context: feedbackContext, onOpen: clockPause, onClose: () => { if (!S.pb) clockResume(); } });
$("fb-btn").onclick = () => feedback.open();
$("sp-feedback").onclick = () => feedback.open();

$("withdraw").onclick = async () => {
  if (S.pb || S.busy) return;
  if (await ask("Withdraw now? Crew standing in the dock get away; anyone outside it is left behind and lost.", { yes: "Withdraw" })) returnToShip();
};
$("campaign-btn").onclick = () => space.start().catch((e) => setStatus(String(e)));
$("help-btn").onclick = () => $("help").showModal();
$("rot-l").onclick = () => rotate(-1);
$("rot-r").onclick = () => rotate(1);
$("labels").onclick = () => { S.showLabels = !S.showLabels; drawTop(); };
$("art").onclick = toggleArt;
loadSprites().then(() => { if (S.view) drawTop(); });
$("coach-again").onclick = () => { localStorage.removeItem(COACH_KEY); $("help").close(); coach.i = 0; coach.on = true; showCoach(); };
window.addEventListener("resize", resize);

// ---- first-game tips --------------------------------------------------------------------
const COACH_KEY = "cold-orbit.coach.v1";
const TIPS = [
  { at: "crew", text: "<b>Your crew.</b> Four mercenaries, each with a role. Click one, or press <kbd>Tab</kbd>. Green pips are health, blue dots are actions left this turn." },
  { at: "timeline", text: "<b>The timeline.</b> A turn has <b>3 beats</b>. Each crew member places <b>2 actions</b> on them. On each beat, everyone (guards too) acts <b>at the same time</b>." },
  { at: "stage", text: "<b>Click a lit square</b> to move there. <b>Click a guard</b> to shoot it. Hover first: the red line shows exactly what the shot would hit." },
  { at: "actions", text: "<b>Guards that move dodge plain shots.</b> Use <b>Overwatch</b> (<kbd>O</kbd>, or <kbd>Shift</kbd>-click) to cover a line: the first guard that walks into it is shot." },
  { at: "objective", text: "<b>Goal:</b> start the glowing green <b>drill</b> (stand next to it, <b>Use</b>), then get everyone back to the striped dock. Press <b>End turn</b> when your plan is set." },
];
const coach = { i: 0, on: false };
function coachStart() {
  if (localStorage.getItem(COACH_KEY)) return;
  coach.on = true; coach.i = 0;
  showCoach();
}
function coachEvent(what) {
  if (!coach.on) return;
  if ((what === "selected" && coach.i === 0) || (what === "placed" && coach.i === 2)) { coach.i++; showCoach(); }
  if (what === "turn") { coach.on = false; localStorage.setItem(COACH_KEY, "1"); $("coach").hidden = true; }
}
function showCoach() {
  const el = $("coach");
  if (!coach.on || coach.i >= TIPS.length) {
    el.hidden = true;
    if (coach.on) { coach.on = false; localStorage.setItem(COACH_KEY, "1"); }
    return;
  }
  const tip = TIPS[coach.i];
  el.innerHTML = `<div>${tip.text}</div><div class="row"><span class="n">Tip ${coach.i + 1} of ${TIPS.length}</span><button id="c-skip">Skip tips</button><button class="primary" id="c-next">${coach.i === TIPS.length - 1 ? "Let’s go" : "Next"}</button></div>`;
  el.hidden = false;
  const r = $(tip.at).getBoundingClientRect();
  const w = 340;
  let x, y;
  if (tip.at === "stage") { x = innerWidth / 2 - w / 2 - 150; y = innerHeight / 2 - 60; }
  else if (tip.at === "crew" || tip.at === "timeline") { x = r.left; y = r.top - el.offsetHeight - 12; }
  else if (tip.at === "actions") { x = r.left - w - 14; y = r.top; }
  else { x = r.left; y = r.bottom + 10; }
  el.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, x))}px`;
  el.style.top = `${Math.max(56, Math.min(innerHeight - 160, y))}px`;
  $("c-next").onclick = () => { coach.i++; showCoach(); };
  $("c-skip").onclick = () => { coach.i = TIPS.length; showCoach(); };
}

// ---- opening screen -----------------------------------------------------------------------
// The page opens here once the engine is loaded; the campaign is the main way in. The Saturn
// backdrop starts rendering at once, while the engine loads, and only animates while shown.
const vista = initVista($("vista"));
function showTitle() {
  const saved = space.hasSave();
  $("loading").hidden = true;
  $("t-continue").hidden = !saved;
  $("t-saved").hidden = !saved;
  $("t-continue").classList.toggle("primary", saved);
  $("t-new").classList.toggle("primary", !saved);
  $("title").hidden = false;
  vista.start();
  (saved ? $("t-continue") : $("t-new")).focus();
  setStatus("Ready");
}
function leaveTitle(go) {
  $("title").hidden = true;
  $("t-error").hidden = true;
  vista.stop();
  go().catch((e) => {
    console.error(e);
    space.close();
    showTitle();
    $("t-error").textContent = `Could not start: ${e && e.message ? e.message : e}`;
    $("t-error").hidden = false;
    setStatus("Could not start");
  });
}
$("t-continue").onclick = () => leaveTitle(() => space.start());
// A new campaign opens with the prologue over the title's backdrop, then the crew manifest;
// Back returns to the title.
const prologue = () => playIntro({ music, voiceOn: () => voice.on });
async function newCampaign() {
  const defaults = await callJson("campaign_defaults");
  const identity = await openManifest(defaults);
  if (!identity) { showTitle(); return; }
  await space.start(true, identity);
}
$("t-new").onclick = async () => {
  if (space.hasSave() && !(await ask("Start a new campaign? The current one is lost.", { yes: "New campaign" }))) return;
  await prologue();
  leaveTitle(newCampaign);
};
$("t-intro").onclick = async () => {
  await prologue();
  $("t-intro").focus();
};
$("t-skirmish").onclick = () => leaveTitle(newGame);
$("t-help").onclick = () => $("space-help").showModal();

// ---- start --------------------------------------------------------------------------------
resize();
requestAnimationFrame(frame);
ready.then((maps) => {
  const sel = $("map");
  for (const m of maps) sel.add(new Option(m.replace(/^data\//, "").replace(/\.toml$/, "").replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()), m));
  sel.value = maps.find((m) => m.includes("repossession")) || maps[0];
  showTitle();
}).catch((e) => setStatus("Could not start: " + e));

// for automated checks
window.__cold_orbit = { S, vista, intro: playIntro, sprites, voice, space, music, sfx, ambience, get cam() { return cam; }, feel: { trauma, bursts, state: FEEL } };
