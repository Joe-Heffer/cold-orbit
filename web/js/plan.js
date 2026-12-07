// Tactical planning metadata and pure plan-projection helpers (positions, stances, bumps, charges).

import { cheb, same } from "./util.js";

export const ROLE_NAME = { engineer: "Engineer", gunner: "Gunner", scout: "Scout", leader: "Leader" };
export const ROLE_ABOUT = {
  engineer: "Works gravity, power and door consoles adjacent or in sight; blows holes in walls",
  gunner: "Bank shots off walls, slow grenades",
  scout: "Listen, tag guards, plant decoys",
  leader: "Heist cues (paired crew combos), flashbangs and conditional orders",
};

export const GAIT_STANCE = { run: "stand", sneak: "crouch", crawl: "prone" };
export const STANCE_NAME = { stand: "standing", crouch: "crouching", prone: "prone" };
export const ITEM_NAME = {
  smoke: "Smoke",
  breach_seal: "Breach seal",
  medical_foam: "Med foam",
  tether: "Tether",
};

export const ACTION_INFO = {
  Move: { ic: "➜", name: "Move" }, Shoot: { ic: "⌖", name: "Shoot" }, Aim: { ic: "⊕", name: "Aim" }, Overwatch: { ic: "◎", name: "Overwatch" },
  Bank: { ic: "↯", name: "Bank shot" }, Throw: { ic: "●", name: "Grenade" }, Interact: { ic: "⚙", name: "Use" },
  Shove: { ic: "✋", name: "Shove" }, Listen: { ic: "◉", name: "Listen" }, Tag: { ic: "⌑", name: "Tag" },
  PlantDecoy: { ic: "◈", name: "Decoy" }, PlantCharge: { ic: "✸", name: "Breach charge" }, UseItem: { ic: "✚", name: "Item" }, Command: { ic: "★", name: "Order" },
  SyncOrder: { ic: "✦", name: "Cue" },
  Wait: { ic: "…", name: "Wait" }, Stance: { ic: "▾", name: "Stance" },
};

export const TOOLS = [
  ["move", "Move", "➜", "M", "Run up to 3 squares (loud), sneak 2 crouched or crawl 1 prone (silent)."],
  ["stance", "Stance", "▾", "K", "Stand, crouch or go prone on the spot. Crouched or prone behind a low wall, crate or console, you are hidden from that side and can shoot over it."],
  ["shoot", "Shoot", "⌖", "F", "Fire at a square. Lean round doorways and corners from beside a wall; flank uncovered guards for better odds and lethal hits."],
  ["aim", "Aim", "⊕", "A", "Steady your next shot this turn: better odds. Lost if you move first."],
  ["watch", "Overwatch", "◎", "O", "Cover a line for one beat: shoot the first guard that walks into it."],
  ["bank", "Bank shot", "↯", "B", "Ricochet a shot off a wall (gunner)."],
  ["throw", "Grenade", "●", "G", "Blast everything around where it lands."],
  ["slow", "Slow gren.", "◐", "H", "Slow grenade: goes off a beat later (gunner)."],
  ["flash", "Flashbang", "✺", "J", "Stun everyone in sight of where it lands for 2 beats: they can’t act, see or keep cover. Stand round the door jamb, not in the doorway (leader)."],
  ["interact", "Use", "⚙", "I", "Doors, consoles and the drill, from the next square."],
  ["shove", "Shove", "✋", "X", "Push a crate or unit next to you."],
  ["listen", "Listen", "◉", "L", "Hear further and more precisely this beat (scout)."],
  ["tag", "Tag", "⌑", "T", "Mark a guard in sight; you see it for 2 turns (scout)."],
  ["decoy", "Decoy", "◈", "D", "Fake noise to pull guards away (scout)."],
  ["charge", "Breach", "✸", "N", "Breach charge: stick it on a wall straight next to you. It blows on the next beat: a gap into the next room, or a hull breach that vents the room (engineer)."],
  ["item", "Item", "✚", "U", "Use the escape item."],
  ["command", "Cue / Order", "★", "C", "Call a paired heist cue (Breach & Clear, Pin & Flank, Mark & Bank) or set a conditional trigger (leader)."],
  ["wait", "Wait", "…", "W", "Do nothing on this beat (free)."],
];

export const alive = (u) => !!(u && (u.status === "ok" || u.status === "wounded"));
export const unitById = (S, uid) => S.view.units.find((u) => u.id === uid);
export const livingUnits = (S) => S.view.units.filter(alive);
export const guardsInSight = (S) => S.view.entities.filter((e) => e.kind === "unit" && e.side === "guard" && e.status !== "dead");

export function atFor(S, uid, idx) {
  let at = unitById(S, uid).pos;
  for (let i = 0; i < idx; i++) {
    const a = S.plan[uid][i];
    if (a && a.type === "Move" && S.view.env.gravity) at = a.path[a.path.length - 1];
  }
  return at;
}

// B1 to B3: the stance a unit will have at the start of beat `idx`, by the plan.
export function stanceFor(S, uid, idx) {
  let st = unitById(S, uid).stance || "stand";
  for (let i = 0; i < idx; i++) {
    const a = S.plan[uid][i];
    if (a && a.type === "Move") st = GAIT_STANCE[a.gait || "run"];
    else if (a && a.type === "Stance") st = a.stance;
  }
  return st;
}

// Stance during beat `idx` (after phase 1 and 2): what shots on that beat use.
export function stanceDuring(S, uid, idx) {
  const a = S.plan[uid][idx];
  if (a && a.type === "Move") return GAIT_STANCE[a.gait || "run"];
  if (a && a.type === "Stance") return a.stance;
  return stanceFor(S, uid, idx);
}

export const gaitRange = (S, g) =>
  ({ run: S.info.rules.move_range, sneak: S.info.rules.sneak_range, crawl: S.info.rules.crawl_range }[g] ?? S.info.rules.move_range);

export const apUsed = (S, uid) => S.plan[uid].filter((a) => a && a.type !== "Wait").length;
export const apLeft = (S, uid) => unitById(S, uid).ap - apUsed(S, uid);
export const totalApLeft = (S) => livingUnits(S).reduce((n, u) => n + (S.plan[u.id] ? Math.max(0, apLeft(S, u.id)) : 0), 0);

// Where each crew member stands after the movement phase of beat `idx`, by the plan.
// Shots are traced from there (S1), so this is what a preview must assume.
export function crewPositionsAt(S, idx) {
  const out = {};
  for (const uid of Object.keys(S.plan)) {
    const a = S.plan[uid][idx];
    out[uid] = a && a.type === "Move" && S.view.env.gravity ? a.path[a.path.length - 1] : atFor(S, uid, idx);
  }
  return out;
}

// M2, M3, M6 among the crew's own planned moves on beat `idx`: who will be blocked by whom.
// Guards can block too, but their plans are secret; this only checks what the player controls.
export function crewBumps(S, idx) {
  const pos = {}, path = {};
  for (const uid of Object.keys(S.plan)) {
    pos[uid] = atFor(S, uid, idx);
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
          const clash = (want[v] && same(want[v], w))
            || (vMoving && same(want[v], pos[u]) && same(pos[v], w))
            || (same(pos[v], w) && !vMoving);
          if (clash) { blocked[u] = v; changed = true; break; }
        }
      }
    }
    for (const u of Object.keys(want)) {
      if (blocked[u]) { stopped[u] = blocked[u]; continue; }
      pos[u] = want[u];
    }
  }
  return stopped; // uid -> ally it bumps into
}

// X3: when a charge planted on beat index `i` goes off.
export function chargeBlows(S, i) {
  const n = S.info.rules.beats, at = i + 1 + (S.info.rules.charge_fuse ?? 1);
  return at <= n ? { idx: at - 1, text: `beat ${at}` } : { idx: null, text: at - n === 1 ? "next turn, beat 1" : `next turn, beat ${at - n}` };
}

// Crew members the plan puts inside the blast of a charge planted on beat index `i`.
export function chargeVictims(S, blast, i) {
  const det = chargeBlows(S, i).idx;
  const pos = det === null
    ? Object.fromEntries(Object.keys(S.plan).map((u) => [u, atFor(S, u, S.info.rules.beats)]))
    : crewPositionsAt(S, det);
  return Object.entries(pos).filter(([, p]) => blast.some((b) => same(b, p))).map(([u]) => u);
}

export function chargesLeft(S, u) {
  const planned = S.plan[u.id] ? S.plan[u.id].filter((a) => a && a.type === "PlantCharge").length : 0;
  return (u.charges || 0) - planned;
}

export const roomName = (r) => (r ? r.replace(/_/g, " ") : "the next room");
export const nameList = (S, ids) => ids.map((id) => ROLE_NAME[unitById(S, id).role]).join(" and ");

export function describeAction(S, a, i = null) {
  if (!a) return "";
  const p = (q) => (q ? `${q[0]},${q[1]}` : "");
  switch (a.type) {
    case "Move": return `${{ run: "Move", sneak: "Sneak", crawl: "Crawl" }[a.gait || "run"]} → ${p(a.path[a.path.length - 1])}`;
    case "Stance": return { stand: "Stand up", crouch: "Crouch", prone: "Go prone" }[a.stance] || a.stance;
    case "Shoot": return `Shoot ${p(a.aim)}`;
    case "Aim": return "Aim";
    case "Overwatch": return `Overwatch → ${p(a.aim)}`;
    case "Bank": return `Bank via ${p(a.bounce)}`;
    case "Throw": return `${a.flash ? "Flashbang" : a.slow ? "Slow gren." : "Grenade"} ${p(a.aim)}`;
    case "Interact": return interactLabel(a.feature, a.value);
    case "Shove": return `Shove ${a.dirName || p(a.dir)}`;
    case "Listen": return "Listen";
    case "Tag": return `Tag ${a.target}`;
    case "PlantDecoy": return `Decoy ${p(a.aim)}`;
    case "PlantCharge": return i === null ? `Charge ${p(a.wall)}` : `Charge ${p(a.wall)} · blows ${chargeBlows(S, i).text.replace("next turn, ", "next turn ")}`;
    case "UseItem": return "Use item";
    case "Command": return `Order ${a.ally}: ${a.from_beat}→${a.to_beat}`;
    case "SyncOrder": {
      const cue = (S.info.sync_cues || []).find((c) => c.name === a.cue);
      return `Cue: ${cue ? cue.label : a.cue.replace(/_/g, " ")}`;
    }
    case "Wait": return "Wait";
  }
  return a.type;
}

export function squaresWithin(S, at, range) {
  const out = [];
  for (let y = 0; y < S.info.height; y++)
    for (let x = 0; x < S.info.width; x++) {
      const d = cheb(at, [x, y]);
      if (d > 0 && d <= range) out.push([x, y]);
    }
  return out;
}

export function toolCount(S, u, t) {
  const slots = S.plan[u.id] || [];
  if (t === "throw") return Math.max(0, (u.grenades || 0) - slots.filter((a) => a && a.type === "Throw" && !a.slow && !a.flash).length);
  if (t === "flash") return Math.max(0, (u.flashbangs || 0) - slots.filter((a) => a && a.type === "Throw" && a.flash).length);
  if (t === "slow") return Math.max(0, (u.slow_grenades || 0) - slots.filter((a) => a && a.type === "Throw" && a.slow).length);
  if (t === "decoy") return Math.max(0, (u.decoys || 0) - slots.filter((a) => a && a.type === "PlantDecoy").length);
  if (t === "charge") return Math.max(0, chargesLeft(S, u));
  return null;
}

export function toolAvailable(S, u, t) {
  const ab = u.abilities;
  switch (t) {
    case "watch": return S.info.rules.overwatch !== false;
    case "aim": return !!S.info.rules.accuracy;
    case "stance": return S.info.rules.stance !== false;
    case "bank": return ab.includes("bank_shot");
    case "throw": return u.grenades > 0;
    case "slow": return u.slow_grenades > 0;
    case "flash": return S.info.rules.flashbang !== false && ab.includes("flashbang") && u.flashbangs > 0;
    case "listen": return ab.includes("listen");
    case "tag": return ab.includes("tag");
    case "decoy": return ab.includes("decoy") && u.decoys > 0;
    case "charge": return ab.includes("breach_charge") && (chargesLeft(S, u) > 0 || (S.plan[u.id] && S.plan[u.id][S.beat] && S.plan[u.id][S.beat].type === "PlantCharge"));
    case "item": return !!u.item;
    case "command": return ab.includes("command");
    default: return true;
  }
}

// What an Interact does, in words: "D1 closed", "power main off", "take salvage" (O3), "plant transmitter" (O4).
export function interactLabel(feature, value) {
  if (/^cache\d+$/.test(feature)) return "take salvage";
  if (feature === "transmitter") return "plant transmitter";
  return `${feature.replace("power:", "power ")} ${value}`;
}
