// Turns one resolved beat (the crew's view before and after, plus the events the crew
// saw) into an animation: units walk their paths, shots leave tracers, grenades fly and
// burst, and short captions say what happened where.

// When each phase plays, as a fraction of the beat.
const SLOT = {
  start: [0, 0.1], interact: [0, 0.12], move: [0.12, 0.5], shoot: [0.5, 0.64], shove: [0.64, 0.74],
  physics: [0.66, 0.8], detonate: [0.8, 0.88], environment: [0.86, 0.94], senses: [0.9, 0.98], mission: [0.95, 1],
};
export const BEAT_MS = 2300;
// Pacing: beat time runs GAP_RATE times faster where nothing is on screen; a caption holds
// full speed for TEXT_READ of a beat; a beat lasts at least MIN_BEAT; after the last thing in
// a beat, playback waits END_HOLD of a beat before the next beat (or planning).
const GAP_RATE = 5;
const TEXT_READ = 0.3;
const MIN_BEAT = 0.15;
export const END_HOLD = 0.08;

// Game feel (see feel.js): how hard each kind of impact shakes the screen (trauma, 0..1),
// and how long a hit freezes playback (hit-stop, real milliseconds).
const SHAKE = { shot: 0.18, watch: 0.24, hitGuard: 0.3, crewHurt: 0.45, killed: 0.55, blast: 0.8, ignite: 0.9, window: 0.5 };
const STOP_MS = { hit: 60, killed: 110 };
const FLASH = 0.04;     // beat fraction a hit unit flashes white
const KNOCK = 0.09;     // beat fraction of the knockback
const TOPPLE = 0.07;    // beat fraction a killed unit takes to fall

// Events that make a sound, as clip names (see sfx.js).
const CLIP_OF = {
  shot: "shot", bank_shot: "shot", overwatch_fired: "overwatch_burst",
  shot_missed: "shot_missed", aimed: "aimed", wounded: "wounded", detonated: "detonated",
  hit: "hit", killed: "killed", door_changed: "door_changed", door_jammed: "door_jammed",
  gravity_changed: "gravity_changed", power_changed: "power_changed", window_broken: "window_broken",
  vacuum: "vacuum", pipe_broken: "pipe_broken", ignited: "ignited", ice_slid: "ice_slid",
  collided: "collided", moved: "moved", spotted: "spotted", noise: "noise", heard: "noise",
  objective: "objective", mission_end: "mission_end", wall_breached: "detonated",
  stance_changed: "stance_changed", treated: "treated", thrown: "thrown", charge_planted: "charge_planted",
  flashed: "detonated",
};

import { hash01 } from "./feel.js";

const ease = (k) => (k < 0 ? 0 : k > 1 ? 1 : k * k * (3 - 2 * k));
const lerp = (a, b, k) => a + (b - a) * k;
const clamp01 = (k) => (k < 0 ? 0 : k > 1 ? 1 : k);

function slotOf(ev) {
  return SLOT[ev.phase] || [0.9, 1];
}

const NAME = { eng: "Engineer", gun: "Gunner", sco: "Scout", lea: "Leader" };
const who = (id) => NAME[id] || (id && id.startsWith("g") ? `Guard ${id.slice(1)}` : id);

// Caption for an event, or null. Colour key: bad for us red, good green, info amber/blue.
function caption(ev, crewIds, info) {
  const ours = (id) => crewIds.has(id);
  const d = ev.data || {};
  switch (ev.kind) {
    case "wounded": return { text: `${who(ev.target)} WOUNDED`, bg: ours(ev.target) ? "#c62828" : "#2e7d32" };
    case "killed": return { text: `${who(ev.target)} KILLED`, bg: ours(ev.target) ? "#8e0000" : "#1b5e20" };
    case "overwatch_set": return { text: "Overwatch", bg: "rgba(255,140,40,.85)", ink: "#1a0d00" };
    case "overwatch_fired": return { text: "Overwatch fires!", bg: "rgba(255,140,40,.9)", ink: "#1a0d00" };
    case "stunned": return { text: `${who(ev.target)} STUNNED`, bg: ours(ev.target) ? "#c62828" : "#1565c0" };
    case "aimed": return { text: "Aim", bg: "rgba(120,200,255,.85)", ink: "#001a26" };
    case "shot": case "bank_shot": return d.dodged ? { text: "Dodged: the guard moved", bg: "rgba(200,200,200,.85)", ink: "#111" } : null;
    case "shot_missed": return { text: `Shot misses ${who(ev.target)}`, bg: "rgba(200,200,200,.85)", ink: "#111" };
    case "door_changed": return { text: `${ev.target} ${d.state === "open" ? "opens" : "closes"}`, bg: "rgba(224,166,74,.9)", ink: "#1a1000" };
    case "door_jammed": return { text: `${ev.target} jams`, bg: "rgba(224,166,74,.9)", ink: "#1a1000" };
    case "window_broken": return { text: "Window breaks: air venting!", bg: "#b71c1c" };
    case "window_sealed": return { text: "Window sealed", bg: "#455a64" };
    case "charge_planted": return { text: "Breach charge set", bg: "rgba(255,170,60,.92)", ink: "#1a0d00" };
    case "wall_breached": return d.hull ? { text: "Hull breached: air venting!", bg: "#b71c1c" } : { text: "Wall blown open", bg: "#e65100" };
    case "pipe_broken": return { text: "Coolant bursts: fog and ice", bg: "#00838f" };
    case "dust_released": return { text: "Ice dust cloud", bg: "#8d6e63" };
    case "ignited": return { text: "Dust ignites!", bg: "#e65100" };
    case "suit_air": return { text: d.remaining > 0 ? `${who(ev.target)}: suit air ${d.remaining}` : `${who(ev.target)}: suit air dry!`, bg: "#37474f" };
    case "vacuum": return { text: `${who(ev.target)}: no air!`, bg: "#4a148c" };
    case "ejected": return { text: `${who(ev.target)} blown into space`, bg: "#311b92" };
    case "spotted": return d.side === "crew" ? { text: `Spotted ${who(ev.target)}`, bg: "rgba(229,72,77,.9)" } : null;
    case "blocked": return d.reason && d.reason !== "wall" ? { text: "Bump", bg: "rgba(60,60,70,.85)" } : null;
    case "helm_taken": return { text: `${who(ev.actor)} takes the helm!`, bg: "#b71c1c" };
    case "objective": return { text: info?.rules?.extraction ? "Drill started! Get to the dock" : "Drill started! Objective complete", bg: "#2e7d32" };
    case "loot_taken": return { text: `${who(ev.actor)} grabs the salvage: keep them alive!`, bg: "#f9a825", ink: "#201500" };
    case "cache_noticed": return { text: `${who(ev.actor)} notices the empty cache`, bg: "rgba(229,72,77,.9)" };
    case "transmitter_planted": return { text: "Transmitter planted", bg: "#8e24aa" };
    case "gravity_changed": return { text: `Gravity ${d.on ? "on" : "OFF"}`, bg: "#1565c0" };
    case "power_changed": return { text: `Power ${d.on ? "on" : "OFF"}`, bg: "#f9a825", ink: "#201500" };
    case "interact_failed": return { text: `Can't: ${d.reason || ""}`.slice(0, 40), bg: "rgba(90,40,40,.9)" };
    case "contested": return { text: "Contested: nothing changes", bg: "rgba(60,60,70,.9)" };
    case "command_fired": return { text: "Order triggered", bg: "#f9a825", ink: "#201500" };
    case "tagged": return { text: `Tagged ${who(ev.target)}`, bg: "#ad1457" };
    case "listened": return { text: "Listening", bg: "rgba(95,224,160,.85)", ink: "#002010" };
    case "decoy_placed": return { text: "Decoy", bg: "rgba(201,160,255,.9)", ink: "#150a25" };
    case "treated": return { text: "Treated", bg: "#2e7d32" };
    case "ice_slid": return { text: "Slides on ice", bg: "rgba(0,131,143,.85)" };
    case "collided": return { text: "Crash!", bg: "#6d4c41" };
    case "screened": return { text: "Low wall takes the shot", bg: "rgba(96,125,139,.9)" };
    case "stance_changed": return { text: { stand: "Stands", crouch: "Crouches", prone: "Goes prone" }[d.to] || "Stance", bg: "rgba(60,70,90,.85)" };
    case "smoke": return { text: "Smoke", bg: "rgba(120,120,120,.9)" };
    case "tethered": return { text: "Tethered", bg: "#455a64" };
    default: return null;
  }
}

// Voice barks (see voice.js): who says what, and when in the beat. Crew speak by role;
// guards alternate between two voices by number.
const ABILITY_KINDS = new Set([
  "gravity_changed", "power_changed", "thrown", "bank_shot", "listened", "tagged", "decoy_placed", "command_fired",
  "charge_planted",
]);

function buildBarks(events, prev) {
  const roleOf = new Map(prev.units.map((u) => [u.id, u.role]));
  const posOf = new Map(prev.entities.map((e) => [e.id, e.pos]));
  const byId = new Map(events.map((e) => [e.id, e]));
  const speaker = (id) => {
    if (!id) return null;
    if (roleOf.has(id)) return roleOf.get(id);
    const n = /^g(\d+)$/.exec(id);
    return n ? (Number(n[1]) % 2 ? "guard_a" : "guard_b") : null;
  };
  const isCrew = (id) => roleOf.has(id);
  // The crew member whose action led to this event, following caused_by links.
  const crewCause = (ev, depth = 0) => {
    if (!ev || depth > 5) return null;
    if (isCrew(ev.actor)) return ev.actor;
    for (const c of ev.caused_by || []) {
      const hit = crewCause(byId.get(c), depth + 1);
      if (hit) return hit;
    }
    return null;
  };
  const nearestCrew = (pos) => {
    let best = null, bd = Infinity;
    for (const u of prev.units) {
      if (u.status === "dead" || !u.pos || !pos) continue;
      const d = Math.abs(u.pos[0] - pos[0]) + Math.abs(u.pos[1] - pos[1]);
      if (d < bd) { bd = d; best = u.id; }
    }
    return best;
  };

  const out = [];
  const add = (id, cue, ev) => {
    const sp = speaker(id);
    if (sp) out.push({ t: Math.min(1, slotOf(ev)[0] + 0.05), speaker: sp, cue });
  };
  let guardShot = false;
  const called = new Set();
  for (const ev of events) {
    const d = ev.data || {};
    switch (ev.kind) {
      case "wounded": add(ev.target, "wounded", ev); break;
      case "killed":
        add(ev.target, "killed", ev);
        if (!isCrew(ev.target)) add(crewCause(ev), "kill", ev);
        break;
      case "spotted":
        // Only call out a guard who was not already in view at the start of the beat.
        if (d.side === "crew" && !posOf.has(ev.target) && !called.has(ev.target)) {
          called.add(ev.target);
          add(nearestCrew(ev.pos), "spotted", ev);
        }
        break;
      case "shot": case "overwatch_fired":
        if (!guardShot && ev.actor && !isCrew(ev.actor)) { guardShot = true; add(ev.actor, "spotted", ev); }
        break;
      case "heard": if (d.side === "guard") add("g1", "heard", ev); break;
      case "vacuum": if (ev.target && !isCrew(ev.target)) add(ev.target, "alarm", ev); break;
      case "objective": case "loot_taken": case "transmitter_planted": add(ev.actor, "objective", ev); break;
      case "door_changed": if (roleOf.get(ev.actor) === "engineer") add(ev.actor, "ability", ev); break;
      default: if (ABILITY_KINDS.has(ev.kind) && isCrew(ev.actor)) add(ev.actor, "ability", ev);
    }
  }
  return out.sort((x, y) => x.t - y.t);
}

export class BeatAnim {
  constructor(prev, beat, info) {
    this.prev = prev;
    this.next = beat.view;
    this.events = beat.events;
    this.info = info;
    const crewIds = new Set(prev.units.map((u) => u.id));
    this.crewIds = crewIds;
    const start = new Map(prev.entities.map((e) => [e.id, e]));
    const end = new Map(beat.view.entities.map((e) => [e.id, e]));
    this.tracks = new Map();     // id -> [{t0, t1, pts}]
    this.harmAt = new Map();     // id -> time of the first harm this beat
    this.tracers = [];
    this.blasts = [];
    this.rings = [];
    this.texts = [];
    this.throws = [];
    this.shakes = [];            // {t, amount, dir}: dir is a map direction or null
    this.breaches = [];          // walls blown this beat: they stand until the blast
    this.stops = [];             // {t, ms}: hit-stop moments
    this.sparks = [];            // {pos, t, colour, seed, n}
    this.knockDir = new Map();   // id -> map direction the hit pushes it
    this.killAt = new Map();     // id -> time it starts to fall

    const addTrack = (id, t0, t1, pts) => {
      if (!this.tracks.has(id)) this.tracks.set(id, []);
      this.tracks.get(id).push({ t0, t1, pts });
    };
    let textSlot = new Map();    // stagger captions on the same square
    const say = (pos, t, c) => {
      if (!c || !pos) return;
      const k = `${pos[0]},${pos[1]}`;
      const n = textSlot.get(k) || 0;
      textSlot.set(k, n + 1);
      this.texts.push({ pos, t: t + n * 0.06, ...c, lift: n });
    };

    // Sound cues: when in the beat each clip starts. Identical clips at the same moment
    // (several units walking at once) play once.
    this.cues = [];
    const cued = new Set();
    for (const ev of this.events) {
      const clip = CLIP_OF[ev.kind];
      if (!clip) continue;
      const t = slotOf(ev)[0];
      const key = `${clip}@${Math.round(t * 20)}`;
      if (cued.has(key)) continue;
      cued.add(key);
      this.cues.push({ t, clip });
    }

    this.barks = buildBarks(this.events, prev);

    // Musical triggers: causal combo chains, Scout listening, objective taken, and mid-beat
    // environmental shifts (vacuum, gravity, power) so the score reacts in sync with playback.
    const byId = new Map(this.events.map((e) => [e.id, e]));
    const chainDepth = (ev, seen = new Set()) => {
      if (!ev || !ev.caused_by || !ev.caused_by.length) return 0;
      let best = 0;
      for (const cid of ev.caused_by) {
        if (seen.has(cid)) continue;
        seen.add(cid);
        const parent = byId.get(cid);
        best = Math.max(best, parent ? 1 + chainDepth(parent, seen) : 1);
      }
      return best;
    };
    const COMBO_PAYOFF = new Set(["wounded", "killed", "ejected", "vacuum", "ignited", "collided", "vent_pulled"]);
    const ENV_PAYOFF = new Set(["ejected", "ignited", "vent_pulled", "ice_slid", "collided"]);
    this.combos = [];
    this.musicCues = [];
    let lastComboT = -1;
    for (const ev of this.events) {
      const t = slotOf(ev)[0];
      const depth = chainDepth(ev);
      const harmsCrew = ev.target && crewIds.has(ev.target) && ["wounded", "killed", "vacuum", "ejected"].includes(ev.kind);
      if (!harmsCrew && ((COMBO_PAYOFF.has(ev.kind) && depth >= 2) || (ENV_PAYOFF.has(ev.kind) && depth >= 1))) {
        if (t - lastComboT >= 0.25) {
          this.combos.push({ t, depth: Math.max(2, depth) });
          lastComboT = t;
        }
      }
      if (ev.kind === "listened") this.musicCues.push({ t, kind: "listen" });
      else if (ev.kind === "objective") this.musicCues.push({ t, kind: "extraction" });
      else if (ev.kind === "window_broken" || (ev.kind === "wall_breached" && ev.data?.hull)) this.musicCues.push({ t, kind: "vacuum" });
      else if (ev.kind === "gravity_changed") this.musicCues.push({ t, kind: "gravity", on: !!ev.data?.on });
      else if (ev.kind === "power_changed") this.musicCues.push({ t, kind: "power", on: !!ev.data?.on });
    }

    for (const ev of this.events) {
      const [a, b] = slotOf(ev);
      const d = ev.data || {};
      switch (ev.kind) {
        case "moved": {
          const pts = [];
          if (crewIds.has(ev.actor) && d.from) pts.push(d.from);
          pts.push(...(d.path || []));
          if (pts.length === 0) break;
          if (pts.length === 1) pts.unshift(start.get(ev.actor)?.pos || pts[0]);
          addTrack(ev.actor, a, b, pts);
          break;
        }
        case "drifted": case "vent_pulled": case "collided":
          if (ev.actor && d.from && ev.pos) addTrack(ev.actor, a, b, [d.from, ev.pos]);
          if (ev.kind === "vent_pulled") this.rings.push({ pos: ev.pos, t: a, colour: "rgba(180,120,255,A)" });
          break;
        case "shot": case "bank_shot":
          if (ev.pos && d.end) {
            const pts = d.bounce ? [ev.pos, d.bounce, d.end] : [d.lean || ev.pos, d.end];
            this.tracers.push({ pts, t: a + 0.02, colour: "shot" });
            const last = pts[pts.length - 2];
            this.shakes.push({ t: a + 0.03, amount: SHAKE.shot, dir: [d.end[0] - last[0], d.end[1] - last[1]] });
            this.addSparks(ev, d.end, a + 0.02 + 0.1);
          }
          // S2: the guard walked off the aimed square on this beat, so the shot found nobody
          if (d.dodged && d.aim) say(d.aim, a + 0.06, caption(ev, crewIds, this.info));
          break;
        case "overwatch_fired":
          if (d.from && d.end) {
            this.tracers.push({ pts: [d.from, d.end], t: 0.42, colour: "watch" });
            this.shakes.push({ t: 0.43, amount: SHAKE.watch, dir: [d.end[0] - d.from[0], d.end[1] - d.from[1]] });
            this.addSparks(ev, d.end, 0.52);
          }
          say(d.from, 0.4, caption(ev, crewIds, this.info));
          break;
        case "thrown":
          if (ev.pos && d.aim) this.throws.push({ from: ev.pos, to: d.aim, t0: SLOT.physics[0], t1: SLOT.physics[1], id: ev.actor });
          break;
        case "landed":
          for (const th of this.throws) if (th.to && ev.pos) th.to = ev.pos;
          break;
        case "detonated": {
          const r = this.info.rules.blast_radius ?? 1;
          const sq = [];
          for (let dy = -r; dy <= r; dy++) for (let dx = -r; dx <= r; dx++) sq.push([ev.pos[0] + dx, ev.pos[1] + dy]);
          this.blasts.push({ pos: ev.pos, squares: sq.filter((p) => this.inside(p)), t: a, seed: this.seedOf(ev), r });
          this.shakes.push({ t: a, amount: SHAKE.blast, dir: null });
          break;
        }
        case "flashed": {
          // F2: a white flash over the squares it reaches, no debris.
          const r = this.info.rules.flash_radius ?? 2;
          const sq = [];
          for (let dy = -r; dy <= r; dy++) for (let dx = -r; dx <= r; dx++) sq.push([ev.pos[0] + dx, ev.pos[1] + dy]);
          this.blasts.push({ pos: ev.pos, squares: sq.filter((p) => this.inside(p)), t: a, flash: true, seed: this.seedOf(ev), r });
          this.shakes.push({ t: a, amount: SHAKE.shot, dir: null });
          break;
        }
        case "stunned":
          say(ev.pos, a + 0.04, caption(ev, crewIds, this.info));
          break;
        case "wall_breached": {
          // X4: the wall goes first, then the blast covers both sides of it.
          const r = this.info.rules.blast_radius ?? 1;
          const sq = [];
          for (let dy = -r; dy <= r; dy++) for (let dx = -r; dx <= r; dx++) sq.push([ev.pos[0] + dx, ev.pos[1] + dy]);
          this.blasts.push({ pos: ev.pos, squares: sq.filter((p) => this.inside(p)), t: a, debris: true, seed: this.seedOf(ev), r });
          this.breaches.push({ pos: ev.pos, t: a });
          this.shakes.push({ t: a, amount: SHAKE.blast, dir: null });
          say(ev.pos, a + 0.02, caption(ev, crewIds, this.info));
          break;
        }
        case "ignited":
          if (ev.pos) {
            const sq = [];
            for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) sq.push([ev.pos[0] + dx, ev.pos[1] + dy]);
            this.blasts.push({ pos: ev.pos, squares: sq.filter((p) => this.inside(p)), t: a, seed: this.seedOf(ev), r: 2 });
            this.shakes.push({ t: a, amount: SHAKE.ignite, dir: null });
          }
          say(ev.pos, a, caption(ev, crewIds, this.info));
          break;
        case "hit": {
          if (ev.target && !this.harmAt.has(ev.target)) this.harmAt.set(ev.target, ev.phase === "move" ? 0.44 : a + 0.06);
          const cause = this.events.find((c) => (ev.caused_by || []).includes(c.id) && ["shot", "bank_shot", "overwatch_fired"].includes(c.kind));
          if (ev.target && cause && !this.knockDir.has(ev.target)) {
            const from = cause.data?.bounce || cause.data?.from || cause.pos;
            const to = end.get(ev.target)?.pos || ev.pos;
            if (from && to) this.knockDir.set(ev.target, [to[0] - from[0], to[1] - from[1]]);
          }
          if (ev.target) {
            this.stops.push({ t: this.harmAt.get(ev.target), ms: STOP_MS.hit });
            if (!crewIds.has(ev.target)) this.shakes.push({ t: this.harmAt.get(ev.target), amount: SHAKE.hitGuard, dir: this.knockDir.get(ev.target) || null });
          }
          if (cause && crewIds.has(cause.actor) && crewIds.has(ev.target)) {
            say(end.get(ev.target)?.pos || ev.pos, this.harmAt.get(ev.target) - 0.03, { text: `Friendly fire from ${who(cause.actor)}!`, bg: "#ff6d00", ink: "#1a0a00" });
          } else if (!this.events.some((c) => (ev.caused_by || []).includes(c.id)) && crewIds.has(ev.target)) {
            say(end.get(ev.target)?.pos || ev.pos, this.harmAt.get(ev.target) - 0.03, { text: "Hit from out of sight!", bg: "#6a1b9a" });
          }
          break;
        }
        case "wounded": case "killed": {
          const t = this.harmAt.get(ev.target) ?? a;
          const pos = end.get(ev.target)?.pos || ev.pos;
          say(pos, t, caption(ev, crewIds, this.info));
          if (crewIds.has(ev.target)) this.shakes.push({ t, amount: SHAKE.crewHurt, dir: this.knockDir.get(ev.target) || null });
          if (ev.kind === "killed") {
            this.shakes.push({ t, amount: SHAKE.killed, dir: null });
            this.stops.push({ t, ms: STOP_MS.killed });
            this.killAt.set(ev.target, t);
          }
          if (!this.harmAt.has(ev.target)) this.harmAt.set(ev.target, t);
          break;
        }
        case "heard": {
          const ar = d.area;
          if (ar) {
            const c = [(ar[0] + ar[2]) / 2, (ar[1] + ar[3]) / 2];
            this.rings.push({ pos: c, t: a, colour: "rgba(255,190,70,A)" });
            say(c, a, { text: `Heard ${d.noise}`, bg: "rgba(255,190,70,.9)", ink: "#2a1800" });
          }
          break;
        }
        case "window_broken":
          this.shakes.push({ t: a, amount: SHAKE.window, dir: null });
          say(ev.pos, a, caption(ev, crewIds, this.info));
          break;
        default:
          if (ev.kind === "spotted" && ev.pos) say(ev.pos, SLOT.senses[0], caption(ev, crewIds, this.info));
          else if (ev.pos) say(ev.pos, a, caption(ev, crewIds, this.info));
          else if (ev.kind === "gravity_changed" || ev.kind === "power_changed" || ev.kind === "objective") {
            const u = prev.units.find((x) => x.status !== "dead");
            say(u ? u.pos : [0, 0], a, caption(ev, crewIds, this.info));
          }
      }
    }
    // guards that walked out of sight: fade them out where they were
    this.leaving = [...start.values()].filter((e) => e.kind === "unit" && !end.has(e.id) && !crewIds.has(e.id));
    this.start = start;
    this.end = end;
    this.findActive();
  }

  // The stretches of the beat where something is on screen (a unit walking, a tracer, a
  // blast, a caption being read). Playback runs quickly through the gaps between them and
  // ends the beat once the last one is over, so a quiet beat does not sit still.
  findActive() {
    const spans = [];
    const add = (a, b) => spans.push([a, b]);
    for (const tr of this.tracks.values()) for (const s of tr) add(s.t0, s.t1);
    for (const t of this.tracers) add(t.t, t.t + 0.22);
    for (const b of this.blasts) add(b.t, b.t + 0.3);
    for (const r of this.rings) add(r.t, r.t + 0.18);
    for (const s of this.sparks) add(s.t, s.t + 0.07);
    for (const th of this.throws) add(th.t0, th.t1);
    for (const tx of this.texts) add(tx.t, tx.t + TEXT_READ);
    for (const t of this.killAt.values()) add(t, t + TOPPLE);
    for (const t of this.harmAt.values()) add(t, t + KNOCK);
    for (const c of [...this.cues, ...this.barks]) add(c.t, c.t + 0.05);
    if (this.leaving.length) add(0.45, 0.55);
    if ([...this.end.keys()].some((id) => !this.start.has(id) && !this.crewIds.has(id))) add(SLOT.senses[0], SLOT.senses[0] + 0.08);
    spans.sort((x, y) => x[0] - y[0]);
    this.active = spans;
    this.done = Math.min(1, Math.max(MIN_BEAT, ...spans.map((s) => s[1])));
  }

  // How fast beat time runs at k: full speed while something is happening, faster between.
  rate(k) {
    return this.active.some(([a, b]) => k >= a && k < b) ? 1 : GAP_RATE;
  }

  // A stable number per event, so particle sprays look the same on every replay.
  seedOf(ev) {
    let h = 2166136261;
    for (const c of String(ev.id ?? `${ev.kind}${ev.pos}`)) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
    return h >>> 0;
  }

  // Sparks where a shot stops: red when it hits a unit, orange off walls and objects.
  addSparks(ev, pos, t) {
    const hitUnit = this.events.some((h) => h.kind === "hit" && (h.caused_by || []).includes(ev.id));
    this.sparks.push({ pos, t, seed: this.seedOf(ev), colour: hitUnit ? "255,70,60" : "255,190,90", n: hitUnit ? 10 : 7 });
  }

  inside([x, y]) {
    return x >= 0 && y >= 0 && x < this.info.width && y < this.info.height;
  }

  // Position of an entity at time k (0..1).
  posAt(id, k) {
    const tr = this.tracks.get(id);
    const s = this.start.get(id), e = this.end.get(id);
    let p = s ? s.pos : e ? e.pos : null;
    if (!tr) return { pos: k < 0.5 && s ? s.pos : e ? e.pos : p, moving: false };
    let moving = false;
    for (const seg of tr) {
      if (k < seg.t0) { if (seg === tr[0] && !s) p = seg.pts[0]; break; }
      const raw = clamp01((k - seg.t0) / (seg.t1 - seg.t0));
      if (raw < 1 && raw > 0) moving = true;
      // ease in and out of each move so units start and stop with weight
      const f = ease(raw);
      const n = seg.pts.length - 1;
      const x = f * n;
      const i = Math.min(n - 1, Math.floor(x));
      const fr = n === 0 ? 0 : x - i;
      const A = seg.pts[i], B = seg.pts[Math.min(n, i + 1)];
      p = [lerp(A[0], B[0], fr), lerp(A[1], B[1], fr)];
    }
    // a unit stopped short (shot on overwatch, bumped): settle where the view says it ended
    if (k >= tr[tr.length - 1].t1 && e) p = e.pos;
    return { pos: p, moving };
  }

  // The scene parts that change during the beat.
  frame(k) {
    let view = k < SLOT.interact[1] ? this.prev : this.next;
    const standing = this.breaches.filter((b) => k < b.t);
    if (view === this.next && standing.length) {
      // walls blown this beat still stand until their charge goes off
      const grid = view.grid.map((row) => row.split(""));
      for (const b of standing) grid[b.pos[1]][b.pos[0]] = "#";
      view = { ...view, grid: grid.map((row) => row.join("")) };
    }
    const units = [];
    const objects = [];
    const ids = new Set([...this.start.keys(), ...this.end.keys()]);
    for (const id of ids) {
      const s = this.start.get(id), e = this.end.get(id);
      const base = e || s;
      const { pos, moving } = this.posAt(id, k);
      if (!pos) continue;
      let alpha = 1;
      if (!s && e && !this.crewIds.has(id)) {
        const tr = this.tracks.get(id);
        const t0 = tr ? tr[0].t0 : SLOT.senses[0];
        alpha = clamp01((k - t0) / 0.08);
      }
      if (base.kind === "charge") {
        // planted in phase 1; it stays on the wall until its own blast
        const b = this.breaches.find((x) => x.pos[0] === base.pos[0] && x.pos[1] === base.pos[1]);
        alpha = !s ? clamp01((k - 0.04) / 0.05) : e ? 1 : k < (b ? b.t : SLOT.detonate[0]) ? 1 : 0;
      } else if (s && !e) alpha = 1 - clamp01((k - 0.45) / 0.1);
      if (alpha <= 0) continue;
      const harm = this.harmAt.get(id);
      let status = harm !== undefined && k < harm ? (s ? s.status : base.status) : base.status;
      let p = pos;
      const extra = {};
      if (harm !== undefined && k >= harm) {
        const since = k - harm;
        if (since < FLASH) extra.flash = 1 - since / FLASH;
        const dir = this.knockDir.get(id);
        if (dir && since < KNOCK) {
          const len = Math.hypot(dir[0], dir[1]) || 1;
          const amt = 0.16 * Math.sin(Math.PI * Math.min(1, since / KNOCK)) * (1 - since / KNOCK * 0.5);
          p = [pos[0] + dir[0] / len * amt, pos[1] + dir[1] / len * amt];
        }
      }
      const kill = this.killAt.get(id);
      if (kill !== undefined && k >= kill && k < kill + TOPPLE) {
        status = s && s.status !== "dead" ? s.status : "ok";
        extra.topple = (k - kill) / TOPPLE;
      }
      if (moving) {
        const a0 = this.posAt(id, Math.max(0, k - 0.01)).pos, a1 = this.posAt(id, Math.min(1, k + 0.01)).pos;
        if (a0 && a1) extra.vel = [a1[0] - a0[0], a1[1] - a0[1]];
      }
      const item = { ...base, pos: p, alpha, moving, status, ...extra };
      (base.kind === "unit" ? units : objects).push(item);
    }
    for (const th of this.throws) {
      const f = (k - th.t0) / (th.t1 - th.t0);
      if (f <= 0 || f >= 1) continue;
      objects.push({ kind: "grenade", pos: [lerp(th.from[0], th.to[0], f), lerp(th.from[1], th.to[1], f)], lift: 40 * Math.sin(Math.PI * f) });
    }
    const fx = { tracers: [], blasts: [], rings: [], texts: [], particles: [] };
    for (const tr of this.tracers) {
      const f = (k - tr.t) / 0.1;
      if (f < 0 || f > 2.2) continue;
      // one tracer per leg so bank shots bend at the wall
      for (let i = 0; i < tr.pts.length - 1; i++) {
        const seg = clamp01(f * (tr.pts.length - 1) - i);
        if (seg <= 0) continue;
        fx.tracers.push({ from: tr.pts[i], to: tr.pts[i + 1], progress: ease(seg), a: f < 1 ? 1 : 1 - (f - 1) / 1.2, colour: tr.colour });
      }
    }
    for (const b of this.blasts) {
      const f = (k - b.t) / 0.12;
      if (f < 0 || f > 1.6) continue;
      fx.blasts.push({ ...b, k: clamp01(f), a: f < 1 ? 1 : 1 - (f - 1) / 0.6 });
    }
    // debris from blasts: thrown up and out, falling back under gravity
    for (const b of this.blasts) {
      if (b.flash) continue;
      const f = (k - b.t) / 0.3;
      if (f < 0 || f > 1) continue;
      for (let i = 0; i < 14; i++) {
        const ang = hash01(b.seed + i * 7) * Math.PI * 2;
        const sp = (0.5 + hash01(b.seed + i * 13) * 0.9) * (b.r + 0.5);
        const up = 30 + hash01(b.seed + i * 29) * 50;
        const d = 1 - (1 - f) * (1 - f);
        fx.particles.push({
          pos: [b.pos[0] + Math.cos(ang) * sp * d, b.pos[1] + Math.sin(ang) * sp * d],
          z: Math.max(0, 14 + up * 4 * f * (1 - f) - 20 * f),
          size: 2 + hash01(b.seed + i * 3) * 2.5, colour: i % 3 ? "255,170,70" : "90,90,100", a: 1 - f * f, streak: null,
        });
      }
    }
    // sparks where shots stop: short bright streaks flying back from the impact
    for (const sk of this.sparks) {
      const f = (k - sk.t) / 0.07;
      if (f < 0 || f > 1) continue;
      for (let i = 0; i < sk.n; i++) {
        const ang = hash01(sk.seed + i * 11) * Math.PI * 2;
        const sp = 0.15 + hash01(sk.seed + i * 17) * 0.35;
        const d = 1 - (1 - f) * (1 - f);
        const pos = [sk.pos[0] + Math.cos(ang) * sp * d, sk.pos[1] + Math.sin(ang) * sp * d];
        const tail = [sk.pos[0] + Math.cos(ang) * sp * d * 0.55, sk.pos[1] + Math.sin(ang) * sp * d * 0.55];
        fx.particles.push({ pos, z: 22 + (hash01(sk.seed + i * 5) - 0.3) * 24 * f, size: 1.6, colour: sk.colour, a: 1 - f, streak: tail });
      }
    }
    for (const r of this.rings) {
      const f = (k - r.t) / 0.18;
      if (f < 0 || f > 1) continue;
      fx.rings.push({ ...r, k: f, a: 1 - f });
    }
    for (const tx of this.texts) {
      const f = (k - tx.t) / 0.5;
      if (f < 0) continue;
      const a = f < 0.75 ? 1 : 1 - (Math.min(f, 1.25) - 0.75) / 0.5;
      fx.texts.push({ pos: tx.pos, text: tx.text, bg: tx.bg, ink: tx.ink, k: Math.min(f, 1) + tx.lift * 0.6, a: k >= 0.999 ? 0.85 : a, pop: clamp01(f / 0.12) });
    }
    return { view, units, objects, fx };
  }
}
