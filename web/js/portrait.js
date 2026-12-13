// Crew portraits, names and background lines for the campaign. Presentation only: none of
// this reaches a rule. A look is a small object of integers; the same look always draws the
// same face, so a look saved with the campaign comes back unchanged.

import { ROLE_COLOUR } from "./render.js";

const SKIN = ["#f6d7c3", "#eac0a0", "#d9a57f", "#c68b63", "#a86f4a", "#8a5636", "#6b4029", "#4e2e1e"];
const HAIR = ["#1c1714", "#3b2a20", "#6a4a2e", "#a5784a", "#d8b77a", "#b44a2c", "#c9ccd4", "#3a6fa8"];
// How many choices each part of a look has. `n` is the look's place in the sequence ◀ ▶ walks.
export const LOOK_RANGES = { skin: SKIN.length, hairc: HAIR.length, face: 4, hair: 10, eyes: 4, mouth: 4, mark: 6, gear: 5 };

function mulberry(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
export function hashText(text) {
  let h = 2166136261;
  for (const c of String(text)) h = Math.imul(h ^ c.codePointAt(0), 16777619);
  return h >>> 0;
}

export function lookFromSeed(n) {
  const r = mulberry(hashText(`look:${n}`));
  const look = { n };
  for (const [k, max] of Object.entries(LOOK_RANGES)) look[k] = Math.floor(r() * max);
  if (look.gear === 4 && look.hair === 7) look.gear = 0; // a hood hides the headset
  return look;
}
// The parts of a look the manifest lets the player step through, in order, with a name for
// each value. `values` lists only the values that draw differently (a few indices repeat).
const named = (names) => names.map((name, v) => ({ v, name }));
export const LOOK_PARTS = [
  { key: "face", label: "Face", options: named(["Oval", "Square", "Long", "Broad"]) },
  { key: "skin", label: "Skin", options: SKIN.map((c, v) => ({ v, name: `Tone ${v + 1}`, swatch: c })) },
  { key: "hair", label: "Hair", options: named(["Shaved", "Crop", "Side part", "Long", "Bun", "Crest", "Curls", "Hood", "Bald", "Undercut"]) },
  { key: "hairc", label: "Colour", options: ["Black", "Dark brown", "Brown", "Light brown", "Blond", "Red", "Silver", "Dyed blue"].map((name, v) => ({ v, name, swatch: HAIR[v] })) },
  { key: "eyes", label: "Eyes", options: named(["Steady", "Narrow", "Wide", "Heavy-lidded"]) },
  { key: "mouth", label: "Mouth", options: named(["Set", "Smile", "Tight", "Smirk"]) },
  { key: "mark", label: "Mark", options: named(["None", "Scar", "Freckles", "Tattoo", "Patch"]) },
  { key: "gear", label: "Gear", options: named(["None", "Headset", "Eyepiece", "Shoulder lamp"]) },
];
// Where a look sits among a part's options (values with no option of their own draw as the first).
export const partIndex = (part, look) => Math.max(0, part.options.findIndex((o) => o.v === look[part.key]));

export const defaultLook = (name) => lookFromSeed(hashText(name) % 100000);
export const lookOf = (m) => (m.look && Object.keys(m.look).length ? m.look : defaultLook(m.name));

// ---- names and background lines ------------------------------------------------------------
export const BIOS = [
  "Ice hauler out of Callisto; twelve years on the long runs.",
  "Grew up in a Ceres habitat ring and never trusted gravity.",
  "Former Compact customs officer. Does not talk about why.",
  "Raised on a Martian dust farm. Can fix anything with wire.",
  "Signed on to pay off a debt that keeps growing.",
  "Ex-navy, discharged for asking the wrong question twice.",
  "Learnt the trade salvaging wrecks in the Trojan clusters.",
  "Born in transit, on a ship that no longer exists.",
  "Sends half of every wage home to Luna. Never says to whom.",
  "Used to race tugs around Phobos for money.",
  "A station medic once; still carries the kit out of habit.",
  "Hums old Earth songs on watch. Knows all the words.",
  "Wanted on Io under another name. Probably.",
  "Taught themself zero-g combat from training reels.",
  "Lost a brother in the belt and keeps looking for the ship.",
  "Quiet, careful, and the first to volunteer.",
  "Owes the ship’s last owner a favour, and means to repay it.",
  "Talks to the ship. Insists the ship answers.",
];
// The starting four keep the lines from their character bible (docs/characters.md).
export const CANON_BIOS = {
  "Oriel Kane": "Audited salvage claims for a Compact insurer at Tycho, then bought the Kittiwake on a loan nobody asks about.",
  "Ines Varga": "Kept Ring Union drill rigs alive around Enceladus until the lockout. Still owes for the eye.",
  "Dag Morrow": "Refused to breach a strikers’ habitat on Phobos. Took the discharge and three years of chrome debt.",
  "Mika Sorel": "Born in transit, raised in Ceres Hollow. Hears a boot step two rooms over and lives longer for it.",
};
// Lines that suit one post, so a renamed or hired gunner still reads as a gunner.
export const ROLE_BIOS = {
  engineer: [
    "Rewired a Titan scrubber stack with a hairpin and a prayer. Both held.",
    "Apprenticed on a Vesta drydock; can hear a failing pump through two decks.",
    "Kept a dead colony’s reactor warm for a winter, alone, on rations.",
    "Union card revoked, tools kept. Considers that a fair trade.",
  ],
  gunner: [
    "Range champion at Phobos three years running. Stopped counting after that.",
    "Rode shotgun on Belt ore convoys; knows how pirates think.",
    "Learnt to bank shots in a Ganymede habitat with very hard walls.",
    "Calm under fire, loud everywhere else.",
  ],
  scout: [
    "Ran messages through Ceres service ducts as a child. Still prefers ducts.",
    "Former survey diver on Europa; at home in the dark and the cold.",
    "Can read a deck plan from the hum of its air handlers.",
    "Moves like nobody is watching, because nobody usually is.",
  ],
  leader: [
    "Ran a Belt salvage crew of nine. Brought eight home and remembers the ninth.",
    "Talked a hostage release through on Io with nothing but a timetable.",
    "Ex-Compact logistics officer: thinks in beats, margins and exits.",
    "Has talked more crews out of fights than into them, and is proud of it.",
  ],
};
export const BIO_MAX = 120; // the campaign keeps at most this many characters
export const biosFor = (role) => [...(ROLE_BIOS[role] || []), ...BIOS];
export function bioFor(name, role) {
  if (CANON_BIOS[name]) return CANON_BIOS[name];
  const pool = biosFor(role);
  return pool[hashText(`bio:${name}`) % pool.length];
}

// A fresh name in the game’s voice: a given name and a surname from the role name pools.
export function randomName(pools, taken = [], rnd = Math.random) {
  const all = Object.values(pools).flat();
  const given = [...new Set(all.map((n) => n.split(" ")[0]))];
  const family = [...new Set(all.map((n) => n.split(" ").slice(1).join(" ")).filter(Boolean))];
  const usedGiven = taken.map((n) => n.split(" ")[0]);
  const usedFamily = taken.map((n) => n.split(" ").slice(1).join(" "));
  for (let i = 0; i < 60; i++) {
    const a = given[Math.floor(rnd() * given.length)], b = family[Math.floor(rnd() * family.length)];
    const name = `${a} ${b}`;
    if (usedGiven.includes(a) || usedFamily.includes(b) || all.includes(name)) continue;
    return name;
  }
  return `${given[0]} ${family[Math.floor(rnd() * family.length)]}`;
}

export const SHIP_NAMES = ["Kittiwake", "Petrel", "Long Odds", "Small Mercy", "Fulmar", "Second Wind", "Halcyon", "Low Tide", "Cormorant", "Gannet", "Tern", "Last Light"];

// ---- drawing --------------------------------------------------------------------------------
function shade(hex, k) {
  const n = parseInt(hex.slice(1), 16);
  const f = (c) => Math.max(0, Math.min(255, Math.round(k < 0 ? c * (1 + k) : c + (255 - c) * k)));
  return `rgb(${f((n >> 16) & 255)},${f((n >> 8) & 255)},${f(n & 255)})`;
}
function alpha(hex, a) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}
function ell(g, x, y, rx, ry, fill) { g.beginPath(); g.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2); g.fillStyle = fill; g.fill(); }

// Draw a portrait into a 100 × 100 box at (0, 0); the caller scales. `dim` greys out the dead.
export function drawPortrait(g, look, role, { dim = false } = {}) {
  const L = { ...lookFromSeed(0), ...look };
  const accent = ROLE_COLOUR[role] || "#4fc3f7";
  const skin = SKIN[L.skin % SKIN.length], hairC = HAIR[L.hairc % HAIR.length];
  const faceW = [19, 21, 18, 22][L.face % 4], faceH = [24, 23, 26, 22][L.face % 4];
  const hx = 50, hy = 46;

  g.save();
  g.beginPath(); g.roundRect(0, 0, 100, 100, 14); g.clip();
  // backdrop: deep space with the role colour glowing behind the shoulders
  const bg = g.createRadialGradient(50, 92, 6, 50, 70, 80);
  bg.addColorStop(0, alpha(accent, 0.42)); bg.addColorStop(0.55, "#101a30"); bg.addColorStop(1, "#060a16");
  g.fillStyle = bg; g.fillRect(0, 0, 100, 100);
  g.fillStyle = "rgba(255,255,255,.035)";
  for (let y = 2; y < 100; y += 4) g.fillRect(0, y, 100, 1);
  const stars = mulberry(L.n * 7 + 3);
  g.fillStyle = "rgba(255,255,255,.55)";
  for (let i = 0; i < 6; i++) g.fillRect(stars() * 100, stars() * 40, 1, 1);

  // long hair and hoods sit behind the head
  if (L.hair === 3) { g.beginPath(); g.roundRect(hx - faceW - 4, hy - 16, faceW * 2 + 8, faceH + 30, 12); g.fillStyle = shade(hairC, -0.15); g.fill(); }
  if (L.hair === 7) { g.beginPath(); g.ellipse(hx, hy + 2, faceW + 9, faceH + 10, 0, 0, Math.PI * 2); g.fillStyle = "#26324a"; g.fill(); }

  // suit, collar ring and shoulder flash
  g.beginPath(); g.moveTo(4, 100); g.bezierCurveTo(8, 80, 24, 74, 38, 72); g.lineTo(62, 72); g.bezierCurveTo(76, 74, 92, 80, 96, 100); g.closePath();
  const suit = g.createLinearGradient(0, 72, 0, 100); suit.addColorStop(0, "#3a4a68"); suit.addColorStop(1, "#1b2438");
  g.fillStyle = suit; g.fill();
  g.fillStyle = skin; g.fillRect(hx - 7, hy + faceH - 8, 14, 16);
  g.fillStyle = "rgba(0,0,0,.18)"; g.fillRect(hx - 7, hy + faceH - 8, 14, 6);
  g.beginPath(); g.ellipse(hx, 75, 17, 5, 0, 0, Math.PI * 2); g.lineWidth = 4; g.strokeStyle = accent; g.stroke();
  g.beginPath(); g.moveTo(14, 88); g.lineTo(26, 82); g.lineWidth = 3; g.strokeStyle = alpha(accent, 0.8); g.stroke();
  if (L.gear === 3) { ell(g, 70, 86, 2.2, 2.2, accent); ell(g, 70, 86, 5, 5, alpha(accent, 0.25)); }

  // ears and head, lit from the upper left
  ell(g, hx - faceW + 1, hy + 2, 3.5, 5.5, shade(skin, -0.12));
  ell(g, hx + faceW - 1, hy + 2, 3.5, 5.5, shade(skin, -0.12));
  const face = g.createLinearGradient(hx - faceW, hy - faceH, hx + faceW, hy + faceH);
  face.addColorStop(0, shade(skin, 0.12)); face.addColorStop(1, shade(skin, -0.16));
  g.beginPath();
  if (L.face === 1) g.roundRect(hx - faceW, hy - faceH, faceW * 2, faceH * 2, [faceW, faceW, 9, 9]);
  else g.ellipse(hx, hy, faceW, faceH, 0, 0, Math.PI * 2);
  g.fillStyle = face; g.fill();

  // hair on top of the head
  g.fillStyle = hairC;
  const cap = (drop, front = 0) => {
    g.beginPath();
    g.ellipse(hx, hy - faceH + drop, faceW + 1.5, drop + 2, 0, Math.PI, 0);
    if (front) g.quadraticCurveTo(hx + faceW - 2, hy - faceH + drop + front, hx - 4, hy - faceH + drop + 2);
    g.closePath(); g.fill();
  };
  switch (L.hair) {
    case 0: g.globalAlpha = 0.35; cap(9); g.globalAlpha = 1; break; // shaved
    case 1: cap(10); break; // crop
    case 2: cap(11, 7); break; // side part
    case 3: cap(12, 4); break; // long
    case 4: cap(10); ell(g, hx + 4, hy - faceH - 6, 7, 6, hairC); break; // bun
    case 5: g.globalAlpha = 0.3; cap(9); g.globalAlpha = 1; g.beginPath(); g.roundRect(hx - 4, hy - faceH - 7, 8, 18, 4); g.fill(); break; // crest
    case 6: for (let i = -3; i <= 3; i++) ell(g, hx + i * faceW / 3.4, hy - faceH + 4 + Math.abs(i) * 1.6, 6, 6, hairC); break; // curls
    case 7: g.beginPath(); g.ellipse(hx, hy - 4, faceW + 5, faceH + 4, 0, Math.PI * 1.02, Math.PI * 1.98); g.lineWidth = 8; g.strokeStyle = "#26324a"; g.stroke(); break; // hood
    case 8: break; // bald
    default: cap(8); g.fillStyle = shade(hairC, -0.2); g.fillRect(hx - faceW, hy - faceH + 12, 4, 8); g.fillRect(hx + faceW - 4, hy - faceH + 12, 4, 8); // undercut
  }

  // brows, eyes, nose, mouth
  const ey = hy - 1, ex = 8;
  g.strokeStyle = shade(hairC === HAIR[6] ? "#9aa0aa" : hairC, -0.1); g.lineWidth = 2.2; g.lineCap = "round";
  const browTilt = [0, 1.5, -1, 0.5][L.eyes];
  for (const s of [-1, 1]) { g.beginPath(); g.moveTo(hx + s * (ex - 4), ey - 7 + browTilt); g.lineTo(hx + s * (ex + 4), ey - 7 - browTilt); g.stroke(); }
  for (const s of [-1, 1]) {
    const x = hx + s * ex;
    if (L.eyes === 1) { g.beginPath(); g.moveTo(x - 3, ey); g.lineTo(x + 3, ey); g.lineWidth = 2; g.strokeStyle = "#1a1210"; g.stroke(); continue; }
    ell(g, x, ey, 3.4, L.eyes === 2 ? 3.4 : 2.6, "#f4f1ea");
    ell(g, x + 0.4, ey + 0.2, 1.9, 2.1, "#1a1210");
    ell(g, x - 0.4, ey - 0.8, 0.7, 0.7, "#fff");
    if (L.eyes === 3) { g.beginPath(); g.moveTo(x - 3.6, ey - 1.5); g.lineTo(x + 3.6, ey - 1.5); g.lineWidth = 1.4; g.strokeStyle = shade(skin, -0.3); g.stroke(); }
  }
  g.beginPath(); g.moveTo(hx + 0.5, ey + 3); g.lineTo(hx + 2.5, ey + 10); g.lineTo(hx - 1, ey + 11);
  g.lineWidth = 1.5; g.strokeStyle = shade(skin, -0.3); g.stroke();
  g.beginPath();
  const my = ey + 17, mw = [5, 6, 4, 6][L.mouth];
  if (L.mouth === 1) g.arc(hx, my - 3, mw, 0.2 * Math.PI, 0.8 * Math.PI); // smile
  else if (L.mouth === 3) { g.moveTo(hx - mw, my); g.quadraticCurveTo(hx, my - 1, hx + mw, my - 2.5); } // smirk
  else { g.moveTo(hx - mw, my); g.lineTo(hx + mw, my); }
  g.lineWidth = 1.8; g.strokeStyle = shade(skin, -0.45); g.stroke();

  // marks
  g.lineWidth = 1.3;
  if (L.mark === 1) { g.beginPath(); g.moveTo(hx + 4, ey - 11); g.lineTo(hx + 13, ey + 7); g.strokeStyle = shade(skin, 0.35); g.stroke(); } // scar
  if (L.mark === 2) { g.fillStyle = shade(skin, -0.3); for (const [dx, dy] of [[-12, 6], [-9, 8], [-14, 9], [11, 6], [13, 9], [9, 8]]) g.fillRect(hx + dx, ey + dy, 1.2, 1.2); } // freckles
  if (L.mark === 3) { g.beginPath(); g.moveTo(hx - ex - 3, ey + 6); g.lineTo(hx - ex + 1, ey + 12); g.strokeStyle = accent; g.lineWidth = 1.6; g.stroke(); } // tattoo line
  if (L.mark === 4) { g.save(); g.translate(hx + 11, ey + 9); g.rotate(-0.5); g.fillStyle = "#e9e4d8"; g.fillRect(-5, -2, 10, 4); g.restore(); } // patch

  // gear
  if (L.gear === 1) { // headset
    g.beginPath(); g.ellipse(hx, hy - 2, faceW + 3, faceH + 1, 0, Math.PI * 1.08, Math.PI * 1.92); g.lineWidth = 2.4; g.strokeStyle = "#2b3650"; g.stroke();
    ell(g, hx - faceW - 1, hy + 1, 3.5, 5, "#2b3650");
    g.beginPath(); g.moveTo(hx - faceW, hy + 5); g.quadraticCurveTo(hx - faceW + 2, my + 2, hx - 7, my); g.lineWidth = 1.6; g.stroke();
    ell(g, hx - 7, my, 1.8, 1.8, accent);
  }
  if (L.gear === 2) { // eyepiece
    g.beginPath(); g.moveTo(hx + ex + 4, ey); g.lineTo(hx + faceW + 1, ey - 2); g.lineWidth = 2; g.strokeStyle = "#2b3650"; g.stroke();
    ell(g, hx + ex, ey, 4.6, 4.6, alpha(accent, 0.5));
    g.beginPath(); g.arc(hx + ex, ey, 4.6, 0, Math.PI * 2); g.lineWidth = 1.4; g.strokeStyle = accent; g.stroke();
  }

  // a cool rim light from space, then the frame
  const rim = g.createLinearGradient(100, 0, 40, 0);
  rim.addColorStop(0, "rgba(120,190,255,.16)"); rim.addColorStop(1, "rgba(120,190,255,0)");
  g.fillStyle = rim; g.fillRect(0, 0, 100, 100);
  if (dim) { g.fillStyle = "rgba(10,12,20,.55)"; g.fillRect(0, 0, 100, 100); g.globalCompositeOperation = "saturation"; g.fillStyle = "#888"; g.fillRect(0, 0, 100, 100); }
  g.restore();
}

// Paint a canvas at its CSS size, sharp on high-density screens.
export function paint(canvas, look, role, opts) {
  const css = canvas.clientWidth || +canvas.getAttribute("width") || 100;
  const dpr = Math.min(window.devicePixelRatio || 1, 3);
  const px = Math.round(css * dpr);
  if (canvas.width !== px) { canvas.width = px; canvas.height = px; }
  const g = canvas.getContext("2d");
  g.setTransform(px / 100, 0, 0, px / 100, 0, 0);
  g.clearRect(0, 0, 100, 100);
  drawPortrait(g, look, role, opts);
}

// HTML for a portrait that `paintAll` fills in once it is in the page.
export function portraitHtml(member, size = 40, cls = "") {
  const look = JSON.stringify(lookOf(member)).replace(/"/g, "&quot;");
  return `<canvas class="portrait ${cls}" style="width:${size}px;height:${size}px" data-look="${look}" data-role="${member.role}" data-dim="${member.status === "dead" ? 1 : ""}" aria-hidden="true"></canvas>`;
}
export function paintAll(root) {
  for (const c of root.querySelectorAll("canvas.portrait[data-look]")) {
    paint(c, JSON.parse(c.dataset.look), c.dataset.role, { dim: !!c.dataset.dim });
  }
}
