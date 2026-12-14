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
import { initAlpha } from "./alpha.js";
import { openManifest } from "./manifest.js";
import { openLoadout } from "./loadout.js";
import { playIntro } from "./intro.js";
import { initVista } from "./vista.js";
import { ask } from "./ask.js";
import { portraitHtml, paintAll, SHIP_NAMES } from "./portrait.js";
import { $, esc, key, same, cheb, storage } from "./util.js";
import { initWorker } from "./worker_client.js";
import { initCoach } from "./coach.js";
import { initGuide, guideBtn, guideLink } from "./guide.js";
import { initLoading } from "./loading.js";
import { touchGestures } from "./touch.js";
import { initDevice } from "./device.js";
import { loadScenes, mountScenes, sceneHtml, sceneState } from "./scene.js";
import { openCodex } from "./codex.js";
import { christenShip, openShipPreview } from "./shippreview.js";
import {
  ROLE_NAME, ROLE_ABOUT, STANCE_NAME, ITEM_NAME, ACTION_INFO, TOOLS,
  alive, unitById as unitByIdOf, livingUnits as livingUnitsOf, guardsInSight as guardsInSightOf,
  atFor as atForOf, stanceFor as stanceForOf, stanceDuring as stanceDuringOf,
  gaitRange as gaitRangeOf, apUsed as apUsedOf, apLeft as apLeftOf, totalApLeft as totalApLeftOf,
  crewPositionsAt as crewPositionsAtOf, crewBumps as crewBumpsOf,
  chargeBlows as chargeBlowsOf, chargeVictims as chargeVictimsOf, chargesLeft as chargesLeftOf,
  roomName, nameList as nameListOf, describeAction, squaresWithin as squaresWithinOf,
  toolCount as toolCountOf, toolAvailable as toolAvailableOf, interactLabel,
} from "./plan.js";

const setStatus = (t) => ($("status").textContent = t);
const loading = initLoading();
const { ready, call, callJson } = initWorker({
  onProgress: (msg) => { setStatus(msg); loading.progress(msg); },
  onFatal: (msg) => { setStatus("Could not start: " + msg); loading.error("Could not start: " + msg); },
});

// ---- state --------------------------------------------------------------------------
const S = {
  info: null, view: null, plan: {}, history: [], sel: null, beat: 0, tool: null, step: null,
  doorAt: new Map(), pipeAt: new Map(), windowAt: new Map(), planVersion: 0,
  opts: new Map(), previews: new Map(), reach: new Map(),
  hover: null, shift: false, problems: [], validateToken: 0, busy: false,
  pb: null, showLabels: false, log: [], gait: "run",
  scrub: 0, scrubTimer: null, proj: null, projToken: 0,
};
const FAST_PREVIEWS = new Map();
let fastPreviewVer = -1;
let cam = null;
// Game feel (feel.js): screen shake, planning ripples, and timings of small reactions.
const trauma = new Trauma();
const bursts = new Bursts();
const FEEL = { hop: null, selAt: 0, denyAt: -1e9, just: null, hoverDraw: null, panTarget: null, lastNow: 0 };

const unitById = (uid) => unitByIdOf(S, uid);
// E3: the selected unit's weapon sets how far it can shoot.
const selRange = () => unitById(S.sel)?.shot_range ?? S.info.rules.shot_range;
const selWeaponName = () => { const w = unitById(S.sel)?.weapon; return w && S.info.weapons?.[w] ? S.info.weapons[w].name : ""; };
const livingUnits = () => livingUnitsOf(S);
const guardsInSight = () => guardsInSightOf(S);
const atFor = (uid, idx) => atForOf(S, uid, idx);
const stanceFor = (uid, idx) => stanceForOf(S, uid, idx);
const stanceDuring = (uid, idx) => stanceDuringOf(S, uid, idx);
const gaitRange = (g) => gaitRangeOf(S, g);
const apUsed = (uid) => apUsedOf(S, uid);
const apLeft = (uid) => apLeftOf(S, uid);
const totalApLeft = () => totalApLeftOf(S);
const crewPositionsAt = (idx) => crewPositionsAtOf(S, idx);
const crewBumps = (idx) => crewBumpsOf(S, idx);
const chargeBlows = (i) => chargeBlowsOf(S, i);
const chargeVictims = (blast, i) => chargeVictimsOf(S, blast, i);
const chargesLeft = (u) => chargesLeftOf(S, u);
const nameList = (ids) => nameListOf(S, ids);
const describe = (a, i = null) => describeAction(S, a, i);
const squaresWithin = (at, range) => squaresWithinOf(S, at, range);
const toolCount = (u, t) => toolCountOf(S, u, t);
const toolAvailable = (u, t) => toolAvailableOf(S, u, t);

function clonePlan(p = S.plan) {
  return JSON.parse(JSON.stringify(p));
}
function pushUndo() {
  S.history.push({ plan: clonePlan(), sel: S.sel, beat: S.beat });
  if (S.history.length > 40) S.history.shift();
}
function undoPlan() {
  if (S.pb || S.busy || !S.view || S.view.outcome || !S.history.length) return;
  const prev = S.history.pop();
  S.plan = prev.plan;
  if (prev.sel && S.plan[prev.sel]) S.sel = prev.sel;
  S.beat = prev.beat ?? 0;
  S.tool = null; S.step = null;
  sfx.ui("select");
  setStatus("Undid last plan change.");
  planChanged();
}
function clearUnit() {
  if (S.pb || S.busy || !S.sel || !S.plan[S.sel]) return;
  if (!S.plan[S.sel].some((a) => a)) return;
  pushUndo();
  S.plan[S.sel] = Array(S.info.rules.beats).fill(null);
  S.beat = 0; S.tool = null; S.step = null;
  sfx.ui("select");
  planChanged();
}

function stopScrubPlay() {
  if (S.scrubTimer !== null) {
    clearInterval(S.scrubTimer);
    S.scrubTimer = null;
  }
}
function setScrub(b) {
  stopScrubPlay();
  const maxB = S.info ? S.info.rules.beats : 3;
  S.scrub = Math.max(0, Math.min(maxB, b));
  drawTimeline();
}
function stepScrub(delta) {
  if (S.pb || !S.view || S.view.outcome) return;
  const maxB = S.info.rules.beats;
  const next = (S.scrub + delta + maxB + 1) % (maxB + 1);
  setScrub(next);
  sfx.ui("select");
}
function toggleScrubPlay() {
  if (S.pb || !S.view || S.view.outcome) return;
  if (S.scrubTimer !== null) {
    stopScrubPlay();
    drawTimeline();
    return;
  }
  const maxB = S.info.rules.beats;
  S.scrub = 1;
  drawTimeline();
  S.scrubTimer = setInterval(() => {
    if (S.pb || !S.view || S.view.outcome) { stopScrubPlay(); return; }
    if (S.scrub >= maxB) {
      stopScrubPlay();
      drawTimeline();
      return;
    }
    S.scrub += 1;
    drawTimeline();
  }, 750);
}

function emptyPlan(resetHistory = true) {
  stopScrubPlay();
  S.scrub = 0;
  S.proj = null;
  S.plan = {};
  for (const u of livingUnits()) S.plan[u.id] = Array(S.info.rules.beats).fill(null);
  if (resetHistory) S.history = [];
  S.planVersion++;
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
function preview(kind, uid, at, aim, bounce = null, idx = S.beat, allowLean = true) {
  if (fastPreviewVer !== S.planVersion || (!S.previews.size && FAST_PREVIEWS.size)) {
    FAST_PREVIEWS.clear();
    fastPreviewVer = S.planVersion;
  }
  const leanFlag = kind === "throw" ? false : (!bounce && !!allowLean);
  const fk = `${idx}|${kind}|${uid}|${key(at)}|${key(aim)}|${bounce ? key(bounce) : ""}|${leanFlag ? "1" : "0"}`;
  if (FAST_PREVIEWS.has(fk)) return FAST_PREVIEWS.get(fk);
  const pos = kind === "throw" ? null : crewPositionsAt(idx);
  const st = kind === "throw" ? null : Object.fromEntries(Object.keys(S.plan).map((u) => [u, stanceDuring(u, idx)]));
  const k = `${kind}|${uid}|${key(at)}|${key(aim)}|${bounce ? key(bounce) : ""}|${leanFlag ? "1" : "0"}|${pos ? JSON.stringify(pos) : ""}|${st ? JSON.stringify(st) : ""}`;
  if (S.previews.has(k)) {
    const existing = S.previews.get(k);
    if (existing !== null) FAST_PREVIEWS.set(fk, existing);
    return existing;
  }
  S.previews.set(k, null);
  FAST_PREVIEWS.set(fk, null);
  const ver = S.planVersion;
  const req = kind === "throw"
    ? callJson("preview_throw", JSON.stringify(at), JSON.stringify(aim))
    : callJson("preview_shot", uid, JSON.stringify(at), JSON.stringify(aim), JSON.stringify(bounce), JSON.stringify(pos), JSON.stringify(st), leanFlag);
  req.then((r) => {
    S.previews.set(k, r);
    if (fastPreviewVer === ver) FAST_PREVIEWS.set(fk, r);
    if (!S.pb) drawTimeline();
  }).catch(() => {});
  return null;
}

// A planned shot that would hit one of our own, given the plan: the ally's id, or null.
function friendlyFire(uid, i) {
  const a = S.plan[uid][i];
  if (!a || !["Shoot", "Bank", "Overwatch"].includes(a.type)) return null;
  const pv = preview("shot", uid, atFor(uid, i), a.aim, a.bounce || null, i, a.type === "Shoot");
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

// What clicking `p` would do right now, for the hint and the click handler.
const GUARD_ROLE_NAME = { patroller: "Patroller", suppressor: "Suppressor", breacher: "Breacher", guard: "Guard" };
function guardLabel(gid) {
  const g = guardsInSight().find((e) => e.id === gid);
  const num = gid.replace(/^g/, "");
  const name = g && g.role ? (GUARD_ROLE_NAME[g.role] || "Guard") : "Guard";
  return `${name} ${num}`;
}
function guardStatusNote(g) {
  if (!g) return "";
  const tags = [];
  if (g.status === "wounded") tags.push("wounded");
  if (g.pinned) tags.push("pinned");
  if (g.stance && g.stance !== "stand") tags.push(STANCE_NAME[g.stance]);
  return tags.length ? ` (${tags.join(", ")})` : "";
}
function telegraphSummary(gid) {
  const tgs = (S.view?.telegraphs || []).filter((t) => t.unit === gid);
  if (!tgs.length) return "";
  const fmt = (t) => {
    const b = (t.beats && t.beats.length ? t.beats : [t.beat]).join(",");
    if (t.kind === "overwatch") return `<b>Overwatch</b> beat ${b}`;
    if (t.kind === "aim") return `<b>Aimed shot</b> beat ${b}`;
    if (t.kind === "rush") return `<b>Rushing</b> beat ${b}`;
    if (t.kind === "throw") return `<b>Grenade</b> beat ${b}`;
    if (t.kind === "flash") return `<b>Flashbang</b> beat ${b}`;
    return t.kind;
  };
  return ` · Intent: ${tgs.map(fmt).join(", ")}`;
}

function intentAt(p) {
  if (!p || S.pb || S.view.outcome) return null;
  const crewHere = S.view.units.find((u) => alive(u) && same(u.pos, p));
  if (crewHere && (!S.tool || crewHere.id !== S.sel) && !["shoot", "watch", "bank2", "throw", "slow", "flash", "item", "charge"].includes(S.tool))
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
      const iceAt = gait === "run" ? path.findIndex((q) => S.view.grid[q[1]] && S.view.grid[q[1]][q[0]] === ":") : -1;
      const iceNote = iceAt >= 0 ? ` – <b style="color:#4fc3f7">running onto ice at ${key(path[iceAt])} slides one square on and loses the rest of the path. Sneak to cross it</b>` : "";
      return { kind: "move", path, gait, iceAt, text: `${verb} here ${beatTxt}` + (gait === "run" && path.length >= r.run_threshold ? " (running is loud)" : "") + iceNote };
    }
    case "shoot": case "watch": {
      if (cheb(at, p) === 0 || cheb(at, p) > selRange()) return null;
      const pv = preview("shot", S.sel, at, p, null, S.beat, true);
      let what = "";
      const pct = (c) => `${Math.round(100 * c)}%`;
      const odds = pv && pv.chance != null
        ? ` (<b>${pct(pv.chance)}</b> to hit, ${pct(pv.aimed_chance)} after Aim)` : "";
      if (pv && pv.stop) {
        const s = pv.stop;
        const hitG = s.kind === "unit" && s.ref.startsWith("g") ? guardsInSight().find((e) => e.id === s.ref) : null;
        const st = guardStatusNote(hitG);
        what = s.kind === "unit" ? (s.ref.startsWith("g")
          ? (pv.cover && pv.pinned_down ? ` – <b>${guardLabel(s.ref)}</b>${st} is pinned down behind cover: a hit <b>wounds</b> it${odds}`
            : pv.cover ? ` – <b>${guardLabel(s.ref)}</b>${st} is in cover: pins it (−${r.pinned_ap_loss} AP next turn), no wound${odds}. Hit it again while it is pinned, or flank it, to wound` : ` – <b>flanked!</b> Hits <b>${guardLabel(s.ref)}</b>${st} if it stays put${odds}`)
          : ` – <b style="color:#ff8a80">would hit your ${ROLE_NAME[unitById(s.ref)?.role] || s.ref}, who will be in the way</b>`)
          : s.kind === "screen" ? " – stops on low cover: whoever is there is keeping low"
          : s.kind === "wall" ? ` – <b style="color:#ff8a80">blocked: stops at a wall${same(pv.end, p) ? "" : " before it gets there"}</b>`
          : s.kind === "pipe" ? ` – <b style="color:#4fc3f7">breaks the coolant pipe: fog, and ice that trips runners</b>`
          : s.kind === "window" ? ` – <b style="color:#4fc3f7">breaks the window</b>`
          : ` – hits the ${s.kind}`;
      }
      const leanNote = pv && pv.lean ? " (leaning round the corner)" : "";
      const tgNote = guard ? telegraphSummary(guard.id) : "";
      if (tool === "watch") return { kind: "watch", aim: p, pv, text: `<b>Overwatch</b> this line ${beatTxt}${leanNote}: fires at the first guard that walks into it${guard ? ` · ${guardLabel(guard.id)}${guardStatusNote(guard)}` : ""}${tgNote}` };
      return { kind: "shoot", aim: p, pv, text: `<b>Shoot</b> ${beatTxt}${leanNote}${what}${tgNote}${guard ? ". Guards that move on this beat dodge – Shift-click for overwatch" : ""}` };
    }
    case "bank": {
      const o = optsNow();
      if (!o || !o.banks.some((b) => same(b, p))) return null;
      return { kind: "bank1", bounce: p, text: "Bounce off this wall" };
    }
    case "bank2": {
      const b = S.step;
      if (!b || same(p, b) || cheb(at, b) + cheb(b, p) > selRange()) return null;
      return { kind: "bank", bounce: b, aim: p, pv: preview("shot", S.sel, at, p, b, S.beat, false), text: `Bank shot via ${key(b)}` };
    }
    case "throw": case "slow": case "flash": {
      if (cheb(at, p) === 0 || cheb(at, p) > r.throw_range) return null;
      const text = tool === "flash"
        ? `Flashbang ${beatTxt}: everyone in sight of it is stunned for ${r.flash_beats} beats (no actions, no sight, no cover). Allies too.`
        : tool === "slow" ? "Slow grenade: goes off a beat later" : `Grenade ${beatTxt}: wounds everything in the blast`;
      const pv = preview("throw", S.sel, at, p);
      const how = pv && pv.blocked ? ` – <b style="color:#ff8a80">blocked: no throw line from here, it would land at your feet (not thrown)</b>`
        : pv && pv.lean ? " (leaning round the corner)" : "";
      return { kind: tool, aim: p, pv, text: text + how };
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
      if (!c) return chargeWalkIntent(p);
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

// X1 made easy: a wall one move away. The click plans the walk on this beat and the
// plant on the next, in one undo step.
function chargeWalk(p) {
  const o = optsNow();
  return o && o.charge_walks ? o.charge_walks.find((c) => same(c.wall, p)) : null;
}
function chargeWalkBlocker() {
  const n = S.info.rules.beats, slots = S.plan[S.sel];
  if (S.beat + 1 >= n) return "the plant would fall past the last beat. Start the walk on an earlier beat";
  if (slots[S.beat + 1] && slots[S.beat + 1].type !== "Wait") return `beat ${S.beat + 2} already has an action. Clear it, or start the walk on another beat`;
  const free = apLeft(S.sel) + (slots[S.beat] && slots[S.beat].type !== "Wait" ? 1 : 0);
  if (free < 2) return "walking there and planting takes 2 actions";
  return null;
}
function withSlots(uid, slots, fn) {
  const saved = S.plan[uid];
  S.plan[uid] = slots;
  try { return fn(); } finally { S.plan[uid] = saved; }
}
function chargeWalkIntent(p) {
  const c = chargeWalk(p);
  if (!c) return null;
  const why = chargeWalkBlocker();
  const what = c.hull
    ? `<b style="color:#ff8a80">Hull wall</b>: opens ${roomName(c.room)} to space.`
    : `Opens a way into <b>${roomName(c.into)}</b>.`;
  if (why) return { kind: "none", text: `<b>Breach charge</b> at ${key(p)}: ${why}.` };
  const plant = S.beat + 1;
  const slots = S.plan[S.sel].slice();
  slots[S.beat] = { type: "Move", path: c.path };
  slots[plant] = { type: "PlantCharge", wall: c.wall };
  const hurt = withSlots(S.sel, slots, () => chargeVictims(c.blast, plant));
  const later = chargeBlows(plant).idx === null;
  const spare = apLeft(S.sel) + (S.plan[S.sel][S.beat] && S.plan[S.sel][S.beat].type !== "Wait" ? 1 : 0) - 2;
  const warn = !hurt.length ? ""
    : !later && hurt.includes(S.sel) && spare <= 0 ? ` <b style="color:#ff8a80">⚠ ${nameList(hurt)} will be in the blast with no action left to step away: start the walk on beat ${S.info.rules.beats - 1} instead, so it blows next turn.</b>`
    : later ? ` <b style="color:#ffcc80">${nameList(hurt)} must move away on beat 1 next turn.</b>`
    : ` <b style="color:#ff8a80">⚠ ${nameList(hurt)} will be in the blast: plan a move away on beat ${chargeBlows(plant).idx + 1}.</b>`;
  return {
    kind: "chargeWalk", wall: c.wall, path: c.path, stand: c.stand, info: c, hurt, plant,
    text: `<b>Breach charge</b>: walk to ${key(c.stand)} on beat ${S.beat + 1}, plant on beat ${plant + 1}, blows on ${chargeBlows(plant).text}. ${what}${warn}`,
  };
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
    case "flash": place({ type: "Throw", aim: it.aim, flash: true }); return;
    case "decoy": place({ type: "PlantDecoy", aim: it.aim }); return;
    case "shove": {
      const names = { "0,-1": "n", "1,-1": "ne", "1,0": "e", "1,1": "se", "0,1": "s", "-1,1": "sw", "-1,0": "w", "-1,-1": "nw" };
      place({ type: "Shove", dir: it.dir, dirName: names[key(it.dir)] });
      return;
    }
    case "tag": place({ type: "Tag", target: it.target }); return;
    case "item": place({ type: "UseItem", aim: it.aim }); return;
    case "charge": place({ type: "PlantCharge", wall: it.wall }); return;
    case "chargeWalk": placeChargeWalk(it); return;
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
  pushUndo();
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

function placeChargeWalk(it) {
  if (!S.sel) return;
  pushUndo();
  const slots = S.plan[S.sel];
  slots[S.beat] = { type: "Move", path: it.path };
  slots[it.plant] = { type: "PlantCharge", wall: it.wall };
  const now = performance.now();
  bursts.spawn({ pos: it.wall, colour: ROLE_COLOUR[unitById(S.sel).role] });
  FEEL.hop = { uid: S.sel, at: now };
  FEEL.just = { key: `${S.sel}:${it.plant}`, at: now };
  sfx.ui("place");
  const next = slots.findIndex((a, i) => i > it.plant && !a);
  if (next >= 0 && apLeft(S.sel) > 0) S.beat = next;
  S.tool = null; S.step = null;
  if (it.hurt.length && chargeBlows(it.plant).idx !== null) {
    setStatus(next >= 0 && apLeft(S.sel) > 0
      ? `Charge set for ${chargeBlows(it.plant).text}. Now move ${nameList(it.hurt)} out of the blast on beat ${S.beat + 1}.`
      : `Charge set, but ${nameList(it.hurt)} will be in the blast and has no action left to step away.`);
  }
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

function drawSide() {
  const u = S.sel && unitById(S.sel);
  const planning = !S.pb && !S.view.outcome && alive(u);
  $("action-bar").hidden = !planning;
  $("sel-title").innerHTML = planning
    ? `<span style="color:${ROLE_COLOUR[u.role]}">●</span> ${ROLE_NAME[u.role]} <span class="beat">Beat <b>${S.beat + 1}</b> · ${apLeft(u.id)} AP left${STANCE_NAME[stanceFor(u.id, S.beat)] ? ` · ${STANCE_NAME[stanceFor(u.id, S.beat)]}` : ""}</span>${guideBtn(TOOL_GUIDE[S.tool] || "guide-actions", S.tool ? "this action" : "planning actions")}`
    : S.pb ? "Watching the turn" : S.view.outcome ? "Mission over" : "Select a crew member";
  const gaits = $("gaits");
  gaits.innerHTML = "";
  if (planning && S.info.rules.stance !== false) {
    const r = S.info.rules;
    for (const [g, label, tip] of [
      ["run", "Run", `Stand, up to ${r.move_range} squares (loud)`],
      ["sneak", "Sneak", `Crouch, up to ${r.sneak_range} squares (silent)`],
      ["crawl", "Crawl", `Prone, up to ${r.crawl_range} square (silent)`],
    ]) {
      const b = document.createElement("button");
      b.textContent = label;
      b.title = tip;
      b.dataset.gait = g;
      if ((S.gait || "run") === g) b.className = "on";
      b.onclick = () => { S.gait = g; drawSide(); };
      gaits.appendChild(b);
    }
    gaits.insertAdjacentHTML("beforeend", guideBtn("guide-stance", "gaits and stance"));
  }
  const box = $("actions");
  box.innerHTML = "";
  if (planning) {
    const slotAction = S.plan[u.id]?.[S.beat];
    const canSpend = apLeft(u.id) > 0 || (slotAction && slotAction.type !== "Wait");
    for (const [name, label, ic, k, tip] of TOOLS) {
      if (!toolAvailable(u, name)) continue;
      const b = document.createElement("button");
      const text = name === "item" && u.item ? (ITEM_NAME[u.item] || label) : label;
      const cnt = toolCount(u, name);
      const cntHtml = cnt !== null ? `<span class="cnt">×${cnt}</span>` : "";
      const noAp = !canSpend && name !== "wait";
      b.innerHTML = `<span class="ic">${ic}</span><span class="lbl">${esc(text)}</span>${cntHtml}<span class="k">${k}</span>`;
      b.title = noAp ? `${tip} (No actions left on this beat — clear one in the timeline first.)` : tip;
      b.className = (S.tool === name || (S.tool === "bank2" && name === "bank") ? "on " : "")
        + (name === "watch" ? "watch " : "")
        + (noAp ? "noap" : "");
      b.onclick = () => setTool(name);
      box.appendChild(b);
    }
  }
  drawPrompt(u, planning);
  const lock = S.busy || !!S.pb || !!S.view.outcome;
  const anyPlanned = Object.values(S.plan).some((sl) => sl.some((a) => a));
  const unitPlanned = !!(u && S.plan[u.id] && S.plan[u.id].some((a) => a));
  $("end").disabled = $("auto").disabled = lock;
  $("clear").disabled = lock || !anyPlanned;
  $("clear-unit").disabled = lock || !unitPlanned;
  $("undo").disabled = lock || !S.history.length;
  $("replay-last").disabled = S.busy || !!S.pb || !S.lastPb;
  const badge = $("ap-badge");
  if (!lock && S.view && !S.view.outcome) {
    const rem = totalApLeft();
    badge.textContent = rem === 0 ? "All set" : `${rem} AP left`;
    badge.className = rem === 0 ? "ready" : "";
    $("end").classList.toggle("ready", rem === 0);
  } else {
    badge.textContent = "";
    badge.className = "";
    $("end").classList.remove("ready");
  }
}

// Which section of How to play explains each action tool.
const TOOL_GUIDE = {
  move: "guide-stance", stance: "guide-stance", shoot: "guide-shooting", aim: "guide-roles", watch: "guide-shooting",
  bank: "guide-roles", bank2: "guide-roles", throw: "guide-shooting", slow: "guide-roles", flash: "guide-roles",
  interact: "guide-goal", shove: "guide-roles", listen: "guide-roles", tag: "guide-roles", decoy: "guide-roles",
  charge: "guide-station", item: "guide-roles", command: "guide-roles",
};

function drawPrompt(u, planning) {
  const pr = $("prompt");
  pr.innerHTML = "";
  if (!planning || !S.tool) return;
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
    move: "Pick a gait above, then click a lit square to move.",
    shoot: `Click a square up to ${selRange()} away${selWeaponName() ? ` (${selWeaponName()})` : ""}. Hover to see hit odds.`,
    watch: "Click a square to cover the line to it for this beat.",
    bank: "Click a highlighted wall square to bounce off.",
    bank2: "Now click the square to aim at.",
    throw: `Click a square up to ${r.throw_range} away.`,
    slow: `Click a square up to ${r.throw_range} away.`,
    flash: `Click a square up to ${r.throw_range} away. Keep the stack out of its sight: round the door jamb or behind a wall.`,
    decoy: `Click a square up to ${r.decoy_range} away.`,
    shove: "Click a square next to you, or pick a direction.",
    tag: "Click a guard in sight.",
    charge: "Click a marked wall. Bright ✸ walls are next to you; dim ones are a short walk away, and the click plans the walk and the plant together. It blows on the next beat, so plan a move away.",
    item: u.item === "breach_seal" ? "Click a window next to you to seal it." : u.item === "smoke" ? "Click a square for smoke." : "Click yourself or an adjacent ally.",
  }[S.tool];
  if (text) {
    pr.textContent = text;
    if (TOOL_GUIDE[S.tool]) pr.insertAdjacentHTML("beforeend", ` ${guideLink(TOOL_GUIDE[S.tool])}`);
  }
  if (S.tool === "stance") {
    pr.textContent = `${ROLE_NAME[u.role]} is ${STANCE_NAME[stanceFor(u.id, S.beat)]}. Set a stance (1 action): `;
    pr.insertAdjacentHTML("beforeend", guideLink("guide-stance"));
    choice([["Stand", () => place({ type: "Stance", stance: "stand" })], ["Crouch", () => place({ type: "Stance", stance: "crouch" })], ["Prone", () => place({ type: "Stance", stance: "prone" })]]);
  }
  if (S.tool === "interact") {
    getOpts().then((o) => {
      if (S.tool !== "interact") return;
      const items = o.interacts.map((i) => [interactLabel(i.feature, i.value), () => place({ type: "Interact", feature: i.feature, value: i.value })]);
      const why = (o.blocked || []).map((b) => blockedText(b)).join(" ");
      pr.textContent = items.length ? "Choose:" : why || "Nothing here to use. Move next to a door or console on an earlier beat first.";
      choice(items);
      if (items.length && why) pr.appendChild(Object.assign(document.createElement("div"), { className: "small muted", textContent: why }));
    });
  } else if (S.tool === "shove") {
    getOpts().then((o) => choice(Object.entries(o.dirs).map(([n, d]) => [n.toUpperCase(), () => place({ type: "Shove", dir: d, dirName: n })])));
  } else if (S.tool === "charge") {
    getOpts().then((o) => {
      if (S.tool !== "charge") return;
      if (!o.charges.length) {
        pr.textContent = (o.charge_walks || []).length
          ? "No wall straight next to you. Click a dim ✸ wall to walk up to it and plant on the next beat."
          : "No plain wall within one move. Move closer to one on an earlier beat first.";
        return;
      }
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

// Why a console next to the unit cannot be used (O1, O3, O4), in player terms.
function blockedText(b) {
  if (b.feature === "transmitter") {
    const job = S.view.env.transmitter && S.view.env.transmitter.job;
    if (/only the crew member/.test(b.reason) && job) return `Only ${unitName(job)} can plant the transmitter. It is an optional side job: the mission goal is the green objective console.`;
    if (/already planted/.test(b.reason)) return "The transmitter is already planted.";
    return "No transmitter job on this mission.";
  }
  if (/^cache\d+$/.test(b.feature)) return /empty/.test(b.reason) ? "The salvage cache is empty." : "Only the crew can take salvage.";
  if (b.feature === "gravity" || b.feature.startsWith("power:")) return "Only the engineer can work this console.";
  return b.reason.charAt(0).toUpperCase() + b.reason.slice(1) + ".";
}

function commandForm(u, pr) {
  const cues = S.info.rules.bond_sync ? (S.info.sync_cues || []) : [];
  const livingRoles = new Set(livingUnits().map((c) => c.role));
  pr.innerHTML = "";

  if (cues.length) {
    const head = document.createElement("div");
    head.className = "cue-head";
    head.innerHTML = "<b>Heist cues</b> <span class=\"muted\">(1 AP · active all turn while Leader lives)</span>";
    pr.appendChild(head);
    const cueRow = document.createElement("div");
    cueRow.className = "choices cue-row";
    for (const c of cues) {
      const missing = c.roles.filter((r) => !livingRoles.has(r));
      const b = document.createElement("button");
      b.className = "cue-btn";
      b.disabled = missing.length > 0;
      const pair = c.roles.map((r) => ROLE_NAME[r] || r).join(" → ");
      b.innerHTML = `<span class="cue-name">✦ ${esc(c.label)}</span><span class="cue-pair">${esc(pair)}</span>`;
      b.title = missing.length ? `Needs a living ${missing.join(" and ")}` : c.summary;
      b.onclick = () => place({ type: "SyncOrder", cue: c.name });
      cueRow.appendChild(b);
    }
    pr.appendChild(cueRow);
  }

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
  go.textContent = "Set trigger";
  go.className = "primary";
  go.onclick = () => place({
    type: "Command", ally: ally.value, from_beat: +from.value, to_beat: +to.value, condition: cond.value,
    area: cond.value === "noise_in_area" && area.value ? area.value : null,
  });
  const trigHead = document.createElement("div");
  trigHead.className = "cue-sub muted";
  trigHead.textContent = "Or re-time an ally’s action if a trigger fires:";
  const row = document.createElement("div");
  row.className = "choices";
  row.append(ally, "from", from, "to", to, "if", cond, area, go);
  pr.append(trigHead, row);
}

function drawCrew() {
  const el = $("crew");
  el.innerHTML = "";
  S.view.units.forEach((u, i) => {
    const ok = alive(u);
    const left = ok && S.plan[u.id] ? apLeft(u.id) : 0;
    const d = document.createElement("div");
    d.className = "card" + (S.sel === u.id && !S.pb ? " sel" : "") + (ok && left === 0 && !S.pb ? " ready" : "") + (ok ? "" : " dead");
    const used = ok && S.plan[u.id] ? apUsed(u.id) : 0;
    const maxHp = u.max_hp ?? 2;
    const hp = u.hp ?? (u.status === "ok" ? maxHp : u.status === "wounded" ? 1 : 0);
    const pips = [...Array(maxHp)].map((_, i) => `<span class="pip ${i < hp ? (hp > 1 ? "hp" : "hurt") : ""}"></span>`).join("")
      + "&nbsp;" + [...Array(u.ap)].map((_, i) => `<span class="pip ${i < u.ap - used ? "ap" : "used"}"></span>`).join("");
    const tags = [];
    if (ok && u.suit_air_max > 0 && u.suit_air < u.suit_air_max) {
      tags.push(`<span class="tag ${u.suit_air <= 1 ? "danger" : "warn"}" title="Suit air beats left in vacuum">O₂ ${u.suit_air}/${u.suit_air_max}</span>`);
    }
    if (ok && u.drifting) tags.push(`<span class="tag info" title="Drifting in zero-G">Drift</span>`);
    if (ok && u.tether) tags.push(`<span class="tag info" title="Tethered against vacuum pull">Tether</span>`);
    if (ok && u.stunned) tags.push(`<span class="tag danger" title="Stunned by a flashbang: does nothing on beats 1 to ${u.stunned} of this turn">Stunned ${u.stunned}</span>`);
    const kit = [];
    const wpn = u.weapon && S.info.weapons?.[u.weapon];
    if (wpn) kit.push(`${wpn.name} (${u.shot_range ?? wpn.shot_range})`);  // E3
    if (u.grenades) kit.push(`${u.grenades} grenade${u.grenades > 1 ? "s" : ""}`);
    if (u.slow_grenades) kit.push(`${u.slow_grenades} slow`);
    if (u.flashbangs) kit.push(`${u.flashbangs} flashbang${u.flashbangs > 1 ? "s" : ""}`);
    if (u.decoys) kit.push(`${u.decoys} decoy${u.decoys > 1 ? "s" : ""}`);
    if (u.charges) kit.push(`${u.charges} breach charge${u.charges > 1 ? "s" : ""}`);
    if (u.item) kit.push(ITEM_NAME[u.item] || u.item.replace("_", " "));
    if (ok && u.stance && u.stance !== "stand") kit.unshift(STANCE_NAME[u.stance]);
    const who = S.campaign && S.campaign.crew[u.id];
    d.innerHTML = (who
      ? `<span class="badge face" style="border-color:${ROLE_COLOUR[u.role]}">${portraitHtml({ ...who, role: u.role, status: u.status }, 24)}</span>`
      : `<span class="badge" style="border-color:${ROLE_COLOUR[u.role]};color:${ROLE_COLOUR[u.role]}">${ROLE_LETTER[u.role]}</span>`)
      + `<span class="name">${who ? `${esc(who.name.split(" ")[0])} <span class="role-tag" style="color:${ROLE_COLOUR[u.role]}">${ROLE_NAME[u.role]}</span>` : ROLE_NAME[u.role]} ${ok ? (u.pinned ? `<span class="tag warn" title="Pinned by fire from behind cover: fewer actions this turn">Pinned</span>` : "") : `<span style="color:#ff8a80">(${u.status})</span>`}<span class="pips" title="health · actions left">${ok ? pips : ""}</span></span>`
      + `<span class="meta" title="${ROLE_ABOUT[u.role]}">${tags.join("")}${ok ? `<span>${esc(kit.join(" · ") || ROLE_ABOUT[u.role])}</span>` : ""}</span>`;
    d.title = `${ROLE_ABOUT[u.role]} (F${i + 1} or Shift+${i + 1}; double-click to centre)`;
    if (ok) {
      d.onclick = () => !S.pb && selectUnit(u.id);
      d.ondblclick = () => centreOn(u.pos);
    }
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
  const scrub = !S.pb && !S.view.outcome ? S.scrub : 0;
  let h = "";
  if (!S.pb && !S.view.outcome) {
    const pb = scrub > 0 && S.proj && S.proj.beats ? S.proj.beats[scrub - 1] : null;
    const summary = scrub === 0
      ? "Step through Beats 1 → 3 to preview moves, drifts, vents, blasts, lights & sight ([ / ])"
      : pb && pb.summary && pb.summary.length
        ? pb.summary.join(" · ")
        : `Beat ${scrub} projected positions`;
    h += `<div id="scrubber" class="scrubber" role="group" aria-label="Projected beat scrubber">`;
    h += `<span class="scrub-label">Ghost</span>${guideBtn("guide-ghost", "checking a plan")}`;
    h += `<button class="scrub-btn${scrub === 0 ? " on" : ""}" data-s="0" title="Live positions now">Now</button>`;
    for (let b = 1; b <= n; b++) {
      const bp = S.proj && S.proj.beats ? S.proj.beats[b - 1] : null;
      const hasEvent = bp && ["detonations", "bonds", "movers", "harm"].some((k) => bp[k] && bp[k].length);
      h += `<button class="scrub-btn${scrub === b ? " on" : ""}${hasEvent ? " hot" : ""}" data-s="${b}" title="Projected state after Beat ${b} ([ / ])">B${b}</button>`;
    }
    h += `<button class="scrub-play${S.scrubTimer !== null ? " on" : ""}" title="${S.scrubTimer !== null ? "Stop preview" : "Preview Beats 1 → 3"}">${S.scrubTimer !== null ? "⏸" : "▶"}</button>`;
    h += `<span class="scrub-summary">${esc(summary)}</span>`;
    h += `</div>`;
  }
  h += `<table><tr><th class="who"></th>${[...Array(n)].map((_, i) => `<th class="${S.pb ? "" : "beat-hdr "}${i === curBeat ? "cur" : ""}${scrub === i + 1 ? " scrub-col" : ""}" data-b="${i}" title="${S.pb ? "" : `Switch to beat ${i + 1} (${i + 1})`}">Beat ${i + 1}${S.pb && i === curBeat ? " ▶" : scrub === i + 1 ? " ◈" : ""}</th>`).join("")}</tr>`;
  for (const u of S.view.units) {
    if (!S.plan[u.id]) continue;
    const left = apLeft(u.id);
    h += `<tr><td class="who" data-u="${u.id}" style="color:${ROLE_COLOUR[u.role]}">${ROLE_LETTER[u.role]} ${ROLE_NAME[u.role].slice(0, 5)}</td>`;
    S.plan[u.id].forEach((a, i) => {
      const cls = ["slot"];
      if (a) cls.push("full");
      if (a && a.type === "Overwatch") cls.push("watch");
      if (a && a.type === "SyncOrder") cls.push("cue");
      if (!S.pb && S.sel === u.id && S.beat === i) cls.push("cur");
      if (scrub === i + 1) cls.push("scrub-col");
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
      const inf = a ? (a.type === "Throw" && a.flash ? { ic: "✺" } : ACTION_INFO[a.type]) : null;
      const warnBoom = boom.length && chargeBlows(i).idx !== null;
      const body = a ? `${ff || bump || warnBoom ? "⚠ " : inf.ic} ${esc(describe(a, i))}` : left <= 0 && !S.pb ? "no actions left" : "—";
      h += `<td class="${cls.join(" ")}" data-u="${u.id}" data-b="${i}" title="${esc(bad || describe(a, i) || "Empty: click to plan this beat")}">${body}${a && !S.pb ? '<span class="x" data-x="1">✕</span>' : ""}</td>`;
    });
    h += "</tr>";
  }
  h += "</table>";
  h += `<div class="note">Everyone acts at once on each beat. ${S.pb ? "" : "Click a cell to plan · right-click to clear."}${guideBtn("guide-turn", "how a turn works")}</div>`;
  el.innerHTML = h;
  el.querySelectorAll(".scrub-btn").forEach((btn) => {
    btn.onclick = () => { setScrub(+btn.dataset.s); sfx.ui("select"); };
  });
  const playBtn = el.querySelector(".scrub-play");
  if (playBtn) playBtn.onclick = () => { toggleScrubPlay(); sfx.ui("select"); };
  el.querySelectorAll("th.beat-hdr").forEach((th) => {
    th.onclick = () => {
      if (S.pb || !S.sel) return;
      S.beat = +th.dataset.b; S.tool = null; S.step = null;
      getOpts().then(drawHud).catch(() => {});
      drawHud();
    };
  });
  el.querySelectorAll("td.slot").forEach((td) => {
    td.onclick = (ev) => {
      if (S.pb) return;
      const uid = td.dataset.u, i = +td.dataset.b;
      if (ev.target.dataset.x) { pushUndo(); S.plan[uid][i] = null; planChanged(); return; }
      S.sel = uid; S.beat = i; S.tool = null; S.step = null;
      getOpts().then(drawHud).catch(() => {});
      drawHud();
    };
    td.oncontextmenu = (ev) => {
      if (S.pb) return;
      ev.preventDefault();
      const uid = td.dataset.u, i = +td.dataset.b;
      if (S.plan[uid] && S.plan[uid][i]) {
        pushUndo();
        S.plan[uid][i] = null;
        sfx.ui("select");
        planChanged();
      }
    };
  });
  el.querySelectorAll("td.who").forEach((td) => (td.onclick = () => !S.pb && selectUnit(td.dataset.u)));
  $("problems").innerHTML = general.map(esc).join("<br>") + (cells.size ? `${general.length ? "<br>" : ""}${cells.size} planned action${cells.size > 1 ? "s" : ""} won’t work (orange in the timeline; hover for why). A unit with a problem does nothing.` : "");
}

// C4: who came back, by name, on the campaign's end-of-mission banner.
const ROLL_STATUS = { ok: "came back", wounded: "came back wounded" };
function rollCallHtml() {
  const rows = S.view.units.filter((u) => S.campaign.crew[u.id]).map((u) => {
    const who = S.campaign.crew[u.id], st = alive(u) ? u.status : "dead";
    return `<li class="${st}">${portraitHtml({ ...who, role: u.role, status: st }, 28)}<span><b>${esc(who.name)}</b> <span class="muted">${ROLL_STATUS[st] || "did not come back"}</span></span></li>`;
  });
  return rows.length ? `<ul class="roll-call" aria-label="Crew">${rows.join("")}</ul>` : "";
}

// A crew member's short name: the campaign name if there is one, else the role.
function unitName(id) {
  const who = S.campaign && S.campaign.crew[id];
  if (who) return who.name.split(" ")[0];
  const u = S.view && S.view.units.find((x) => x.id === id);
  return u ? ROLE_NAME[u.role] : id;
}

// O3, O4: optional side jobs. They pay only if whoever did them gets out alive.
function sideJobsHtml(env) {
  const parts = [];
  for (const c of env.caches || []) {
    parts.push(c.taken_by
      ? `<span title="Salvage pays only if ${esc(unitName(c.taken_by))} gets out alive.">salvage: ${esc(unitName(c.taken_by))} carries it</span>`
      : `<span title="A crew member next to the gold cache can Use it. Loud. Pays only if the carrier gets out alive.">salvage cache</span>`);
  }
  const tx = env.transmitter;
  if (tx) {
    parts.push(tx.planted_by
      ? `<span title="Pays only if ${esc(unitName(tx.job))} gets out alive.">transmitter planted</span>`
      : `<span title="Only ${esc(unitName(tx.job))} can plant it, from next to the purple point. Pays if they get out alive.">${esc(unitName(tx.job))}’s transmitter</span>`);
  }
  return parts.length ? `<span class="side">Optional: ${parts.join(" · ")}</span>` : "";
}

// O8: in a defence mission the clock is on the crew's side: say how long they still have to hold.
function defenceClock(remaining) {
  if (remaining > 3) return null;
  if (remaining <= 1) return { tier: 1, text: "Final turn: hold the helm and you have won" };
  return { tier: 1, text: `Hold ${remaining} more turns` };
}

// O7: the late-turn warning. Tier 1 is amber, 2 is red, 3 is the final turn.
function clockWarning(remaining, drillDone, outside) {
  if (remaining > 6 || (drillDone && outside === 0)) return null;
  const turns = `${remaining} turn${remaining === 1 ? "" : "s"} left`;
  const todo = drillDone
    ? `${outside} crew still outside the dock`
    : "the drill is not started";
  if (remaining <= 1) return { tier: 3, text: drillDone ? "Final turn: get everyone into the dock" : "Final turn: the drill is not started" };
  if (remaining <= 3) return { tier: 2, text: `Last turns (${remaining}): ${todo}` };
  return { tier: 1, text: `${turns}: ${drillDone ? todo : "start the drill"}` };
}

function drawTop() {
  const v = S.view;
  const done = v.env.objective_done;
  const live = livingUnits();
  const inDock = live.filter((u) => S.info.room_grid[u.pos[1]]?.[u.pos[0]] === S.info.extraction_room).length;
  const extraction = !!S.info.rules.extraction;
  const dockCount = done ? ` (${inDock}/${live.length})` : "";
  const side = sideJobsHtml(v.env);
  const defend = !!v.env.defend;
  const steps = defend
    ? `<span class="step now" title="Boarders are on your ship. You win if every boarder is down, or if none of them has worked the helm by the end of the last turn.">Hold the helm: keep the boarders off it</span>`
    : extraction
    ? `<span class="step ${done ? "done" : "now"}">1 Start the drill</span> · <span class="step ${done ? "now" : ""}">2 Everyone to the dock${dockCount}</span>`
    : `<span class="step ${done ? "done" : "now"}">Start the drill</span>`;
  $("objective").innerHTML = steps + guideBtn("guide-goal", "the goal and side jobs") + side;
  $("objective").classList.toggle("two", !!side);
  // O7: the limit differs by mission. `remaining` counts the turn being planned.
  const limit = v.turn_limit ?? S.info.rules.max_turns;  // 0: no limit
  const t = limit ? Math.min(v.turn, limit) : v.turn;
  const remaining = limit ? limit - t + 1 : Infinity;
  const outside = extraction ? live.length - inDock : 0;
  const guards = v.enemy_roster.length;
  const dockChip = extraction ? ` · Dock <b>${inDock}</b>/${live.length}` : "";
  const foe = defend ? "boarder" : "guard";
  $("turn").innerHTML = `Turn <b>${t}</b>${limit ? `/${limit}` : ""}${dockChip} · <b>${guards}</b> ${foe}${guards === 1 ? "" : "s"}`;
  $("turn").title = defend ? "Turn and boarders left. Hold the helm to the last turn, or down every boarder." : extraction ? "Turn, crew in the dock, and guards left." : "Turn and guards left.";
  const warn = defend ? defenceClock(remaining) : clockWarning(remaining, done, outside);
  $("turn").className = "chip" + (warn ? (warn.tier >= 2 ? " late critical" : " late") : "");
  if (warn && warn.tier > (S.clockTier || 0) && !v.outcome) setStatus(warn.text);
  S.clockTier = warn ? warn.tier : 0;
  const alerts = [];
  if (warn && !v.outcome) alerts.push(`<span class="env-pill clock${warn.tier >= 2 ? " danger" : ""}" title="${defend ? `The crew win if no boarder has taken the helm by the end of turn ${limit}.` : extraction ? `The mission is lost unless the drill is started and every survivor is in the dock by the end of turn ${limit}.` : `The mission is lost unless the drill is started by the end of turn ${limit}.`}">${esc(warn.text)}</span>`);
  const venting = Object.values(v.env.windows || {}).some((w) => w.state === "broken")
    || (v.env.holes || []).some((h) => h.hull);
  if (venting) alerts.push(`<span class="env-pill danger" title="At least one room is open to space">⚠ Vacuum venting</span>`);
  if (!v.env.gravity) alerts.push(`<span class="env-pill info" title="Zero gravity: moves and shoves drift">Zero-G</span>`);
  for (const [c, on] of Object.entries(v.env.power || {})) {
    if (!on) alerts.push(`<span class="env-pill" title="Circuit power is off">Dark: ${esc(c)}</span>`);
  }
  $("env-alerts").innerHTML = alerts.join("") + (alerts.length ? guideBtn("guide-station", "station hazards") : "");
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
    storage.set(PLAYED_KEY, "1");
    const win = S.view.outcome === "crew_win";
    $("banner").className = S.view.outcome;
    if (S.campaign) {
      $("banner").innerHTML = sceneHtml(win ? "outcome.win" : "outcome.fail") + `<h2>${win ? "MISSION COMPLETE" : "MISSION FAILED"}</h2><p>${esc(S.view.outcome_reason || "")}</p>`
        + rollCallHtml()
        + `<button class="primary" id="to-ship">Return to the ship ▶</button> <button id="fb-end" class="alpha-cta">Give feedback</button> <button id="dl">Download replay</button>`
        + `<p class="alpha-nudge">Alpha playtest — your replay attaches automatically. Two minutes of feedback helps tune the next build.</p>`;
      $("to-ship").onclick = returnToShip;
      paintAll($("banner"));
    } else {
      $("banner").innerHTML = sceneHtml(win ? "outcome.win" : "outcome.fail") + `<h2>${win ? "MISSION COMPLETE" : "MISSION FAILED"}</h2><p>${esc(S.view.outcome_reason || "")}</p>`
        + `<button class="primary" id="again">Play again</button> <button id="next-seed">New station layout seed</button> <button id="fb-end" class="alpha-cta">Give feedback</button> <button id="dl">Download replay</button>`
        + `<p class="alpha-nudge">Alpha playtest — your replay attaches automatically. Two minutes of feedback helps tune the next build.</p>`;
      $("again").onclick = () => newGame();
      $("next-seed").onclick = () => { $("seed").value = (+$("seed").value || 0) + 1; newGame(); };
    }
    $("dl").onclick = downloadReplay;
    mountScenes($("banner"));
    $("fb-end").onclick = () => feedback.open();
  }
}

// ---- log ------------------------------------------------------------------------------
function logClass(e) {
  const crew = new Set(S.view.units.map((u) => u.id));
  if (e.kind === "wounded" || e.kind === "killed" || e.kind === "vacuum" || e.kind === "ejected") return crew.has(e.target) ? "bad" : "good";
  if (e.kind === "helm_taken") return "bad";
  if (e.kind === "objective" || e.kind === "loot_taken" || e.kind === "transmitter_planted" || e.kind === "bond_sync") return "good";
  if (["heard", "spotted", "cache_noticed", "overwatch_fired", "window_broken", "pipe_broken", "ignited", "sync_ordered"].includes(e.kind)) return "info";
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
  if ($("log-drawer").hidden) $("log-badge").hidden = false;
}

// ---- plan checks ----------------------------------------------------------------------
async function planChanged() {
  S.planVersion++;
  drawHud();
  const token = ++S.validateToken;
  const pToken = ++S.projToken;
  const payload = JSON.stringify(cleanPlan());
  try {
    const [errs, proj] = await Promise.all([
      callJson("validate", payload),
      callJson("project", payload),
    ]);
    if (token === S.validateToken) S.problems = errs;
    if (pToken === S.projToken) S.proj = proj;
    if (token === S.validateToken || pToken === S.projToken) drawTimeline();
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
// Lookups that depend only on the briefing, built once per mission rather than every frame.
let infoMaps = { info: null };
function sceneMaps(info) {
  if (infoMaps.info !== info) {
    infoMaps = {
      info,
      doorAt: new Map(Object.entries(info.doors).map(([id, p]) => [key(p), id])),
      pipeAt: new Map(Object.entries(info.pipes || {}).map(([id, p]) => [key(p), id])),
      windowAt: new Map(Object.entries(info.windows || {}).map(([id, p]) => [key(p), id])),
    };
  }
  return infoMaps;
}

function baseScene(view) {
  const { doorAt, pipeAt, windowAt } = sceneMaps(S.info);
  return {
    info: S.info, view, doorAt, pipeAt, windowAt,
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
      units.push({ ...e, role: e.role || (c ? c.role : null), label: e.side === "guard" ? e.id.replace(/^g/, "") : e.glyph, selected: !S.pb && S.sel === e.id });
    } else objects.push(e);
  }
  return { units, objects };
}

function planningScene(hoverIntent = undefined) {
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
  const mark = (p, fill, stroke, lw) => sc.marks.set(key(p), { x: p[0], y: p[1], fill, stroke, lw });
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

  // Beat 1 -> 2 -> 3 ghost scrubber: show joint projected crew state, drifts/slides, detonations, opened sight lines & bond syncs
  const pb = S.scrub > 0 && S.proj && S.proj.beats ? S.proj.beats[S.scrub - 1] : null;
  if (pb) {
    for (const u of sc.units) if (u.side === "crew" && u.status !== "dead") u.alpha = 0.3;
    for (const p of pb.opened_sight || []) {
      mark(p, "rgba(79,195,247,.20)", "rgba(128,222,234,.52)", 1.2);
    }
    // Environment the plan changes: squares losing air, squares the plan puts in the dark.
    for (const p of pb.venting || []) mark(p, "rgba(224,247,250,.14)", "rgba(178,235,242,.45)", 1);
    for (const p of pb.vented || []) mark(p, "rgba(236,239,241,.22)", "rgba(236,239,241,.7)", 1.2);
    for (const p of pb.darkened || []) mark(p, "rgba(5,10,25,.45)", "rgba(92,107,192,.55)", 1);
    for (const h of pb.holes || []) {
      mark(h, "rgba(255,171,64,.36)", "#ffab40", 2);
      sc.badges.push({ pos: h, text: "✸ OPEN", colour: "#ffab40", ink: "#1a0d00", z: 48 });
    }
    for (const det of pb.detonations || []) {
      const isFlash = det.kind === "flashbang";
      const isHull = det.kind === "charge" && det.hull;
      const fill = isFlash ? "rgba(220,240,255,.32)" : isHull ? "rgba(255,65,65,.34)" : "rgba(255,115,40,.32)";
      const stroke = isFlash ? "#e3f2fd" : isHull ? "#ff5252" : "#ff8a40";
      for (const p of det.squares || []) mark(p, fill, stroke, 1.5);
      const tag = det.kind === "charge"
        ? (det.hull ? `✸ HULL B${pb.beat}` : `✸ BREACH B${pb.beat}`)
        : det.kind === "slow_grenade" ? `◐ SLOW BLAST B${pb.beat}`
          : det.kind === "flashbang" ? `✺ FLASH B${pb.beat}` : `● BLAST B${pb.beat}`;
      sc.badges.push({ pos: det.pos, text: tag, colour: stroke, ink: isFlash ? "#0d1b2a" : "#1a0d00", z: 66 });
    }
    for (const [uid, c] of Object.entries(pb.crew || {})) {
      const u = unitById(uid);
      if (!u || c.status === "dead") continue;
      const col = ROLE_COLOUR[u.role];
      if (c.walk_path && c.walk_path.length) {
        sc.paths.push({ pts: [c.from_pos, ...c.walk_path], colour: col, width: 3.5, arrow: !c.drift_path?.length });
      }
      if (c.drift_path && c.drift_path.length >= 2) {
        sc.paths.push({ pts: c.drift_path, colour: "#4fc3f7", width: 3, dash: [5, 4], arrow: true });
        sc.badges.push({ pos: c.pos, text: "DRIFT", colour: "#4fc3f7", ink: "#051524", z: 54 });
      } else if (c.slid) {
        sc.badges.push({ pos: c.pos, text: "ICE SLIDE", colour: "#80deea", ink: "#051524", z: 54 });
      }
      if (c.bumped) {
        sc.badges.push({ pos: c.pos, text: "⚠ BLOCKED", colour: "#ffb74d", ink: "#1a1000", z: 68 });
      }
      const sub = c.stance && c.stance !== "stand" ? c.stance : null;
      sc.ghosts.push({
        pos: c.pos,
        colour: col,
        fill: col + "38",
        text: ROLE_LETTER[u.role],
        sub,
        stance: c.stance,
        alpha: 0.94,
        bold: true,
      });
    }
    for (const sh of pb.shots || []) {
      const pts = sh.bounce ? [sh.from, sh.bounce, sh.end] : sh.lean ? [sh.from, sh.lean, sh.end] : [sh.from, sh.end];
      sc.lines.push({ pts, colour: "#ff6b6b", width: 3, dash: [6, 4], endMark: true });
      const pct = sh.chance != null ? `${Math.round(sh.chance * 100)}% ` : "";
      sc.badges.push({ pos: sh.end, text: `⌖ ${pct}B${pb.beat}`, colour: "#ff8a80", z: 32 });
    }
    // Things the plan's vents, gravity cuts and ice move (seen guards, crates, canisters).
    for (const m of pb.movers || []) {
      const pts = [m.from, ...m.path];
      const col = m.cause === "vent" ? "#b2ebf2" : "#4fc3f7";
      if (pts.length >= 2) sc.paths.push({ pts, colour: col, width: 2.6, dash: [5, 4], arrow: true });
      const tag = { vent: "VENT", drift: "DRIFT", ice: "ICE SLIDE", shove: "SHOVED" }[m.cause] || "MOVED";
      if (!m.ejected) sc.badges.push({ pos: m.pos, text: tag, colour: col, ink: "#051524", z: 52 });
    }
    for (const h of pb.harm || []) {
      const spaced = h.kind === "ejected";
      const text = spaced ? "✖ SPACED" : h.kind === "vacuum" ? "✖ VACUUM" : `AIR ${h.remaining}`;
      sc.badges.push({ pos: h.pos, text, colour: spaced || h.kind === "vacuum" ? "#ff5252" : "#ffb74d", ink: spaced ? "#fff" : "#1a0d00", z: 80 });
    }
    for (const b of pb.bonds || []) {
      const a = pb.crew && pb.crew[b.actor];
      const p = pb.crew && pb.crew[b.partner];
      if (a && p) sc.lines.push({ pts: [p.pos, a.pos], colour: "#ffd54f", width: 2.6, dash: [6, 4], z: 38 });
      if (a) sc.badges.push({ pos: a.pos, text: `✦ ${b.label}`, colour: "#ffd54f", ink: "#1a1200", z: 78 });
    }
    sc.hover = S.hover && S.hover;
    sc.hoverDraw = FEEL.hoverDraw;
    sc.hoverColour = "rgba(128,222,234,.75)";
    return sc;
  }

  // I8: telegraphed commitments of visible guards (overwatch lanes, aimed shots, rushes, grenades)
  for (const tg of S.view.telegraphs || []) {
    const btxt = (tg.beats && tg.beats.length ? tg.beats : [tg.beat]).join(",");
    if (tg.kind === "overwatch") {
      for (const p of tg.squares || []) mark(p, "rgba(255,105,40,.18)", "rgba(255,130,55,.45)", 1);
      sc.lines.push({ pts: [tg.origin, tg.target], colour: "rgba(255,115,50,.92)", width: 2.5, dash: [8, 5] });
      sc.badges.push({ pos: tg.origin, text: `◎ B${btxt}`, colour: "#ff7043", ink: "#1a0d00", z: 74 });
    } else if (tg.kind === "aim") {
      mark(tg.target, "rgba(255,60,80,.20)", "rgba(255,90,110,.70)", 1.5);
      sc.lines.push({ pts: [tg.origin, tg.target], colour: "rgba(255,75,95,.92)", width: 2.2, dash: [4, 4], endMark: true });
      sc.badges.push({ pos: tg.target, text: `⌖ B${btxt}`, colour: "#ff5252", ink: "#fff", z: 36 });
    } else if (tg.kind === "rush") {
      const pts = tg.squares && tg.squares.length ? [tg.origin, ...tg.squares] : [tg.origin, tg.target];
      sc.paths.push({ pts, colour: "rgba(255,65,125,.85)", width: 3, dash: [5, 4], arrow: true });
      sc.badges.push({ pos: tg.target, text: `» B${btxt}`, colour: "#ff4081", ink: "#fff", z: 24 });
    } else if (tg.kind === "throw") {
      for (const p of tg.squares || []) mark(p, "rgba(255,75,40,.22)", "rgba(255,100,45,.65)", 1.2);
      sc.lines.push({ pts: [tg.origin, tg.target], colour: "rgba(255,120,50,.92)", width: 2, dash: [3, 4], z: 32 });
      sc.badges.push({ pos: tg.target, text: `● B${btxt}`, colour: "#ff6e40", ink: "#1a0d00", z: 34 });
    } else if (tg.kind === "flash") {
      for (const p of tg.squares || []) mark(p, "rgba(220,235,255,.2)", "rgba(220,235,255,.6)", 1.2);
      sc.lines.push({ pts: [tg.origin, tg.target], colour: "rgba(220,235,255,.9)", width: 2, dash: [3, 4], z: 32 });
      sc.badges.push({ pos: tg.target, text: `✺ B${btxt}`, colour: "#e3f2fd", ink: "#0d1b2a", z: 34 });
    }
  }

  // planned actions of every crew member
  const bumps = [...Array(S.info.rules.beats)].map((_, i) => crewBumps(i));
  for (const [uid, slots] of Object.entries(S.plan)) {
    const u = unitById(uid);
    const col = ROLE_COLOUR[u.role];
    slots.forEach((a, i) => {
      if (!a) return;
      const at = atFor(uid, i);
      const isCurBeat = i === S.beat;
      const isSel = S.sel === uid;
      const alphaHex = isSel && isCurBeat ? "" : isCurBeat ? "bb" : isSel ? "88" : "55";
      const lineAlpha = isSel && isCurBeat ? 0.95 : isCurBeat ? 0.72 : isSel ? 0.55 : 0.35;
      const c = col + alphaHex;
      if (a.type === "Move") {
        sc.paths.push({ pts: [at, ...a.path], colour: c, width: isCurBeat ? 4 : 2.8, arrow: true });
        sc.badges.push({ pos: a.path[a.path.length - 1], text: `${i + 1}`, colour: col, z: 4 });
        if (bumps[i][uid]) sc.badges.push({ pos: a.path[a.path.length - 1], text: `⚠ bumps ${ROLE_NAME[unitById(bumps[i][uid]).role]}`, colour: "#ffb74d", ink: "#1a1000", z: 26 });
      } else if (a.type === "Shoot" || a.type === "Bank" || a.type === "Overwatch") {
        const pv = preview("shot", uid, at, a.aim, a.bounce || null, i, a.type === "Shoot");
        const end = pv ? pv.end : a.aim;
        const ff = friendlyFire(uid, i);
        if (ff) sc.badges.push({ pos: end, text: `⚠ hits ${ROLE_NAME[unitById(ff).role]}`, colour: "#ff5252", ink: "#fff", z: 52 });
        else if (pv && pv.stop && a.type !== "Overwatch") {
          // A planned shot that will not reach its aim: say so, not just draw a short line.
          if (pv.stop.kind === "wall" && !same(pv.end, a.aim)) sc.badges.push({ pos: end, text: "✕ blocked", colour: "#ff5252", ink: "#fff", z: 52 });
          else if (pv.stop.kind === "pipe" || pv.stop.kind === "window") sc.badges.push({ pos: end, text: `breaks ${pv.stop.kind}`, colour: "#4fc3f7", ink: "#051524", z: 52 });
        }
        const pts = a.bounce ? [at, a.bounce, end] : pv && pv.lean ? [at, pv.lean, end] : [at, end];
        if (a.type === "Overwatch") {
          if (pv) for (const p of pv.squares) mark(p, `rgba(255,154,60,${isCurBeat ? 0.24 : 0.10})`, null);
          sc.lines.push({ pts, colour: `rgba(255,154,60,${lineAlpha})`, width: isCurBeat ? 2.5 : 1.8, dash: [8, 5] });
          sc.badges.push({ pos: at, text: `◎${i + 1}`, colour: "#ff9a3c", z: 70 });
        } else {
          sc.lines.push({ pts, colour: `rgba(255,90,90,${lineAlpha})`, width: isCurBeat ? 2.5 : 1.8, dash: [6, 4], endMark: true });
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
        if (pv && a.flash) for (const p of pv.flash) mark(p, "rgba(220,235,255,.22)", "rgba(220,235,255,.7)", 1);
        else if (pv) for (const p of pv.blast) mark(p, "rgba(255,110,40,.25)", "rgba(255,110,40,.6)", 1);
        sc.lines.push({ pts: pv && pv.lean ? [at, pv.lean, pv.land] : [at, pv ? pv.land : a.aim], colour: a.flash ? "rgba(220,235,255,.9)" : "rgba(255,170,60,.9)", width: 2, dash: [3, 4], z: 30 });
        if (pv && pv.blocked) sc.badges.push({ pos: at, text: "✕ throw blocked", colour: "#ff5252", ink: "#fff", z: 52 });
        sc.badges.push({ pos: pv ? pv.land : a.aim, text: `${a.flash ? "✺" : "●"}${i + 1}`, colour: a.flash ? "#e3f2fd" : "#ffab40", ink: a.flash ? "#0d1b2a" : undefined, z: 8 });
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
      if (o && o.charge_walks) for (const c of o.charge_walks)
        sc.badges.push({ pos: c.wall, text: c.hull ? "✸ hull" : "✸", colour: c.hull ? "rgba(255,138,128,.45)" : "rgba(255,171,64,.45)", ink: "#1a0d00", z: 44 });
    } else if (["throw", "slow", "flash", "decoy"].includes(tool)) {
      const r = tool === "decoy" ? S.info.rules.decoy_range : S.info.rules.throw_range;
      for (const p of squaresWithin(at, r)) if (S.view.grid[p[1]][p[0]] !== "#") mark(p, "rgba(255,170,60,.06)", null);
    }
  }

  // hover: what the click would do
  const it = hoverIntent !== undefined ? hoverIntent : intentAt(S.hover);
  if (it && S.sel) {
    const at = atFor(S.sel, S.beat);
    if (it.kind === "move") {
      const dest = it.path[it.path.length - 1];
      sc.paths.push({ pts: [at, ...it.path], colour: "#ffffff", width: 3, dash: [6, 5], arrow: true });
      sc.ghosts.push({ pos: dest, colour: "#ffffff", alpha: 0.8 });
      if (it.iceAt >= 0) sc.badges.push({ pos: it.path[it.iceAt], text: "⚠ SLIDES", colour: "#4fc3f7", ink: "#051524", z: 55 });
      if (it.gait === "run" && it.path.length >= S.info.rules.run_threshold) {
        sc.badges.push({ pos: dest, text: "LOUD", colour: "#ffb74d", ink: "#1a1000", z: 54 });
      } else if (it.gait === "sneak" || it.gait === "crawl") {
        sc.badges.push({ pos: dest, text: "SILENT", colour: "#5fe0a0", ink: "#052014", z: 54 });
      }
    } else if (it.kind === "shoot" || it.kind === "watch" || it.kind === "bank") {
      const pv = it.pv;
      if (pv) {
        if (it.kind === "watch") for (const p of pv.squares) mark(p, "rgba(255,154,60,.28)", "rgba(255,154,60,.6)", 1);
        const pts = it.bounce ? [at, it.bounce, pv.end] : pv.lean ? [at, pv.lean, pv.end] : [at, pv.end];
        sc.lines.push({ pts, colour: it.kind === "watch" ? "#ffb066" : "#ff6b6b", width: 3, endMark: it.kind !== "watch" });
        if (it.kind === "watch") {
          sc.badges.push({ pos: pv.end, text: "◎ WATCH", colour: "#ff9a3c", ink: "#1a0d00", z: 58 });
        } else if (pv.stop) {
          const s = pv.stop;
          const pct = pv.chance != null ? `${Math.round(100 * pv.chance)}%` : "";
          const leanTag = pv.lean ? "LEAN · " : "";
          if (s.kind === "unit" && !s.ref.startsWith("g")) {
            sc.badges.push({ pos: pv.end, text: `⚠ ALLY (${ROLE_NAME[unitById(s.ref)?.role] || s.ref})`, colour: "#ff5252", ink: "#fff", z: 62 });
          } else if (s.kind === "unit") {
            const pin = pv.cover && !pv.pinned_down;
            const txt = pin ? `${leanTag}${pct || "HIT"} · PIN` : pv.cover ? `${leanTag}${pct || "HIT"} · WOUNDS (pinned)` : `${leanTag}${pct || "HIT"}`;
            sc.badges.push({ pos: pv.end, text: txt, colour: pin ? "#ffb74d" : "#ff6b6b", ink: pin ? "#1a1000" : "#fff", z: 62 });
          } else if (s.kind === "screen") {
            sc.badges.push({ pos: pv.end, text: "SCREENED", colour: "#78909c", ink: "#fff", z: 56 });
          } else if (s.kind === "window" || s.kind === "pipe" || s.kind === "canister") {
            sc.badges.push({ pos: pv.end, text: s.kind === "canister" ? "CANISTER" : `BREAKS ${s.kind.toUpperCase()}`, colour: "#4fc3f7", ink: "#051524", z: 56 });
          } else if (s.kind === "wall" && it.aim && !same(pv.end, it.aim)) {
            sc.badges.push({ pos: pv.end, text: "✕ BLOCKED", colour: "#ff5252", ink: "#fff", z: 56 });
          }
        }
      }
    } else if (it.kind === "charge") {
      const c = it.info;
      for (const p of c.blast) mark(p, c.hull ? "rgba(255,70,70,.32)" : "rgba(255,140,40,.32)", c.hull ? "rgba(255,90,90,.9)" : "rgba(255,140,40,.85)", 1.5);
      sc.objects.push({ kind: "charge", pos: it.wall, alpha: 0.85 });
      const beyond = [2 * it.wall[0] - at[0], 2 * it.wall[1] - at[1]];
      sc.paths.push({ pts: [at, it.wall, ...(c.hull ? [] : [beyond])], colour: c.hull ? "#ff6b6b" : "#ffab40", width: 3, dash: [4, 4], arrow: !c.hull });
      const det = chargeBlows(S.beat).idx;
      for (const v of it.hurt) sc.badges.push({ pos: det === null ? atFor(v, S.info.rules.beats) : crewPositionsAt(det)[v], text: det === null ? "move away next turn" : "⚠ in blast", colour: det === null ? "#ffcc80" : "#ff5252", ink: det === null ? "#1a1000" : "#fff", z: 52 });
    } else if (it.kind === "chargeWalk") {
      const c = it.info;
      for (const p of c.blast) mark(p, c.hull ? "rgba(255,70,70,.28)" : "rgba(255,140,40,.28)", c.hull ? "rgba(255,90,90,.85)" : "rgba(255,140,40,.8)", 1.5);
      sc.paths.push({ pts: [at, ...it.path], colour: "#ffffff", width: 3, dash: [6, 5], arrow: true });
      sc.ghosts.push({ pos: it.stand, colour: "#ffffff", text: `${S.beat + 1}`, alpha: 0.8 });
      sc.objects.push({ kind: "charge", pos: it.wall, alpha: 0.85 });
      sc.badges.push({ pos: it.wall, text: `✸${it.plant + 1} → ${chargeBlows(it.plant).text}`, colour: "#ffab40", ink: "#1a0d00", z: 64 });
      const det = chargeBlows(it.plant).idx;
      for (const v of it.hurt) {
        const pos = v === S.sel ? it.stand : det === null ? atFor(v, S.info.rules.beats) : crewPositionsAt(det)[v];
        sc.badges.push({ pos, text: det === null ? "move away next turn" : "⚠ in blast", colour: det === null ? "#ffcc80" : "#ff5252", ink: det === null ? "#1a1000" : "#fff", z: 52 });
      }
    } else if (["flash", "throw", "slow"].includes(it.kind) && it.pv && it.pv.blocked) {
      sc.badges.push({ pos: at, text: "✕ BLOCKED: no throw line", colour: "#ff5252", ink: "#fff", z: 58 });
    } else if (it.kind === "flash" && it.pv) {
      for (const p of it.pv.flash) mark(p, "rgba(220,235,255,.32)", "rgba(220,235,255,.85)", 1.5);
      sc.lines.push({ pts: it.pv.lean ? [at, it.pv.lean, it.pv.land] : [at, it.pv.land], colour: "#e3f2fd", width: 2.5, dash: [3, 4], z: 30 });
      const gHits = guardsInSight().filter((e) => it.pv.flash.some((b) => same(b, e.pos))).length;
      const cPos = crewPositionsAt(S.beat);
      const aHits = Object.values(cPos).filter((pos) => it.pv.flash.some((b) => same(b, pos))).length;
      const parts = [];
      if (aHits) parts.push(`⚠ ${aHits} ally stunned`);
      if (gHits) parts.push(`${gHits} guard${gHits > 1 ? "s" : ""} stunned`);
      sc.badges.push({
        pos: it.pv.land,
        text: parts.length ? `✺ ${parts.join(" · ")}` : "✺ flash",
        colour: aHits ? "#ff5252" : "#e3f2fd",
        ink: aHits ? "#fff" : "#0d1b2a",
        z: 58,
      });
    } else if ((it.kind === "throw" || it.kind === "slow") && it.pv) {
      for (const p of it.pv.blast) mark(p, "rgba(255,110,40,.35)", "rgba(255,110,40,.8)", 1.5);
      sc.lines.push({ pts: it.pv.lean ? [at, it.pv.lean, it.pv.land] : [at, it.pv.land], colour: "#ffab40", width: 2.5, dash: [3, 4], z: 30 });
      const gHits = guardsInSight().filter((e) => it.pv.blast.some((b) => same(b, e.pos))).length;
      const cPos = crewPositionsAt(S.beat);
      const aHits = Object.values(cPos).filter((pos) => it.pv.blast.some((b) => same(b, pos))).length;
      const parts = [];
      if (aHits) parts.push(`⚠ ${aHits} ally`);
      if (gHits) parts.push(`${gHits} guard${gHits > 1 ? "s" : ""}`);
      sc.badges.push({
        pos: it.pv.land,
        text: parts.length ? `● ${parts.join(" · ")}` : it.kind === "slow" ? "◐ slow blast" : "● blast",
        colour: aHits ? "#ff5252" : "#ffab40",
        ink: aHits ? "#fff" : "#1a0d00",
        z: 58,
      });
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

function hintFor(hoverIntent = undefined) {
  if (S.pb) {
    const b = S.pb.beats[S.pb.i];
    return `Turn ${S.pb.turn}, beat ${b.beat} of ${S.info.rules.beats}: everyone acts at once. Captions show what happened.`;
  }
  if (!S.view || S.view.outcome) return "";
  const it = hoverIntent !== undefined ? hoverIntent : intentAt(S.hover);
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
let mainRaf = 0;
function scheduleMainFrame() {
  if (!document.hidden && !mainRaf) mainRaf = requestAnimationFrame(frame);
}

function resize() {
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(innerWidth * dpr);
  canvas.height = Math.round(innerHeight * dpr);
  ctx2d.setTransform(dpr, 0, 0, dpr, 0, 0);
  if (cam) frameCamera();
}
function frameCamera() {
  cam.zoomTarget = null;
  FEEL.panTarget = null;
  const roomy = innerWidth > 900 && innerHeight > 560;
  let top = 64, bottom = 255;
  if (!roomy) {
    // phones and short screens: fit the map between the top bar and the dock as laid out
    top = Math.max(48, $("top").getBoundingClientRect().bottom + 8);
    bottom = Math.max(20, innerHeight - $("dock").getBoundingClientRect().top + 8);
  }
  const left = 20, right = 20;
  cam.frame(innerWidth - left - right, Math.max(120, innerHeight - top - bottom));
  cam.panX += left; cam.panY += top;
}
function centreOn(pos) {
  if (!cam || !pos) return;
  FEEL.coast = null;
  cam.zoomTarget = null;
  const [sx, sy] = cam.toScreen(pos[0], pos[1], 16);
  const tx = innerWidth / 2;
  const ty = (innerHeight - 190) / 2;
  FEEL.panTarget = [cam.panX + (tx - sx), cam.panY + (ty - sy)];
}
function zoomStep(factor) {
  if (!cam) return;
  FEEL.panTarget = null;
  const ax = innerWidth / 2;
  const ay = (innerHeight - 160) / 2;
  cam.zoomTarget = Math.max(0.4, Math.min(2.5, (cam.zoomTarget || cam.zoom) * factor));
  cam.zoomAnchor = [ax, ay];
}

function frame(now) {
  mainRaf = 0;
  if (document.hidden) return;
  scheduleMainFrame();
  const dt = Math.min(100, now - (FEEL.lastNow || now));
  FEEL.lastNow = now;
  const titleEl = $("title");
  if (!S.view || !cam || (space && space.isOpen()) || (titleEl && !titleEl.hidden)) return;
  feelCamera(dt, now);
  let sc, hoverIntent;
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
      return { ...u, role: u.role || (crew ? crew.role : null), label: u.side === "guard" ? u.id.replace(/^g/, "") : u.glyph };
    });
    sc.objects = f.objects;
    sc.lastKnown = f.view.last_known.filter((l) => !sc.units.some((u) => u.id === l.id));
    sc.fx = f.fx;
  } else {
    hoverIntent = S.view.outcome ? null : intentAt(S.hover);
    sc = planningScene(hoverIntent);
  }
  trauma.update(dt, now);
  cam.shakeX = trauma.x; cam.shakeY = trauma.y; cam.shakeRot = trauma.rot;
  // the hover cursor glides to the square under the pointer
  if (!S.hover) FEEL.hoverDraw = null;
  else if (!FEEL.hoverDraw || reducedMotion()) FEEL.hoverDraw = [...S.hover];
  else FEEL.hoverDraw = [approach(FEEL.hoverDraw[0], S.hover[0], 28, dt), approach(FEEL.hoverDraw[1], S.hover[1], 28, dt)];
  const hint = hintFor(hoverIntent);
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
  if (FEEL.panTarget) {
    const [tx, ty] = FEEL.panTarget;
    if (reducedMotion() || Math.hypot(tx - cam.panX, ty - cam.panY) < 0.8) {
      cam.panX = tx; cam.panY = ty; FEEL.panTarget = null;
    } else {
      cam.panX = approach(cam.panX, tx, 14, dt);
      cam.panY = approach(cam.panY, ty, 14, dt);
    }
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
    FEEL.panTarget = null;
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
  if (!$("menu-drawer").hidden || !$("log-drawer").hidden) closeDrawers();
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

// Touch: drag pans, pinch zooms, long press cancels (as a right-click does).
touchGestures(canvas, {
  enabled: () => !!cam,
  pan(dx, dy) {
    FEEL.coast = null;
    FEEL.panTarget = null;
    cam.panX += dx; cam.panY += dy;
  },
  zoom(f, x, y) {
    cam.zoomTarget = Math.max(0.4, Math.min(2.5, (cam.zoomTarget || cam.zoom) * f));
    cam.zoomAnchor = [x, y];
  },
  longPress: () => cancel(),
});

function closeDrawers() {
  $("menu-drawer").hidden = true;
  $("menu-btn").setAttribute("aria-expanded", "false");
  $("menu-btn").classList.remove("on");
  $("log-drawer").hidden = true;
  $("log-btn").setAttribute("aria-expanded", "false");
  $("log-btn").classList.remove("on");
}
function toggleMenuDrawer() {
  const open = $("menu-drawer").hidden;
  closeDrawers();
  if (open) {
    $("menu-drawer").hidden = false;
    $("menu-btn").setAttribute("aria-expanded", "true");
    $("menu-btn").classList.add("on");
  }
}
function toggleLogDrawer() {
  const open = $("log-drawer").hidden;
  closeDrawers();
  if (open) {
    $("log-drawer").hidden = false;
    $("log-btn").setAttribute("aria-expanded", "true");
    $("log-btn").classList.add("on");
    $("log-badge").hidden = true;
  }
}

function cancel() {
  if (!$("menu-drawer").hidden || !$("log-drawer").hidden) { closeDrawers(); return; }
  if (S.scrub > 0) { setScrub(0); return; }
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
  if (ev.target.closest("input, textarea, select, dialog[open]")) return;
  const mod = ev.ctrlKey || ev.metaKey || ev.altKey;
  const k = ev.key.toLowerCase();
  // Music works everywhere; on the campaign screen M toggles SFX, while in combat Shift+M toggles SFX so M selects Move.
  if (!mod && k === "p") return music.toggle();
  if (!mod && k === "m" && (space.isOpen() || ev.shiftKey)) return sfx.toggle();
  if (space.isOpen()) return;
  if (ev.key === "Shift") S.shift = true;
  if (!mod && k === "v") return voice.toggle();
  if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && k === "z") { ev.preventDefault(); return undoPlan(); }
  if (S.pb) {
    if (ev.key === " ") { ev.preventDefault(); togglePause(); }
    else if (ev.key === "ArrowLeft") prevBeat();
    else if (ev.key === "ArrowRight") stepBeat();
    else if (ev.key === "Enter") finishPlayback();
    return;
  }
  const crewKey = /^F([1-9])$/.exec(ev.key) || (ev.shiftKey && !mod && /^Digit([1-9])$/.exec(ev.code));
  if (crewKey) {
    // F1–F4 (or Shift+1–4) pick a crew member by roster position; plain digits pick a beat.
    ev.preventDefault();
    const u = S.view && !S.view.outcome && S.view.units[+crewKey[1] - 1];
    if (u) selectUnit(u.id);
    return;
  }
  if (!mod && k === "q") return rotate(-1);
  if (!mod && k === "a" && ev.shiftKey) return toggleArt();
  if (!mod && k === "e") return rotate(1);
  if (!mod && (k === "0" || ev.key === "Home") && cam) { ev.preventDefault(); return frameCamera(); }
  if (!mod && (ev.key === "+" || ev.key === "=")) return zoomStep(1.22);
  if (!mod && (ev.key === "-" || ev.key === "_")) return zoomStep(1 / 1.22);
  if (!mod && ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(ev.key) && cam) {
    ev.preventDefault();
    FEEL.coast = null;
    FEEL.panTarget = null;
    const step = 70;
    if (ev.key === "ArrowLeft") cam.panX += step;
    else if (ev.key === "ArrowRight") cam.panX -= step;
    else if (ev.key === "ArrowUp") cam.panY += step;
    else if (ev.key === "ArrowDown") cam.panY -= step;
    return;
  }
  if (!mod && k === "?") return $("help").showModal();
  if (!mod && k === "r") return replayLast();
  if (!S.view || S.view.outcome) return;
  if (!mod && ev.key === "[") { ev.preventDefault(); return stepScrub(-1); }
  if (!mod && ev.key === "]") { ev.preventDefault(); return stepScrub(1); }
  if (ev.key === " " && !mod && S.sel && S.plan[S.sel]) {
    ev.preventDefault();
    centreOn(atFor(S.sel, S.beat));
    return;
  }
  if (!mod && k === "z") return undoPlan();
  if (k === "escape") return cancel();
  if (k === "enter") return endTurn();
  if (k === "tab") {
    ev.preventDefault();
    const ids = livingUnits().map((u) => u.id).filter((id) => S.plan[id]);
    if (!ids.length) return;
    const i = ids.indexOf(S.sel);
    selectUnit(ids[(i + (ev.shiftKey ? ids.length - 1 : 1)) % ids.length]);
    return;
  }
  if (!mod && ["1", "2", "3", "4", "5", "6"].includes(k) && +k <= S.info.rules.beats && S.sel) {
    S.beat = +k - 1; S.tool = null; drawHud(); return;
  }
  if (mod) return;
  const t = TOOLS.find((x) => x[3].toLowerCase() === k);
  const u = S.sel && unitById(S.sel);
  if (t && u && toolAvailable(u, t[0])) setTool(t[0]);
});
window.addEventListener("keyup", (ev) => { if (ev.key === "Shift") S.shift = false; });
window.addEventListener("blur", () => { S.shift = false; });

// ---- turn flow --------------------------------------------------------------------------
// Skirmish loadouts (E1 to E3): the last one chosen, kept between visits.
const LOADOUT_KEY = "cold-orbit-skirmish-loadout";
function savedLoadout() {
  try { return JSON.parse(storage.get(LOADOUT_KEY) || "null"); } catch { return null; }
}
// Opens the loadout screen; resolves with the loadout to play, or null if the player backs out.
async function pickSkirmishLoadout() {
  const o = await callJson("loadout_options");
  const saved = savedLoadout() || [];
  const crew = o.crew.map((c) => {
    const s = saved.find((x) => x.id === c.id);
    const ok = s && o.weapons[s.weapon] && (s.item === null || o.items.includes(s.item));
    return { ...c, name: ROLE_NAME[c.role], ...(ok ? { weapon: s.weapon, item: s.item, kit: { ...c.kit, ...s.kit } } : {}) };
  });
  const out = await openLoadout({
    title: "Skirmish",
    subtitle: `Pick each crew member's weapon, escape item and kit (up to ${o.kit_capacity}; a breach charge takes ${o.kit_size.charges}).`,
    goLabel: "Start ▶",
    crew,
    defaults: Object.fromEntries(o.crew.map((c) => [c.id, { weapon: c.weapon, item: c.item, kit: c.kit }])),
    weapons: o.weapons,
    items: o.items,
    kitSize: o.kit_size,
    capacity: o.kit_capacity,
    stock: null,
  });
  if (out) storage.set(LOADOUT_KEY, JSON.stringify(out));
  return out;
}

// `pick`: show the loadout screen first (New game); otherwise replay the last loadout.
async function newGame({ pick = false } = {}) {
  let loadout = savedLoadout();
  if (pick) {
    const chosen = await pickSkirmishLoadout();
    if (!chosen && !S.info) loadout = savedLoadout(); // backing out before any game: start anyway
    else if (!chosen) return;
    else loadout = chosen;
  }
  S.busy = true;
  loading.show("Starting a game…");
  setStatus("Starting a game…");
  $("log").innerHTML = "";
  $("log-badge").hidden = true;
  Object.assign(S, { pb: null, lastPb: null, problems: [], opts: new Map(), previews: new Map(), reach: new Map(), tool: null, step: null });
  $("playback").hidden = true;
  const out = await callJson("start", $("map").value, Number($("seed").value) || 0, loadout ? JSON.stringify(loadout) : "");
  S.campaign = null;
  begin(out);
}

// Campaign missions start here too (system.js launches them with the roster).
function beginCampaignMission(out) {
  S.busy = true;
  $("log").innerHTML = "";
  $("log-badge").hidden = true;
  Object.assign(S, { pb: null, lastPb: null, problems: [], opts: new Map(), previews: new Map(), reach: new Map(), tool: null, step: null });
  $("playback").hidden = true;
  S.campaign = { title: out.title, crew: out.crew || {} };
  begin(out);
}

function campaignControls() {
  const on = !!S.campaign;
  $("skirmish-controls").hidden = on;
  $("withdraw").hidden = !on;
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
  S.doorAt = new Map(Object.entries(S.info.doors).map(([id, p]) => [key(p), id]));
  S.pipeAt = new Map(Object.entries(S.info.pipes || {}).map(([id, p]) => [key(p), id]));
  S.windowAt = new Map(Object.entries(S.info.windows || {}).map(([id, p]) => [key(p), id]));
  S.planVersion++;
  if (!S.view.env.objective_done && music.wanted === "extraction") music.setScene("mission");
  syncMissionMusic(S.view, "plan");
  cam = new Camera(S.info.width, S.info.height);
  frameCamera();
  emptyPlan();
  S.busy = false;
  loading.hide();
  setStatus(S.campaign ? `Campaign · ${S.campaign.title}` : `${S.info.name} · seed ${S.info.seed}`);
  selectUnit(livingUnits()[0].id);
  planChanged();
  coachStart();
  turnNotices();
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
function resumePlanningClock() {
  if (!S.pb && !feedback.isOpen() && !alpha.isOpen()) clockResume();
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) clockPause();
  else {
    resumePlanningClock();
    FEEL.lastNow = performance.now();
    scheduleMainFrame();
  }
});

async function endTurn() {
  if (S.busy || S.pb || S.view.outcome) return;
  const planned = Object.values(S.plan).some((sl) => sl.some((a) => a));
  if (!planned && !(await ask("No one has an action planned. End the turn anyway?", { yes: "End turn" }))) return;
  const idle = livingUnits().filter((u) => apLeft(u.id) > 0 && !u.stunned).map((u) => ROLE_NAME[u.role]);
  if (planned && idle.length && coach.once("unused")
    && !(await ask(`${idle.join(", ")} still ${idle.length === 1 ? "has" : "have"} actions to spend. Unused actions are lost at the end of the turn. End the turn anyway?`, { yes: "End turn", no: "Keep planning" }))) return;
  coach.hide();
  stopScrubPlay();
  S.scrub = 0;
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
    S.pb = { turn: out.turn, beats: out.beats, nextView: out.view, anims, i: 0, k: 0, paused: false, speed: +$("pb-speed").value, last: null, ended: false };
    S.lastPb = { turn: out.turn, beats: out.beats, nextView: out.view, anims, plan: S.plan };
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
  $("pb-label").textContent = `Turn ${pb.turn}`;
  const pills = $("pb-beats");
  pills.innerHTML = "";
  pb.beats.forEach((b, idx) => {
    const btn = document.createElement("button");
    btn.textContent = `B${b.beat}`;
    btn.title = `Jump to beat ${b.beat}`;
    btn.className = idx === pb.i ? "on" : idx < pb.i ? "done" : "";
    btn.onclick = () => {
      pb.i = idx; pb.k = 0; pb.ended = false; pb.last = null; pb.stopUntil = 0;
      lastBeatShown = -1;
      syncMissionMusic(pb.anims[pb.i].prev, "watch");
      drawPlayback();
    };
    pills.appendChild(btn);
  });
  $("pb-prev").disabled = pb.i <= 0;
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
function prevBeat() {
  const pb = S.pb;
  if (!pb || pb.i <= 0) return;
  pb.i--; pb.k = 0; pb.paused = true; pb.ended = false; pb.last = null; pb.stopUntil = 0;
  lastBeatShown = -1;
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
  S.view = pb.nextView || pb.beats[pb.beats.length - 1].view;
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
  if (!S.view.outcome) turnNotices(pb.beats);
}

// One-off tips (coach.js) for things that first happen in a turn just played, or that the
// crew can see now.
function turnNotices(beats = []) {
  const crew = new Set(S.view.units.map((u) => u.id));
  for (const b of beats) {
    for (const e of b.events) {
      if ((e.kind === "shot" || e.kind === "bank_shot") && e.data && e.data.dodged) coach.notice("dodge");
      if (e.kind === "wounded" && crew.has(e.target)) coach.notice("wounded");
      if (e.kind === "objective" && S.info.rules.extraction) coach.notice("objective");
    }
  }
  const env = S.view.env;
  if (env.defend) coach.notice("defend");
  if (guardsInSight().length) coach.notice("guard");
  if (Object.values(env.windows || {}).some((w) => w.state && w.state !== "broken")
    || Object.values(env.pipes || {}).some((p) => p.broken === false)) coach.notice("hazard");
  coach.flush();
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

$("pb-prev").onclick = prevBeat;
$("pb-pause").onclick = togglePause;
$("pb-step").onclick = stepBeat;
$("pb-replay").onclick = replayTurn;
$("pb-done").onclick = finishPlayback;
$("replay-last").onclick = replayLast;
$("pb-speed").onchange = () => { if (S.pb) S.pb.speed = +$("pb-speed").value; };
$("end").onclick = endTurn;
$("undo").onclick = undoPlan;
$("clear-unit").onclick = clearUnit;
$("clear").onclick = () => {
  if (!Object.values(S.plan).some((sl) => sl.some((a) => a))) return;
  pushUndo();
  emptyPlan(false);
  S.problems = []; S.tool = null;
  planChanged();
};
$("auto").onclick = async () => {
  S.busy = true; drawSide();
  setStatus("Thinking of a plan…");
  const p = await callJson("auto_plan");
  pushUndo();
  emptyPlan(false);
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
  onFeedback: () => feedback.open(),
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
// Set once a mission has ended. Until then a skirmish starts on Hollow Vault, the map built
// to teach (three guards); after it, on Repossession.
const PLAYED_KEY = "cold-orbit.played.v1";
const savedCampaign = () => storage.getJson(SAVE_KEY, null);
async function feedbackContext() {
  if (space.isOpen()) {
    const v = space.state.view || {};
    return { mode: "campaign", campaign_day: v.day, replay: null, campaign_save: savedCampaign() };
  }
  if (!S.view) {
    return { mode: "title", replay: null, campaign_save: savedCampaign() };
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
const alpha = initAlpha({
  onFeedback: () => feedback.open(),
  onOpen: () => { closeDrawers(); clockPause(); },
  onClose: resumePlanningClock,
});
const feedback = initFeedback({
  callJson,
  context: feedbackContext,
  onOpen: clockPause,
  onClose: resumePlanningClock,
  onAbout: () => alpha.open(),
});
$("sp-feedback").onclick = () => feedback.open();
$("top-fb-btn").onclick = () => { closeDrawers(); feedback.open(); };
$("t-feedback").onclick = () => feedback.open();

initGuide();
const coach = initCoach();
const coachStart = () => coach.start();
const coachEvent = (what) => coach.event(what);

$("withdraw").onclick = async () => {
  if (S.pb || S.busy) return;
  if (await ask("Withdraw now? Crew standing in the dock get away; anyone outside it is left behind and lost.", { yes: "Withdraw" })) returnToShip();
};
$("menu-btn").onclick = toggleMenuDrawer;
$("log-btn").onclick = toggleLogDrawer;
$("log-close").onclick = closeDrawers;
$("new").onclick = () => { closeDrawers(); newGame({ pick: true }).catch((e) => setStatus(String(e))); };
$("campaign-btn").onclick = () => { closeDrawers(); space.start().catch((e) => setStatus(String(e))); };
$("help-btn").onclick = () => { closeDrawers(); $("help").showModal(); $("help").scrollTop = 0; };
$("fb-btn").onclick = () => { closeDrawers(); feedback.open(); };
$("rot-l").onclick = () => rotate(-1);
$("rot-r").onclick = () => rotate(1);
$("fit-view").onclick = () => cam && frameCamera();
$("labels").onclick = () => { S.showLabels = !S.showLabels; drawTop(); };
$("art").onclick = toggleArt;
loadSprites().then(() => { if (S.view) drawTop(); });
$("coach-again").onclick = () => { $("help").close(); coach.reset(); };
window.addEventListener("resize", resize);

// ---- opening screen -----------------------------------------------------------------------
// The page opens here once the engine is loaded; the campaign is the main way in. The Saturn
// backdrop starts rendering at once, while the engine loads, and only animates while shown.
const vista = initVista($("vista"));
function showTitle() {
  const saved = space.hasSave();
  loading.hide();
  $("t-continue").hidden = !saved;
  $("t-saved").hidden = !saved;
  $("t-continue").classList.toggle("primary", saved);
  $("t-new").classList.toggle("primary", !saved);
  $("title").hidden = false;
  music.setScene("title");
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
// A new campaign opens with the prologue over the title's backdrop, then the ship (view her and
// give her a name), then the crew manifest. Back on the manifest returns to the ship; Back on
// the ship returns to the title.
const prologue = () => playIntro({ music, voiceOn: () => voice.on, vista });
async function newCampaign() {
  const defaults = await callJson("campaign_defaults");
  for (;;) {
    const ship = await christenShip(defaults.ship_name, SHIP_NAMES);
    if (!ship) { showTitle(); return; }
    defaults.ship_name = ship;
    const identity = await openManifest(defaults);
    if (identity) { await space.start(true, identity); return; }
  }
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
$("t-skirmish").onclick = () => leaveTitle(() => { music.setScene("mission"); return newGame({ pick: true }); });
$("t-help").onclick = () => $("space-help").showModal();
$("t-codex").onclick = () => openCodex();
loadScenes();
initDevice();

// ---- start --------------------------------------------------------------------------------
resize();
scheduleMainFrame();
ready.then((maps) => {
  const sel = $("map");
  for (const m of maps) sel.add(new Option(m.replace(/^data\//, "").replace(/\.toml$/, "").replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()), m));
  const first = storage.get(PLAYED_KEY) ? "repossession" : "hollow-vault";
  sel.value = maps.find((m) => m.includes(first)) || maps.find((m) => m.includes("repossession")) || maps[0];
  showTitle();
}).catch((e) => {
  const msg = "Could not start: " + (e && e.message ? e.message : e);
  setStatus(msg);
  loading.error(msg);
});

// for automated checks
window.__cold_orbit = { S, setScrub, get scenes() { return sceneState(); }, codex: openCodex, shipPreview: openShipPreview, vista, intro: playIntro, loading, alpha, feedback, sprites, voice, space, music, sfx, ambience, get cam() { return cam; }, feel: { trauma, bursts, state: FEEL } };
