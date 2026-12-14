// Loadout screen (tactical rules E1 to E3): choose each crew member's weapon, escape item
// and kit before a mission. Shared by the skirmish setup and the campaign's pre-launch step.
//
// openLoadout(opts) resolves with [{ id, weapon, item, kit: { grenades, ... } }] or null
// (Back / Esc). opts:
//   title, subtitle, goLabel
//   crew: [{ id, role, name, weapon, item, kit }]            the loadouts to start from
//   defaults: { id: { weapon, item, kit } }                   what "Role defaults" restores
//   weapons: { id: { name, text, shot_range, aim_base, aim_short_range, aim_falloff, noise } }
//   items: [escape item ids]
//   kitSize: { grenades: 1, ... }, capacity: 4, kitMax: { grenades: 3, ... } (optional)
//   stock: null for free choice (skirmish), or the ship's locker { "weapon:x": n, "item:y": n,
//          grenades: n, ... } for the campaign; a choice then has to come out of the locker
//          or what the crew already carry.

import { ROLE_COLOUR } from "./render.js";
import { ROLE_NAME } from "./plan.js";
import { $ } from "./util.js";

export const KIT_KEYS = ["grenades", "slow_grenades", "flashbangs", "decoys", "charges"];
export const KIT_LABEL = { grenades: "Grenades", slow_grenades: "Slow grenades", flashbangs: "Flashbangs", decoys: "Decoys", charges: "Breach charges" };
const ITEM_LABEL = (it) => (it ? it.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : "None");
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const clone = (c) => ({ id: c.id, role: c.role, name: c.name, weapon: c.weapon, item: c.item || null, kit: { ...Object.fromEntries(KIT_KEYS.map((k) => [k, 0])), ...(c.kit || {}) } });

// E1: room a loadout's kit takes.
export function kitLoad(kit, size) {
  return KIT_KEYS.reduce((t, k) => t + (size[k] ?? 1) * (kit[k] || 0), 0);
}

// A one-line summary of a weapon's numbers for a card.
export function weaponLine(w) {
  if (!w) return "";
  const near = Math.round(w.aim_base * 100);
  const far = Math.max(0, Math.round((w.aim_base - w.aim_falloff * Math.max(0, w.shot_range - w.aim_short_range)) * 100));
  return `range ${w.shot_range} · ${near}% to ${w.aim_short_range} sq, ${far}% at ${w.shot_range} · heard ${w.noise} sq`;
}

// What the whole crew holds plus the locker: the pool a campaign loadout draws from.
function pool(start, stock) {
  if (!stock) return null;
  const p = { ...stock };
  for (const c of start) {
    p[`weapon:${c.weapon}`] = (p[`weapon:${c.weapon}`] || 0) + 1;
    if (c.item) p[`item:${c.item}`] = (p[`item:${c.item}`] || 0) + 1;
    for (const k of KIT_KEYS) p[k] = (p[k] || 0) + (c.kit[k] || 0);
  }
  return p;
}

// What the pool has left once every card's current choice is taken out.
function left(P, crew) {
  if (!P) return null;
  const l = { ...P };
  for (const c of crew) {
    l[`weapon:${c.weapon}`] = (l[`weapon:${c.weapon}`] || 0) - 1;
    if (c.item) l[`item:${c.item}`] = (l[`item:${c.item}`] || 0) - 1;
    for (const k of KIT_KEYS) l[k] = (l[k] || 0) - (c.kit[k] || 0);
  }
  return l;
}

export function openLoadout(opts) {
  const root = $("muster");
  const start = opts.crew.map(clone);
  const L = { crew: opts.crew.map(clone) };
  const P = pool(start, opts.stock);
  const cap = opts.capacity, size = opts.kitSize;
  const weaponIds = Object.keys(opts.weapons);

  const render = () => {
    const rest = left(P, L.crew);
    const can = (key, mine) => !rest || mine || (rest[key] || 0) > 0;
    root.innerHTML = `
      <div class="muster-inner loadout">
        <div class="muster-head">
          <div class="k">Loadout</div>
          <div class="ship">${esc(opts.title || "Kit up")}</div>
          <p class="small muted">${esc(opts.subtitle || `Each crew member carries one weapon, one escape item and kit up to ${cap} (a breach charge takes ${size.charges ?? 2}).`)}</p>
        </div>
        <div class="muster-cards">
          ${L.crew.map((c, i) => {
            const load = kitLoad(c.kit, size);
            const w = opts.weapons[c.weapon];
            return `
          <section class="mcard lcard" style="--role:${ROLE_COLOUR[c.role] || "#888"};--i:${i}" data-i="${i}">
            <div class="mrole">${esc(ROLE_NAME[c.role] || c.role)}</div>
            ${c.name && c.name !== ROLE_NAME[c.role] ? `<div class="lname">${esc(c.name)}</div>` : ""}
            <label class="lrow"><span class="lbl">Weapon</span>
              <select data-weapon aria-label="${esc(c.name || c.id)}’s weapon">
                ${weaponIds.map((id) => `<option value="${id}" ${id === c.weapon ? "selected" : ""} ${can(`weapon:${id}`, id === c.weapon) ? "" : "disabled"}>${esc(opts.weapons[id].name)}${rest && id !== c.weapon ? ` (${Math.max(0, rest[`weapon:${id}`] || 0)} in locker)` : ""}</option>`).join("")}
              </select></label>
            <div class="small muted lweapon" title="${esc(w?.text || "")}">${esc(weaponLine(w))}</div>
            <label class="lrow"><span class="lbl">Escape item</span>
              <select data-item aria-label="${esc(c.name || c.id)}’s escape item">
                <option value="" ${c.item ? "" : "selected"}>None</option>
                ${opts.items.map((it) => `<option value="${it}" ${it === c.item ? "selected" : ""} ${can(`item:${it}`, it === c.item) ? "" : "disabled"}>${esc(ITEM_LABEL(it))}</option>`).join("")}
              </select></label>
            <div class="lkit">
              ${KIT_KEYS.map((k) => {
                const n = c.kit[k] || 0;
                const more = load + (size[k] ?? 1) <= cap && (!opts.kitMax || n < (opts.kitMax[k] ?? 99)) && (!rest || (rest[k] || 0) > 0);
                return `<div class="lstep" data-kit="${k}"><span class="lbl">${KIT_LABEL[k]}${(size[k] ?? 1) > 1 ? ` <span class="muted">×${size[k]}</span>` : ""}</span>
                  <button class="step" data-d="-1" ${n > 0 ? "" : "disabled"} aria-label="One fewer ${KIT_LABEL[k].toLowerCase()}">−</button>
                  <span class="val">${n}</span>
                  <button class="step" data-d="1" ${more ? "" : "disabled"} aria-label="One more ${KIT_LABEL[k].toLowerCase()}">+</button></div>`;
              }).join("")}
            </div>
            <div class="lcap" title="Kit capacity used"><div class="bar"><i style="width:${cap ? Math.min(100, (100 * load) / cap) : 0}%"></i></div><span class="small">${load}/${cap}</span></div>
          </section>`;
          }).join("")}
        </div>
        ${rest ? `<p class="small muted lstock">Locker after this: ${esc(stockText(rest, opts.weapons)) || "empty"}</p>` : ""}
        <div class="muster-foot">
          <button id="l-back" title="Back (Esc)">Back</button>
          <button id="l-reset" title="${rest ? "Undo changes" : "Every role’s standard kit"}">${rest ? "↶ As carried" : "Role defaults"}</button>
          <button id="l-go" class="primary" title="${esc(opts.goLabel || "Start")} (Enter)">${esc(opts.goLabel || "Start ▶")}</button>
        </div>
      </div>`;
    bind();
  };

  let done;
  const result = new Promise((res) => (done = res));
  const close = (value) => {
    document.removeEventListener("keydown", onKey, true);
    root.hidden = true;
    root.innerHTML = "";
    done(value);
  };
  const onKey = (e) => {
    if (root.hidden) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(null); }
    else if (e.key === "Enter" && !(e.target instanceof HTMLSelectElement)) { e.preventDefault(); e.stopPropagation(); go(); }
  };
  const go = () => close(L.crew.map((c) => ({ id: c.id, weapon: c.weapon, item: c.item, kit: { ...c.kit } })));

  function bind() {
    root.querySelectorAll(".lcard").forEach((card) => {
      const c = L.crew[+card.dataset.i];
      card.querySelector("[data-weapon]").onchange = (e) => { c.weapon = e.target.value; render(); };
      card.querySelector("[data-item]").onchange = (e) => { c.item = e.target.value || null; render(); };
      card.querySelectorAll(".lstep").forEach((row) => row.querySelectorAll("button").forEach((b) => (b.onclick = () => {
        const k = row.dataset.kit;
        c.kit[k] = Math.max(0, (c.kit[k] || 0) + Number(b.dataset.d));
        render();
        root.querySelector(`.lcard[data-i="${card.dataset.i}"] .lstep[data-kit="${k}"] [data-d="${b.dataset.d}"]`)?.focus();
      })));
    });
    $("l-back").onclick = () => close(null);
    $("l-go").onclick = go;
    $("l-reset").onclick = () => {
      L.crew = (P ? start : opts.crew.map((c) => ({ ...clone(c), ...(opts.defaults?.[c.id] ? clone({ ...c, ...opts.defaults[c.id] }) : {}) }))).map(clone);
      render();
    };
  }

  root.hidden = false;
  document.addEventListener("keydown", onKey, true);
  render();
  return result;
}

function stockText(rest, weapons) {
  const out = [];
  for (const [k, n] of Object.entries(rest)) {
    if (n <= 0) continue;
    if (k.startsWith("weapon:")) out.push(`${n} ${weapons[k.slice(7)]?.name || k.slice(7)}`);
    else if (k.startsWith("item:")) out.push(`${n} ${ITEM_LABEL(k.slice(5)).toLowerCase()}`);
    else out.push(`${n} ${(KIT_LABEL[k] || k).toLowerCase()}`);
  }
  return out.join(", ");
}
