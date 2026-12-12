// The ship's paint: hull colour, trim colour and livery, chosen on the ship screen. Presentation
// only. A look is stored as small integers ({hull, trim, livery}) in the campaign state, like the
// crew's portrait parameters, so it survives saves and changes no rule.

export const HULLS = [
  { name: "Bone", colour: "#e4ddcd" },
  { name: "Gunmetal", colour: "#9aa1a8" },
  { name: "Signal red", colour: "#c0573f" },
  { name: "Union blue", colour: "#5a7ba3" },
  { name: "Olive drab", colour: "#878a58" },
  { name: "Saffron", colour: "#d9a043" },
];

export const TRIMS = [
  { name: "Pale cyan", colour: "#a6dbe4" },
  { name: "Amber", colour: "#f0b75a" },
  { name: "Signal green", colour: "#93d4a2" },
  { name: "Rose", colour: "#e9a6b3" },
  { name: "White", colour: "#f2f1ec" },
];

export const LIVERIES = ["Plain", "Single band", "Twin bands", "Painted nose"];

const pick = (v, n) => (Number.isInteger(v) && v >= 0 && v < n ? v : 0);

// A complete look from whatever was stored (missing or unknown values fall back to the first).
export function shipLook(look = {}) {
  const l = look || {};
  return { hull: pick(l.hull, HULLS.length), trim: pick(l.trim, TRIMS.length), livery: pick(l.livery, LIVERIES.length) };
}

export function randomShipLook(rand = Math.random) {
  return { hull: Math.floor(rand() * HULLS.length), trim: Math.floor(rand() * TRIMS.length), livery: Math.floor(rand() * LIVERIES.length) };
}

export const hullColour = (look) => HULLS[shipLook(look).hull].colour;
export const trimColour = (look) => TRIMS[shipLook(look).trim].colour;
