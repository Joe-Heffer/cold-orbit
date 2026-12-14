// The crew manifest: name the ship and crew before a new campaign. Presentation only.
// It opens filled in with the defaults, so Enter alone signs everyone on. Each card can step
// through the parts of a face, take a written background line, and be kept (locked) when
// Randomise all rerolls the rest; Undo puts back what Randomise all replaced. Quick start
// rerolls everyone, locks or not, and signs on in one click.

import { ROLE_COLOUR } from "./render.js";
import { reducedMotion } from "./feel.js";
import { BIO_MAX, LOOK_PARTS, SHIP_NAMES, bioFor, biosFor, lookFromSeed, defaultLook, paint, partIndex, randomName } from "./portrait.js";
import { ROLE_ABOUT, ROLE_NAME } from "./plan.js";
import { $ } from "./util.js";
const NAME_MAX = 24;
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const lockBtn = (attr, what) => `<button class="lock" ${attr} aria-pressed="false" title="Keep ${what} when randomising all" aria-label="Keep ${what} when randomising all">🔓</button>`;

// Opens the manifest and resolves with the chosen identity, or null if the player goes back.
export function openManifest(defaults) {
  const root = $("muster");
  const M = {
    ship: defaults.ship_name,
    shipLocked: false,
    crew: defaults.crew.map((c) => ({ ...c, look: defaultLook(c.name), bio: bioFor(c.name, c.role), locked: false })),
  };
  let undo = null; // what Randomise all replaced, until the next edit
  const taken = () => M.crew.map((c) => c.name);

  root.innerHTML = `
    <div class="muster-inner">
      <div class="muster-head">
        <div class="k">Crew manifest</div>
        <label class="ship">
          <span class="small muted">Ship</span>
          <input id="m-ship" maxlength="${NAME_MAX}" spellcheck="false" aria-label="Ship name">
          <button class="dice" id="m-ship-dice" title="Another ship name" aria-label="Another ship name">🎲</button>
          ${lockBtn('id="m-ship-lock"', "the ship’s name")}
        </label>
        <p class="small muted">Four posts, four people. Name them, change their faces, or sign on as they are.</p>
      </div>
      <div class="muster-cards">
        ${M.crew.map((c, i) => `
        <section class="mcard" style="--role:${ROLE_COLOUR[c.role]};--i:${i}" data-i="${i}">
          ${lockBtn("data-lock", `this ${ROLE_NAME[c.role].toLowerCase()}`)}
          <div class="mface">
            <button class="nav" data-prev title="Previous face" aria-label="Previous face">‹</button>
            <canvas class="mportrait" width="140" height="140" title="Click for another face" aria-label="Portrait"></canvas>
            <button class="nav" data-next title="Next face" aria-label="Next face">›</button>
            <div class="stamp">Signed on</div>
          </div>
          <div class="mrole">${ROLE_NAME[c.role]}</div>
          <label class="mname">
            <input data-name maxlength="${NAME_MAX}" spellcheck="false" aria-label="${ROLE_NAME[c.role]}’s name">
            <button class="dice" data-name-dice title="Another name" aria-label="Another name">🎲</button>
          </label>
          <button class="mlook-toggle" data-look-toggle aria-expanded="false" aria-controls="m-look-${i}">Appearance ▾</button>
          <div class="mlook" id="m-look-${i}" hidden>
            ${LOOK_PARTS.map((p) => `
            <div class="mpart" data-part="${p.key}">
              <span class="lbl">${p.label}</span>
              <button class="step" data-step="-1" title="Previous ${p.label.toLowerCase()}" aria-label="Previous ${p.label.toLowerCase()}">‹</button>
              <span class="val" aria-live="polite"></span>
              <button class="step" data-step="1" title="Next ${p.label.toLowerCase()}" aria-label="Next ${p.label.toLowerCase()}">›</button>
            </div>`).join("")}
          </div>
          <div class="mbio">
            <textarea data-bio rows="2" maxlength="${BIO_MAX}" spellcheck="true" aria-label="${ROLE_NAME[c.role]}’s background"></textarea>
            <button class="dice" data-bio-dice title="Another background" aria-label="Another background">🎲</button>
          </div>
          <p class="mabout">${ROLE_ABOUT[c.role]}.</p>
        </section>`).join("")}
      </div>
      <div class="muster-foot">
        <button id="m-back" title="Back to the title (Esc)">Back</button>
        <button id="m-random" title="Randomise everyone not kept (R)">🎲 Randomise all</button>
        <button id="m-undo" title="Undo Randomise all (Ctrl+Z)" disabled>↶ Undo</button>
        <button id="m-quick" title="Random ship, names, faces and backgrounds, then start (Q)">⚡ Quick start</button>
        <button id="m-go" class="primary" title="Start the campaign (Enter)">Sign on ▶</button>
      </div>
    </div>`;

  const cards = [...root.querySelectorAll(".mcard")];
  const spin = (btn) => { if (!btn || reducedMotion()) return; btn.classList.remove("spin"); void btn.offsetWidth; btn.classList.add("spin"); };
  const setUndo = (snap) => { undo = snap; $("m-undo").disabled = !snap; };
  const edited = () => setUndo(null);
  function parts(i) {
    const card = cards[i], look = M.crew[i].look;
    for (const p of LOOK_PARTS) {
      const o = p.options[partIndex(p, look)];
      card.querySelector(`[data-part="${p.key}"] .val`).innerHTML = (o.swatch ? `<i class="sw" style="background:${o.swatch}"></i>` : "") + esc(o.name);
    }
  }
  function face(i, fade = true) {
    const card = cards[i], c = M.crew[i];
    const cv = card.querySelector("canvas");
    paint(cv, c.look, c.role);
    parts(i);
    if (fade && !reducedMotion()) { cv.classList.remove("flick"); void cv.offsetWidth; cv.classList.add("flick"); }
  }
  // A name another card already uses is flagged as the player types; sign-on still settles it.
  function dupes() {
    const key = (n) => n.split(/\s+/).join(" ").trim().toLowerCase();
    const names = M.crew.map((c) => key(c.name));
    cards.forEach((card, i) => {
      const input = card.querySelector("[data-name]");
      const clash = names[i] && names.indexOf(names[i]) !== names.lastIndexOf(names[i]);
      input.classList.toggle("dupe", !!clash);
      input.setAttribute("aria-invalid", clash ? "true" : "false");
      input.title = clash ? "Name already taken: another crew member has it" : "";
    });
  }
  // Grow a background box to its text (browsers without field-sizing).
  function fit(t) {
    if (CSS.supports?.("field-sizing", "content")) return;
    t.style.height = "auto";
    t.style.height = `${t.scrollHeight + 2}px`;
  }
  function lockState(btn, on) {
    btn.textContent = on ? "🔒" : "🔓";
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  }
  function fill(i) {
    const card = cards[i], c = M.crew[i];
    card.querySelector("[data-name]").value = c.name;
    const bio = card.querySelector("[data-bio]");
    bio.value = c.bio;
    fit(bio);
    card.classList.toggle("locked", c.locked);
    lockState(card.querySelector("[data-lock]"), c.locked);
    dupes();
  }
  const newLook = (i, step) => {
    const c = M.crew[i];
    c.look = step ? lookFromSeed(((c.look.n ?? 0) + step + 100000) % 100000) : lookFromSeed(Math.floor(Math.random() * 100000));
    face(i);
  };
  const stepPart = (i, key, step) => {
    const c = M.crew[i], p = LOOK_PARTS.find((x) => x.key === key);
    const k = (partIndex(p, c.look) + step + p.options.length) % p.options.length;
    c.look = { ...c.look, [key]: p.options[k].v };
    if (key === "hair" && c.look.hair === 7 && c.look.gear === 1) c.look.gear = 0; // a hood hides the headset
    if (key === "gear" && c.look.gear === 1 && c.look.hair === 7) c.look.hair = 1;
    face(i);
  };
  const newName = (i, others = null) => {
    const c = M.crew[i];
    c.name = randomName(defaults.crew_names, others ?? taken().filter((_, j) => j !== i));
    fill(i);
  };
  const newBio = (i) => {
    const c = M.crew[i], used = M.crew.map((x) => x.bio);
    const free = biosFor(c.role).filter((b) => !used.includes(b));
    c.bio = free[Math.floor(Math.random() * free.length)] || bioFor(c.name, c.role);
    fill(i);
  };
  const newShip = () => {
    const pool = SHIP_NAMES.filter((n) => n !== M.ship);
    M.ship = pool[Math.floor(Math.random() * pool.length)];
    $("m-ship").value = M.ship;
  };
  const snapshot = () => ({ ship: M.ship, crew: M.crew.map((c) => ({ name: c.name, look: { ...c.look }, bio: c.bio })) });
  function restore(snap) {
    M.ship = snap.ship;
    $("m-ship").value = M.ship;
    snap.crew.forEach((s, i) => { Object.assign(M.crew[i], s, { look: { ...s.look } }); fill(i); face(i); });
  }
  function randomiseAll() {
    const before = snapshot();
    if (!M.shipLocked) newShip();
    const fresh = M.crew.filter((c) => c.locked).map((c) => c.name);
    M.crew.forEach((c, i) => {
      if (c.locked) return;
      newName(i, fresh); fresh.push(c.name); newLook(i, 0); newBio(i);
    });
    setUndo(before);
  }
  function undoRandomise() {
    if (!undo) return;
    restore(undo);
    setUndo(null);
  }

  $("m-ship").value = M.ship;
  $("m-ship").oninput = (e) => { M.ship = e.target.value; edited(); };
  $("m-ship-dice").onclick = (e) => { spin(e.currentTarget); newShip(); edited(); };
  $("m-ship-lock").onclick = (e) => { e.preventDefault(); M.shipLocked = !M.shipLocked; lockState(e.currentTarget, M.shipLocked); };
  cards.forEach((card, i) => {
    fill(i); face(i, false);
    card.querySelector("[data-prev]").onclick = () => { newLook(i, -1); edited(); };
    card.querySelector("[data-next]").onclick = () => { newLook(i, 1); edited(); };
    card.querySelector("canvas").onclick = () => { newLook(i, 0); edited(); };
    card.querySelector("[data-name]").oninput = (e) => { M.crew[i].name = e.target.value; dupes(); edited(); };
    card.querySelector("[data-name-dice]").onclick = (e) => { spin(e.currentTarget); newName(i); edited(); };
    card.querySelector("[data-bio]").oninput = (e) => { M.crew[i].bio = e.target.value.replace(/\s*\n\s*/g, " "); fit(e.target); edited(); };
    card.querySelector("[data-bio-dice]").onclick = (e) => { spin(e.currentTarget); newBio(i); edited(); };
    card.querySelector("[data-lock]").onclick = () => { M.crew[i].locked = !M.crew[i].locked; fill(i); };
    const toggle = card.querySelector("[data-look-toggle]"), panel = card.querySelector(".mlook");
    toggle.onclick = () => {
      panel.hidden = !panel.hidden;
      toggle.setAttribute("aria-expanded", panel.hidden ? "false" : "true");
      toggle.textContent = panel.hidden ? "Appearance ▾" : "Appearance ▴";
    };
    for (const row of card.querySelectorAll(".mpart")) {
      for (const b of row.querySelectorAll("[data-step]")) b.onclick = () => { stepPart(i, row.dataset.part, +b.dataset.step); edited(); };
    }
  });

  root.hidden = false;
  root.classList.remove("leaving");
  $("m-go").focus();

  return new Promise((resolve) => {
    const done = (value) => { document.removeEventListener("keydown", onKey, true); resolve(value); };
    function identity() {
      const used = [];
      const crew = {};
      for (const c of M.crew) {
        let name = c.name.split(/\s+/).join(" ").trim().slice(0, NAME_MAX) || defaults.crew.find((d) => d.role === c.role).name;
        if (used.includes(name)) name = randomName(defaults.crew_names, used);
        used.push(name);
        c.name = name;
        const bio = c.bio.split(/\s+/).join(" ").trim().slice(0, BIO_MAX) || bioFor(name, c.role);
        c.bio = bio;
        crew[c.role] = { name, look: c.look, bio };
      }
      return { ship: M.ship.trim() || defaults.ship_name, crew };
    }
    function signOn() {
      if (root.classList.contains("signing")) return;
      const id = identity();
      M.crew.forEach((_, i) => fill(i));
      const finish = () => { root.hidden = true; done(id); };
      if (reducedMotion()) return finish();
      root.classList.add("signing");
      cards.forEach((card, i) => setTimeout(() => card.classList.add("signed"), 110 * i));
      setTimeout(() => root.classList.add("leaving"), 110 * cards.length + 260);
      setTimeout(() => { root.classList.remove("signing", "leaving"); cards.forEach((c) => c.classList.remove("signed")); finish(); }, 110 * cards.length + 620);
    }
    function quickStart() {
      if (root.classList.contains("signing")) return;
      M.shipLocked = false;
      M.crew.forEach((c) => { c.locked = false; });
      lockState($("m-ship-lock"), false);
      randomiseAll();
      signOn();
    }
    function onKey(e) {
      if (root.hidden || root.classList.contains("signing")) return;
      const typing = e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA";
      if (e.key === "Enter" && !e.target.closest("button")) { e.preventDefault(); e.stopPropagation(); signOn(); }
      else if (!typing && (e.ctrlKey || e.metaKey) && (e.key === "z" || e.key === "Z")) { e.preventDefault(); e.stopPropagation(); undoRandomise(); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); root.hidden = true; done(null); }
      else if (!typing && !e.ctrlKey && !e.metaKey && (e.key === "r" || e.key === "R")) { e.preventDefault(); e.stopPropagation(); spin($("m-random")); randomiseAll(); }
      else if (!typing && !e.ctrlKey && !e.metaKey && (e.key === "q" || e.key === "Q")) { e.preventDefault(); e.stopPropagation(); quickStart(); }
      else e.stopPropagation(); // keep game hotkeys away while the manifest is open
    }
    document.addEventListener("keydown", onKey, true);
    $("m-go").onclick = signOn;
    $("m-back").onclick = () => { root.hidden = true; done(null); };
    $("m-random").onclick = (e) => { spin(e.currentTarget); randomiseAll(); };
    $("m-undo").onclick = undoRandomise;
    $("m-quick").onclick = quickStart;
  });
}
