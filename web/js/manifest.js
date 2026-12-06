// The crew manifest: name the ship and crew before a new campaign. Presentation only.
// It opens filled in with the defaults, so Enter alone signs everyone on.

import { ROLE_COLOUR } from "./render.js";
import { reducedMotion } from "./feel.js";
import { BIOS, SHIP_NAMES, bioFor, defaultLook, lookFromSeed, paint, randomName } from "./portrait.js";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const ROLE_NAME = { engineer: "Engineer", gunner: "Gunner", scout: "Scout", leader: "Leader" };
const ROLE_ABOUT = {
  engineer: "Works gravity, power and doors at consoles; blows holes in walls.",
  gunner: "Bank shots off walls; slow grenades.",
  scout: "Listens, tags guards, plants decoys.",
  leader: "Gives orders: moves an ally’s action to another beat.",
};
const NAME_MAX = 24;

// Opens the manifest and resolves with the chosen identity, or null if the player goes back.
export function openManifest(defaults) {
  const root = $("muster");
  const M = {
    ship: defaults.ship_name,
    crew: defaults.crew.map((c) => ({ ...c, look: defaultLook(c.name), bio: bioFor(c.name) })),
  };
  const taken = () => M.crew.map((c) => c.name);

  root.innerHTML = `
    <div class="muster-inner">
      <div class="muster-head">
        <div class="k">Crew manifest</div>
        <label class="ship">
          <span class="small muted">Ship</span>
          <input id="m-ship" maxlength="${NAME_MAX}" spellcheck="false" aria-label="Ship name">
          <button class="dice" id="m-ship-dice" title="Another ship name" aria-label="Another ship name">🎲</button>
        </label>
        <p class="small muted">Four posts, four people. Name them, or sign on as they are.</p>
      </div>
      <div class="muster-cards">
        ${M.crew.map((c, i) => `
        <section class="mcard" style="--role:${ROLE_COLOUR[c.role]};--i:${i}" data-i="${i}">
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
          <p class="mbio" data-bio title="Click for another background"></p>
          <p class="mabout">${ROLE_ABOUT[c.role]}</p>
        </section>`).join("")}
      </div>
      <div class="muster-foot">
        <button id="m-back" title="Back to the title (Esc)">Back</button>
        <button id="m-random" title="Randomise everyone (R)">🎲 Randomise all</button>
        <button id="m-go" class="primary" title="Start the campaign (Enter)">Sign on ▶</button>
      </div>
    </div>`;

  const cards = [...root.querySelectorAll(".mcard")];
  const spin = (btn) => { if (!btn || reducedMotion()) return; btn.classList.remove("spin"); void btn.offsetWidth; btn.classList.add("spin"); };
  function face(i, fade = true) {
    const card = cards[i], c = M.crew[i];
    const cv = card.querySelector("canvas");
    paint(cv, c.look, c.role);
    if (fade && !reducedMotion()) { cv.classList.remove("flick"); void cv.offsetWidth; cv.classList.add("flick"); }
  }
  function fill(i) {
    const card = cards[i], c = M.crew[i];
    card.querySelector("[data-name]").value = c.name;
    card.querySelector("[data-bio]").textContent = c.bio;
  }
  const newLook = (i, step) => {
    const c = M.crew[i];
    c.look = step ? lookFromSeed(((c.look.n ?? 0) + step + 100000) % 100000) : lookFromSeed(Math.floor(Math.random() * 100000));
    face(i);
  };
  const newName = (i, others = null) => {
    const c = M.crew[i];
    c.name = randomName(defaults.crew_names, others ?? taken().filter((_, j) => j !== i));
    fill(i);
  };
  const newBio = (i) => {
    const c = M.crew[i], used = M.crew.map((x) => x.bio);
    const free = BIOS.filter((b) => !used.includes(b));
    c.bio = free[Math.floor(Math.random() * free.length)] || BIOS[0];
    fill(i);
  };
  const newShip = () => {
    const pool = SHIP_NAMES.filter((n) => n !== M.ship);
    M.ship = pool[Math.floor(Math.random() * pool.length)];
    $("m-ship").value = M.ship;
  };
  function randomiseAll() {
    newShip();
    const fresh = [];
    M.crew.forEach((c, i) => { newName(i, fresh); fresh.push(c.name); newLook(i, 0); newBio(i); });
  }

  $("m-ship").value = M.ship;
  $("m-ship").oninput = (e) => (M.ship = e.target.value);
  $("m-ship-dice").onclick = (e) => { spin(e.currentTarget); newShip(); };
  cards.forEach((card, i) => {
    fill(i); face(i, false);
    card.querySelector("[data-prev]").onclick = () => newLook(i, -1);
    card.querySelector("[data-next]").onclick = () => newLook(i, 1);
    card.querySelector("canvas").onclick = () => newLook(i, 0);
    card.querySelector("[data-name]").oninput = (e) => (M.crew[i].name = e.target.value);
    card.querySelector("[data-name-dice]").onclick = (e) => { spin(e.currentTarget); newName(i); };
    card.querySelector("[data-bio]").onclick = () => newBio(i);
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
        crew[c.role] = { name, look: c.look, bio: c.bio };
      }
      return { ship: M.ship.trim() || defaults.ship_name, crew };
    }
    function signOn() {
      const id = identity();
      M.crew.forEach((_, i) => fill(i));
      const finish = () => { root.hidden = true; done(id); };
      if (reducedMotion()) return finish();
      root.classList.add("signing");
      cards.forEach((card, i) => setTimeout(() => card.classList.add("signed"), 110 * i));
      setTimeout(() => root.classList.add("leaving"), 110 * cards.length + 260);
      setTimeout(() => { root.classList.remove("signing", "leaving"); cards.forEach((c) => c.classList.remove("signed")); finish(); }, 110 * cards.length + 620);
    }
    function onKey(e) {
      if (root.hidden || root.classList.contains("signing")) return;
      const typing = e.target.tagName === "INPUT";
      if (e.key === "Enter" && !e.target.closest("button")) { e.preventDefault(); e.stopPropagation(); signOn(); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); root.hidden = true; done(null); }
      else if (!typing && (e.key === "r" || e.key === "R")) { e.preventDefault(); e.stopPropagation(); spin($("m-random")); randomiseAll(); }
      else e.stopPropagation(); // keep game hotkeys away while the manifest is open
    }
    document.addEventListener("keydown", onKey, true);
    $("m-go").onclick = signOn;
    $("m-back").onclick = () => { root.hidden = true; done(null); };
    $("m-random").onclick = (e) => { spin(e.currentTarget); randomiseAll(); };
  });
}
