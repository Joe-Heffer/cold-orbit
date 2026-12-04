"use strict";
// Perihelion browser front end. All rules run in Python (worker.js); this file only
// shows what the crew can see, builds plans and plays back the beats.

const $ = (id) => document.getElementById(id);
const key = (p) => `${p[0]},${p[1]}`;
const cheb = (a, b) => Math.max(Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1]));

// ---- worker bridge ------------------------------------------------------------------
const worker = new Worker("worker.js");
const pending = new Map();
let nextId = 1;
let workerReady;
const ready = new Promise((res, rej) => (workerReady = { res, rej }));

worker.onmessage = ({ data }) => {
  if (data.progress) setStatus(data.progress);
  else if (data.ready) workerReady.res(data.maps);
  else if (data.fatal) { setStatus("Could not start: " + data.fatal); workerReady.rej(data.fatal); }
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
let info = null;          // briefing, fixed for the mission
let view = null;          // what the crew sees now
let plan = {};            // uid -> [action|null, ...]
let sel = null;           // selected unit id
let beat = 0;             // selected beat index
let tool = null;          // active tool name
let step = null;          // targeting step data
let targets = new Map();  // "x,y" -> handler for the current tool
let optsCache = new Map();
let playback = null;      // {beats, i, turn}
let busy = false;
let problems = [];
let validateToken = 0;

const unitById = (uid) => view.units.find((u) => u.id === uid);
const livingUnits = () => view.units.filter((u) => u.status === "ok" || u.status === "wounded");

function emptyPlan() {
  plan = {};
  for (const u of livingUnits()) plan[u.id] = Array(info.rules.beats).fill(null);
}

function atFor(uid, idx) {
  let at = unitById(uid).pos;
  for (let i = 0; i < idx; i++) {
    const a = plan[uid][i];
    if (a && a.type === "Move") at = a.path[a.path.length - 1];
  }
  return at;
}

function apUsed(uid) {
  return plan[uid].filter((a) => a && a.type !== "Wait").length;
}

function describe(a) {
  if (!a) return "";
  const p = (q) => (q ? `(${q[0]},${q[1]})` : "");
  switch (a.type) {
    case "Move": return `Move to ${p(a.path[a.path.length - 1])}`;
    case "Shoot": return `Shoot ${p(a.aim)}`;
    case "Bank": return `Bank off ${p(a.bounce)} to ${p(a.aim)}`;
    case "Throw": return `${a.slow ? "Slow grenade" : "Grenade"} ${p(a.aim)}`;
    case "Interact": return `${a.feature.replace("power:", "power ")} ${a.value}`;
    case "Shove": return `Shove ${a.dirName || p(a.dir)}`;
    case "Listen": return "Listen";
    case "Tag": return `Tag ${a.target}`;
    case "PlantDecoy": return `Decoy ${p(a.aim)}`;
    case "UseItem": return `Use item ${a.aim ? p(a.aim) : ""}`;
    case "Command": return `Order ${a.ally}: beat ${a.from_beat}→${a.to_beat} if ${a.condition.replace(/_/g, " ")}${a.area ? " in " + a.area : ""}`;
    case "Wait": return "Wait";
  }
  return a.type;
}

// ---- board --------------------------------------------------------------------------
function buildBoard() {
  const b = $("board");
  b.innerHTML = "";
  b.style.gridTemplateColumns = `repeat(${info.width}, var(--cell))`;
  const avail = Math.min(window.innerWidth - 40, 760);
  b.style.setProperty("--cell", Math.max(16, Math.min(32, Math.floor(avail / info.width))) + "px");
  for (let y = 0; y < info.height; y++)
    for (let x = 0; x < info.width; x++) {
      const d = document.createElement("div");
      d.className = "c";
      d.dataset.x = x; d.dataset.y = y;
      b.appendChild(d);
    }
  b.onclick = (ev) => {
    const c = ev.target.closest(".c");
    if (!c) return;
    const k = `${c.dataset.x},${c.dataset.y}`;
    if (targets.has(k)) targets.get(k)();
    else {
      const u = view.units.find((u) => key(u.pos) === k && u.status !== "dead");
      if (u && !playback) selectUnit(u.id);
    }
  };
}

const TILE_CLASS = { "#": "wall", "+": "door", "'": "dooropen", W: "window", X: "broken", "=": "sealed", "~": "pipe", V: "console", P: "console", K: "console", C: "console", "%": "fog", ",": "dust", ":": "ice" };

function drawBoard() {
  const cells = $("board").children;
  const planned = new Map();   // "x,y" -> true for planned path squares
  const aims = new Set();
  if (!playback) {
    for (const uid of Object.keys(plan))
      for (const a of plan[uid]) {
        if (!a) continue;
        if (a.type === "Move") a.path.forEach((p) => planned.set(key(p), true));
        for (const f of ["aim", "bounce"]) if (a[f]) aims.add(key(a[f]));
      }
  }
  const byPos = new Map();
  const rank = (e) => (e.kind === "unit" && e.status !== "dead" ? 3 : e.kind === "unit" ? 2 : 1);
  for (const e of view.entities) {
    const k = key(e.pos);
    if (!byPos.has(k) || rank(e) >= rank(byPos.get(k))) byPos.set(k, e);
  }
  const lk = new Map(view.last_known.map((l) => [key(l.pos), l]));
  for (let y = 0; y < info.height; y++)
    for (let x = 0; x < info.width; x++) {
      const c = cells[y * info.width + x];
      const g = view.grid[y][x];
      const k = `${x},${y}`;
      let cls = "c " + (TILE_CLASS[g] || "");
      if (view.visible[y][x] === "0") cls += " unseen";
      else if (view.dark[y][x] === "1") cls += " dark";
      if (view.noise[y][x] === "1") cls += " noise";
      if (targets.has(k)) cls += " target";
      if (planned.has(k)) cls += " plan";
      if (aims.has(k)) cls += " aim";
      c.className = cls;
      const e = byPos.get(k);
      let inner = "";
      if (e) {
        if (e.kind === "unit") {
          const dead = e.status === "dead";
          const k2 = ["u", e.side === "guard" ? "guard" : "", e.status === "wounded" ? "wounded" : "", dead ? "dead" : "", sel === e.id ? "sel" : "", e.tagged ? "tag" : ""].join(" ");
          inner = `<span class="${k2}">${dead ? "x" : e.glyph}</span>`;
        } else inner = `<span class="m" style="color:inherit">${e.glyph}</span>`;
      } else if (lk.has(k)) inner = `<span class="m" title="last seen: ${lk.get(k).id}">?</span>`;
      else if (!"#.".includes(g)) inner = g === "'" ? "'" : g === "." ? "" : g;
      c.innerHTML = inner;
    }
}

// ---- side panel ---------------------------------------------------------------------
function drawEnv() {
  const e = view.env;
  const power = Object.entries(e.power).map(([c, on]) => `${c} ${on ? "on" : "OFF"}`).join(", ");
  const doors = Object.entries(e.doors).map(([d, v]) => `${d} ${v.open === null ? "?" : v.open ? "open" : "closed"}`).join(", ");
  $("env").innerHTML =
    `<div><b>Turn ${Math.min(view.turn, info.rules.max_turns)}</b> of ${info.rules.max_turns}` +
    ` · gravity ${e.gravity ? "on" : "<b>OFF</b>"} · power ${power || "none"}` +
    (e.objective_done ? " · <b>objective done</b>" : "") + `</div>` +
    `<div>Doors: ${doors}</div>` +
    `<div>Guards not known dead: ${view.enemy_roster.length}</div>`;
}

function drawUnits() {
  const el = $("units");
  el.innerHTML = "";
  for (const u of view.units) {
    const alive = u.status === "ok" || u.status === "wounded";
    const kit = [];
    if (u.grenades) kit.push(`grenades ${u.grenades}`);
    if (u.slow_grenades) kit.push(`slow ${u.slow_grenades}`);
    if (u.decoys) kit.push(`decoys ${u.decoys}`);
    if (u.item) kit.push(u.item.replace("_", " "));
    if (u.tether) kit.push(`tethered ${u.tether}`);
    const d = document.createElement("div");
    d.className = "unit" + (sel === u.id ? " sel" : "");
    const used = alive && plan[u.id] ? apUsed(u.id) : 0;
    d.innerHTML = `<div class="head"><span class="g">${u.glyph}</span><b>${u.id}</b> ${u.role}` +
      ` <span class="kit">${alive ? `${u.status} · AP ${used}/${u.ap} · (${u.pos[0]},${u.pos[1]})` : u.status}</span></div>` +
      (kit.length ? `<div class="kit">${kit.join(", ")}</div>` : "");
    d.querySelector(".head").onclick = () => alive && !playback && selectUnit(u.id);
    if (alive && plan[u.id] && !playback) {
      const slots = document.createElement("div");
      slots.className = "slots";
      plan[u.id].forEach((a, i) => {
        const s = document.createElement("div");
        s.className = "slot" + (sel === u.id && beat === i ? " cur" : "");
        s.innerHTML = `<span class="n">${i + 1}</span> ${a ? describe(a) : ""}` + (a ? `<span class="x" title="Clear">✕</span>` : "");
        s.onclick = (ev) => {
          if (ev.target.classList.contains("x")) { plan[u.id][i] = null; planChanged(); return; }
          selectUnit(u.id); beat = i; setTool(null); drawAll();
        };
        slots.appendChild(s);
      });
      d.appendChild(slots);
    }
    el.appendChild(d);
  }
}

function drawProblems() {
  $("problems").innerHTML = problems.length
    ? "<b>Problems</b><br>" + problems.map((p) => p.replace(/</g, "&lt;")).join("<br>")
    : "";
}

function appendLog(turn, beats) {
  const log = $("log");
  const h = document.createElement("div");
  h.className = "turn";
  h.textContent = `Turn ${turn}`;
  log.prepend(h);
  let anchor = h;
  for (const b of beats) {
    if (!b.events.length) continue;
    const bh = document.createElement("div");
    bh.className = "ev";
    bh.innerHTML = `<b>Beat ${b.beat}</b>` + b.events.map((e) => `<div>${e.text.replace(/</g, "&lt;")}</div>`).join("");
    anchor.after(bh);
    anchor = bh;
  }
  if (anchor === h) h.after(Object.assign(document.createElement("div"), { className: "ev", textContent: "Nothing you could see or hear." }));
}

// ---- toolbar and targeting ------------------------------------------------------------
const TOOLS = [
  ["Move", "move"], ["Shoot", "shoot"], ["Bank", "bank"], ["Grenade", "throw"], ["Slow grenade", "slow"],
  ["Interact", "interact"], ["Shove", "shove"], ["Listen", "listen"], ["Tag", "tag"], ["Decoy", "decoy"],
  ["Item", "item"], ["Command", "command"], ["Wait", "wait"],
];

function toolAvailable(u, t) {
  const ab = u.abilities;
  switch (t) {
    case "bank": return ab.includes("bank_shot");
    case "throw": return u.grenades > 0;
    case "slow": return u.slow_grenades > 0;
    case "listen": return ab.includes("listen");
    case "tag": return ab.includes("tag");
    case "decoy": return ab.includes("decoy") && u.decoys > 0;
    case "item": return !!u.item;
    case "command": return ab.includes("command");
    default: return true;
  }
}

function drawToolbar() {
  const el = $("toolbar");
  el.innerHTML = "";
  if (playback || !sel || view.outcome) return;
  const u = unitById(sel);
  if (!u || !(u.status === "ok" || u.status === "wounded")) return;
  const lab = document.createElement("span");
  lab.textContent = `${u.id}, beat`;
  el.appendChild(lab);
  for (let i = 0; i < info.rules.beats; i++) {
    const b = document.createElement("button");
    b.textContent = i + 1;
    b.className = beat === i ? "on" : "";
    b.onclick = () => { beat = i; setTool(null); drawAll(); };
    el.appendChild(b);
  }
  el.appendChild(Object.assign(document.createElement("span"), { className: "sep" }));
  for (const [label, name] of TOOLS) {
    if (!toolAvailable(u, name)) continue;
    const b = document.createElement("button");
    b.textContent = label;
    b.className = tool === name ? "on" : "";
    b.onclick = () => setTool(tool === name ? null : name);
    el.appendChild(b);
  }
}

function selectUnit(uid) {
  sel = uid;
  const free = plan[uid].findIndex((a) => !a);
  beat = free >= 0 ? free : 0;
  setTool(null);
}

async function getOpts() {
  const at = atFor(sel, beat);
  const k = `${sel}@${at}`;
  if (!optsCache.has(k)) optsCache.set(k, await callJson("options", sel, JSON.stringify(at)));
  return optsCache.get(k);
}

function place(action) {
  plan[sel][beat] = action;
  const nextFree = plan[sel].findIndex((a, i) => i > beat && !a);
  if (nextFree >= 0) beat = nextFree;
  planChanged();
  setTool(null);
}

function tilesWithin(at, range, filter) {
  const out = [];
  for (let y = 0; y < info.height; y++)
    for (let x = 0; x < info.width; x++) {
      const p = [x, y];
      if (cheb(at, p) <= range && (cheb(at, p) > 0) && (!filter || filter(p))) out.push(p);
    }
  return out;
}

function setTargets(list, fn, text, choices) {
  targets = new Map(list.map((p) => [key(p), () => fn(p)]));
  $("prompt").innerHTML = text || "";
  if (choices) $("prompt").append(choices);
}

function choiceRow(items) {
  const row = document.createElement("div");
  row.className = "choices";
  for (const [label, fn] of items) {
    const b = document.createElement("button");
    b.textContent = label;
    b.onclick = fn;
    row.appendChild(b);
  }
  return row;
}

async function setTool(name) {
  tool = name;
  targets = new Map();
  $("prompt").innerHTML = "";
  step = null;
  if (name && sel) {
    const u = unitById(sel);
    const at = atFor(sel, beat);
    const r = info.rules;
    switch (name) {
      case "move": {
        const o = await getOpts();
        setTargets(Object.keys(o.moves).map((k) => k.split(",").map(Number)),
          (p) => place({ type: "Move", path: o.moves[key(p)] }), `Click a square to move to (up to ${r.move_range} steps).`);
        break;
      }
      case "shoot":
        setTargets(tilesWithin(at, r.shot_range), (p) => place({ type: "Shoot", aim: p }), "Click a square to shoot at.");
        break;
      case "bank": {
        const o = await getOpts();
        setTargets(o.banks, (b) => {
          setTargets(tilesWithin(at, r.shot_range, (p) => key(p) !== key(b) && cheb(at, b) + cheb(b, p) <= r.shot_range),
            (p) => place({ type: "Bank", bounce: b, aim: p }), `Bounce square ${key(b)}. Click the square to aim at.`);
          drawBoard();
        }, "Click the wall square to bounce the shot off.");
        break;
      }
      case "throw": case "slow":
        setTargets(tilesWithin(at, r.throw_range), (p) => place({ type: "Throw", aim: p, slow: name === "slow" }),
          name === "slow" ? "Click a square for the slow grenade (it goes off a beat later)." : "Click a square to throw the grenade at.");
        break;
      case "decoy":
        setTargets(tilesWithin(at, r.decoy_range), (p) => place({ type: "PlantDecoy", aim: p }), "Click a square to plant the decoy.");
        break;
      case "interact": {
        const o = await getOpts();
        const items = o.interacts.map((i) => [`${i.feature.replace("power:", "power ")} ${i.value}`, () => place({ type: "Interact", feature: i.feature, value: i.value })]);
        $("prompt").innerHTML = items.length ? "Choose:" : "Nothing here to work. Move next to a door or console first (use an earlier beat).";
        $("prompt").append(choiceRow(items));
        break;
      }
      case "shove": {
        const o = await getOpts();
        $("prompt").innerHTML = "Shove towards:";
        $("prompt").append(choiceRow(Object.entries(o.dirs).map(([n, d]) => [n.toUpperCase(), () => place({ type: "Shove", dir: d, dirName: n })])));
        break;
      }
      case "listen": place({ type: "Listen" }); return;
      case "wait": place({ type: "Wait" }); return;
      case "tag": {
        const o = await getOpts();
        $("prompt").innerHTML = o.tags.length ? "Tag which guard?" : "No guard is in sight to tag.";
        $("prompt").append(choiceRow(o.tags.map((t) => [t, () => place({ type: "Tag", target: t })])));
        break;
      }
      case "item": {
        const item = u.item;
        if (item === "breach_seal") {
          const w = Object.values(info.windows).filter((p) => cheb(at, p) <= 1);
          setTargets(w, (p) => place({ type: "UseItem", aim: p }), "Click an adjacent window to seal.");
        } else if (item === "smoke") {
          setTargets(tilesWithin(at, r.throw_range), (p) => place({ type: "UseItem", aim: p }), "Click a square for the smoke.");
        } else if (item === "medical_foam") {
          const near = tilesWithin(at, 1).concat([at]);
          setTargets(near, (p) => place({ type: "UseItem", aim: key(p) === key(at) ? null : p }), "Click yourself or an adjacent ally.");
        } else place({ type: "UseItem", aim: null });
        break;
      }
      case "command": commandForm(u); break;
    }
  }
  drawToolbar();
  drawBoard();
}

function commandForm(u) {
  const form = document.createElement("div");
  form.className = "choices";
  const mk = (opts, val) => {
    const s = document.createElement("select");
    for (const [v, t] of opts) s.add(new Option(t, v));
    if (val !== undefined) s.value = val;
    return s;
  };
  const beats = [...Array(info.rules.beats)].map((_, i) => [i + 1, `beat ${i + 1}`]);
  const ally = mk(Object.keys(plan).filter((id) => id !== u.id).map((id) => [id, id]));
  const from = mk(beats, Math.min(info.rules.beats, beat + 2));
  const to = mk(beats, Math.min(info.rules.beats, beat + 3));
  const cond = mk(info.conditions.map((c) => [c, c.replace(/_/g, " ")]));
  const area = mk([["", "any area"], ...info.rooms.map((r) => [r, r])]);
  const go = document.createElement("button");
  go.textContent = "Set order";
  go.onclick = () => place({
    type: "Command", ally: ally.value, from_beat: +from.value, to_beat: +to.value, condition: cond.value,
    area: cond.value === "noise_in_area" && area.value ? area.value : null,
  });
  $("prompt").innerHTML = "Move an ally’s action from one beat to another when a condition holds:";
  form.append("Order", ally, "move their action from", from, "to", to, "if", cond, area, go);
  $("prompt").append(form);
}

// ---- plan checks ----------------------------------------------------------------------
async function planChanged() {
  drawAll();
  const token = ++validateToken;
  try {
    const errs = await callJson("validate", JSON.stringify(cleanPlan()));
    if (token === validateToken) { problems = errs; drawProblems(); }
  } catch (e) { setStatus(String(e)); }
}

function cleanPlan() {
  const out = {};
  for (const [uid, slots] of Object.entries(plan)) out[uid] = slots.map((a) => {
    if (!a) return null;
    const { dirName, ...rest } = a;
    return rest;
  });
  return out;
}

// ---- turn flow -------------------------------------------------------------------------
function drawAll() {
  drawEnv(); drawUnits(); drawProblems(); drawToolbar(); drawBoard();
  const over = !!view.outcome && !playback;
  $("end").disabled = busy || !!playback || over;
  $("auto").disabled = $("clear").disabled = busy || !!playback || over;
  $("banner").hidden = !over;
  if (over) {
    $("banner").className = view.outcome;
    $("banner").textContent = `${view.outcome === "crew_win" ? "Crew win" : "Guard win"}: ${view.outcome_reason}`;
  }
  $("download").hidden = !view.outcome || !!playback;
}

async function newGame() {
  busy = true;
  setStatus("Starting a game…");
  $("log").innerHTML = "";
  playback = null; problems = []; optsCache = new Map(); tool = null; targets = new Map();
  $("playback").hidden = true; $("prompt").innerHTML = "";
  const out = await callJson("start", $("map").value, Number($("seed").value) || 0);
  info = out.info; view = out.view;
  buildBoard();
  emptyPlan();
  sel = livingUnits()[0].id; beat = 0;
  busy = false;
  setStatus(`${info.name}, seed ${info.seed}`);
  drawAll();
}

async function endTurn() {
  busy = true; drawAll();
  setStatus("Resolving the turn…");
  try {
    const out = await callJson("resolve", JSON.stringify(cleanPlan()));
    if (out.error) { setStatus(out.error); busy = false; drawAll(); return; }
    appendLog(out.turn, out.beats);
    if (out.dropped && out.dropped.length) problems = out.dropped;
    playback = { beats: out.beats, i: 0 };
    optsCache = new Map();
    showBeat();
  } catch (e) { setStatus(String(e)); }
  busy = false;
}

function showBeat() {
  const b = playback.beats[playback.i];
  view = b.view;
  const n = playback.beats.length;
  $("playback").hidden = false;
  $("beat-label").textContent = `Beat ${b.beat} of ${info.rules.beats}` + (b.events.length ? ` · ${b.events.map((e) => e.text).join("; ")}` : " · nothing you could see or hear");
  $("prev").disabled = playback.i === 0;
  $("next").textContent = playback.i === n - 1 ? "Done ▶" : "▶";
  setStatus(`Turn resolving, beat ${playback.i + 1} of ${n}`);
  drawAll();
}

function finishPlayback() {
  playback = null;
  $("playback").hidden = true;
  emptyPlan();
  sel = livingUnits()[0] ? (livingUnits().find((u) => u.id === sel) || livingUnits()[0]).id : null;
  beat = 0;
  setStatus(view.outcome ? "Mission over" : `Turn ${view.turn}: plan your moves`);
  if (sel) selectUnit(sel); else drawAll();
  planChanged();
}

$("prev").onclick = () => { if (playback.i > 0) { playback.i--; showBeat(); } };
$("next").onclick = () => { if (playback.i < playback.beats.length - 1) { playback.i++; showBeat(); } else finishPlayback(); };
$("skip").onclick = () => { playback.i = playback.beats.length - 1; showBeat(); finishPlayback(); };
$("end").onclick = endTurn;
$("clear").onclick = () => { emptyPlan(); problems = []; setTool(null); drawAll(); };
$("auto").onclick = async () => {
  busy = true; drawAll();
  const p = await callJson("auto_plan");
  emptyPlan();
  for (const [uid, slots] of Object.entries(p)) if (plan[uid]) plan[uid] = slots.map((a) => a && (a.type === "Shove" ? { ...a } : a));
  busy = false;
  planChanged();
};
$("new").onclick = () => newGame().catch((e) => setStatus(String(e)));
$("help-btn").onclick = () => $("help").showModal();
$("download").onclick = async () => {
  const json = await call("replay_json");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([json], { type: "application/json" }));
  a.download = `perihelion-${info.name.toLowerCase()}-${info.seed}.json`;
  a.click();
};
window.addEventListener("resize", () => { if (info) { buildBoard(); drawBoard(); } });

ready.then((maps) => {
  const sel = $("map");
  for (const m of maps) sel.add(new Option(m.replace(/^data\//, "").replace(/\.toml$/, ""), m));
  sel.value = maps.find((m) => m.includes("repossession")) || maps[0];
  return newGame();
}).catch((e) => setStatus("Could not start: " + e));
