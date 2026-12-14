// Every sprite in the atlas. `model` is a file in models/, `params` are set ahead of the model
// text, `views` is how many quarter turns to render (1 for things that look the same from every
// side or always face the camera). Colours in the models match the palette in web/js/render.js.
function rgb(hex, prefix = "C") {
  const n = parseInt(hex.slice(1), 16);
  const f = (v) => +(v / 255).toFixed(3);
  return { [`${prefix}R`]: f((n >> 16) & 255), [`${prefix}G`]: f((n >> 8) & 255), [`${prefix}B`]: f(n & 255) };
}

const full = { H: 34 };   // iso.js WALL_H
const low = { H: 9 };     // iso.js LOW_WALL_H

// ROLE_COLOUR and GUARD_BODY in render.js; crew vac-suit colours live in art/crew/common.py
const GUARD = { ...rgb("#e5484d", "B"), ...rgb("#8c2a2e", "T"), ...rgb("#3a2224", "H"), ...rgb("#ff8f6b", "V") };

export const SPRITES = [
  // structure
  { name: "wall", model: "wall", params: full, views: 1 },
  { name: "wall_low", model: "wall", params: low, views: 1 },
  { name: "low_wall", model: "low_wall", views: 2 },
  { name: "door_closed", model: "door_closed", params: full, views: 2 },
  { name: "door_closed_low", model: "door_closed", params: low, views: 2 },
  { name: "door_open", model: "door_open", params: full, views: 2 },
  { name: "door_open_low", model: "door_open", params: low, views: 2 },
  { name: "window", model: "window", params: full, views: 2 },
  { name: "window_low", model: "window", params: low, views: 2 },
  { name: "window_sealed", model: "window_sealed", params: full, views: 2 },
  { name: "window_sealed_low", model: "window_sealed", params: low, views: 2 },
  { name: "window_broken", model: "window_broken", views: 4 },
  { name: "pipe", model: "pipe", params: full, views: 1 },
  { name: "pipe_low", model: "pipe", params: low, views: 1 },
  { name: "pipe_broken", model: "pipe_broken", params: full, views: 4 },
  { name: "pipe_broken_low", model: "pipe_broken", params: low, views: 4 },

  // consoles (colours from CONSOLE_INFO in render.js)
  { name: "console_drill", model: "console_drill", params: rgb("#46e08a"), views: 4 },
  { name: "console_drill_done", model: "console_drill", params: rgb("#7d8a8f"), views: 4 },
  { name: "console_gravity", model: "console_gravity", params: rgb("#7ab8ff"), views: 4 },
  { name: "console_power", model: "console_power", params: rgb("#ffcc4d"), views: 4 },
  { name: "console_doors", model: "console_doors", params: rgb("#ff9b54"), views: 4 },

  // loose objects
  { name: "crate", model: "crate", views: 1 },
  { name: "canister", model: "canister", views: 1 },
  { name: "grenade", model: "grenade", views: 1 },
  { name: "decoy", model: "decoy", views: 1 },

  // player crew: sculpted low-poly GLBs built with gabogrid (art/crew/)
  ...["engineer", "gunner", "scout", "leader"].flatMap((role) => [
    { name: `crew_${role}`, glb: `crew/crew_${role}.glb`, views: 1, style: "crew", scale: 0.58, rotZ: 135, mirror: false },
    { name: `crew_${role}_prone`, glb: `crew/crew_${role}_prone.glb`, views: 1, style: "crew", scale: 0.58, rotZ: 120, mirror: false },
    { name: `crew_${role}_dead`, glb: `crew/crew_${role}_dead.glb`, views: 1, style: "crew", scale: 0.58, rotZ: 115, mirror: false },
  ]),
  { name: "guard", model: "figure", params: GUARD, views: 1 },
  { name: "guard_dead", model: "figure_down", params: GUARD, views: 1 },
];
