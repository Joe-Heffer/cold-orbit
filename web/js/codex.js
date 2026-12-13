// The Codex: illustrated lore entries from config/campaign/lore.toml (docs/scenes-and-lore.md).
// Presentation only. An entry opens when the player first docks at its station, meets its
// encounter or launches its mission; what has been seen is kept in this browser, across
// campaigns, and never reaches the engine.

import { loadScenes, loreTable, mountScenes, sceneHtml } from "./scene.js";
import { $, esc, storage } from "./util.js";

const KEY = "cold-orbit.codex.v1";
const SECTIONS = [["world", "The world"], ["factions", "Factions"], ["stations", "Stations"], ["encounters", "Encounters"], ["missions", "Missions"]];

let shipName = "";
let current = null;

const seen = () => new Set(storage.getJson(KEY, []));
const isOpen = (e, s = seen()) => e.unlock === "start" || s.has(e.unlock);
const fill = (text) => String(text || "").replaceAll("{ship}", shipName || "ship");

export function setShipName(name) { shipName = name || ""; }

// Record that the player has met something ("visit:tycho", "encounter:raiders",
// "map:relay"). Returns the titles of entries this opens, for a short notice.
export function codexNote(key) {
  const s = seen();
  if (s.has(key)) return [];
  s.add(key);
  storage.setJson(KEY, [...s]);
  return Object.values(loreTable()).filter((e) => e.unlock === key).map((e) => fill(e.title));
}

// The one-line caption for a screen, from the entry opened by `key`, if it has one.
export function loreLine(key) {
  const e = Object.values(loreTable()).find((x) => x.unlock === key && x.line);
  return e ? fill(e.line) : "";
}

export async function openCodex(focus = null) {
  await loadScenes();
  const d = $("codex");
  const all = loreTable();
  const s = seen();
  const ids = Object.keys(all);
  if (focus && all[focus] && isOpen(all[focus], s)) current = focus;
  if (!current || !all[current] || !isOpen(all[current], s)) current = ids.find((k) => isOpen(all[k], s)) || null;
  const opened = ids.filter((k) => isOpen(all[k], s)).length;
  let list = "";
  for (const [sec, name] of SECTIONS) {
    const here = ids.filter((k) => all[k].section === sec);
    if (!here.length) continue;
    list += `<h4>${name}</h4>`;
    list += here.map((k) => (isOpen(all[k], s)
      ? `<button data-cx="${k}" class="${k === current ? "on" : ""}">${esc(fill(all[k].title))}</button>`
      : `<button class="locked" disabled title="Not yet found">Unknown signal</button>`)).join("");
  }
  const e = current && all[current];
  const body = e
    ? `${sceneHtml(e.scene, { cls: "tall" })}<div class="cx-head"><h2>${esc(fill(e.title))}</h2></div><p>${esc(fill(e.text))}</p>`
    : `<p class="muted">Nothing found yet.</p>`;
  d.innerHTML = `<div class="cx-wrap"><nav class="cx-list" aria-label="Codex entries">${list}</nav><div class="cx-body">${body}
    <div class="row end" style="margin-top:auto;justify-content:space-between;align-items:center"><span class="cx-count">${opened} of ${ids.length} entries found</span><form method="dialog"><button class="primary">Close</button></form></div></div></div>`;
  d.querySelectorAll("[data-cx]").forEach((b) => (b.onclick = () => openCodex(b.dataset.cx)));
  if (!d.open) d.showModal();
  mountScenes(d);
}
