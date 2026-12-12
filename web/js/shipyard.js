// The ship screen: the freighter's concept sheet with a panel to name her and pick her hull
// paint, trim and livery. Presentation only. It opens before the crew manifest on a new
// campaign, and from the Solar System view to rename or repaint the ship (a Repaint action).

import { reducedMotion } from "./feel.js";
import { SHIP_NAMES } from "./portrait.js";
import { onSheetTheme } from "./sheet.js";
import { initShipSheet } from "./ship_sheet.js";
import { HULLS, LIVERIES, TRIMS, randomShipLook, shipLook } from "./ship_look.js";
import { $, esc } from "./util.js";

const NAME_MAX = 24;
let sheet = null;

// Opens the ship screen and resolves with {name, look}, or null if the player goes back.
// mode "new" leads on to the crew manifest; "refit" saves changes to a ship already flying.
export function openShipyard({ name, look, mode = "new", fallback = "Kittiwake" } = {}) {
  const root = $("shipyard");
  const Y = { name: name || fallback, look: shipLook(look) };
  const swatches = (key, list) => list.map((c, i) => `
        <button class="swatch" data-${key}="${i}" style="--sw:${c.colour}" title="${esc(c.name)}" aria-label="${esc(c.name)}" aria-pressed="false"></button>`).join("");

  const panel = $("yard-panel");
  panel.innerHTML = `
      <div class="k" id="yard-title">${mode === "new" ? "Your ship" : "Ship"}</div>
      <label class="yard-name">
        <input id="y-name" maxlength="${NAME_MAX}" spellcheck="false" aria-label="Ship name">
        <button class="dice" id="y-name-dice" title="Another name" aria-label="Another name">🎲</button>
      </label>
      <p class="small muted">Light freighter, second-hand, still owed on. Give her a name and a coat of paint.</p>
      <div class="yard-row"><span class="yard-label">Hull <b data-show="hull"></b></span><div class="swatches">${swatches("hull", HULLS)}</div></div>
      <div class="yard-row"><span class="yard-label">Trim <b data-show="trim"></b></span><div class="swatches">${swatches("trim", TRIMS)}</div></div>
      <div class="yard-row"><span class="yard-label">Livery</span><div class="liveries">${LIVERIES.map((l, i) => `
        <button data-livery="${i}" aria-pressed="false">${esc(l)}</button>`).join("")}</div></div>
      <div class="yard-foot">
        <button id="y-back" title="${mode === "new" ? "Back to the title" : "Close without changes"} (Esc)">Back</button>
        <button id="y-random" title="Random name and paint (R)">🎲</button>
        <button id="y-go" class="primary" title="${mode === "new" ? "On to the crew manifest" : "Save the name and paint"} (Enter)">${mode === "new" ? "Crew manifest ▶" : "Save"}</button>
      </div>`;

  root.hidden = false;
  root.classList.remove("leaving");
  if (!sheet) sheet = initShipSheet($("yard-canvas"));
  else sheet.resize();
  const offTheme = onSheetTheme(() => sheet.setLook(Y.look, Y.name));

  const spin = (btn) => { if (!btn || reducedMotion()) return; btn.classList.remove("spin"); void btn.offsetWidth; btn.classList.add("spin"); };
  function show(redraw = true) {
    $("y-name").value = Y.name;
    for (const b of panel.querySelectorAll("[data-hull]")) b.setAttribute("aria-pressed", String(+b.dataset.hull === Y.look.hull));
    for (const b of panel.querySelectorAll("[data-trim]")) b.setAttribute("aria-pressed", String(+b.dataset.trim === Y.look.trim));
    for (const b of panel.querySelectorAll("[data-livery]")) b.setAttribute("aria-pressed", String(+b.dataset.livery === Y.look.livery));
    panel.querySelector('[data-show="hull"]').textContent = HULLS[Y.look.hull].name;
    panel.querySelector('[data-show="trim"]').textContent = TRIMS[Y.look.trim].name;
    if (redraw) sheet.setLook(Y.look, Y.name);
  }
  const newName = () => {
    const pool = SHIP_NAMES.filter((n) => n !== Y.name);
    Y.name = pool[Math.floor(Math.random() * pool.length)];
  };
  panel.querySelectorAll("[data-hull]").forEach((b) => (b.onclick = () => { Y.look.hull = +b.dataset.hull; show(); }));
  panel.querySelectorAll("[data-trim]").forEach((b) => (b.onclick = () => { Y.look.trim = +b.dataset.trim; show(); }));
  panel.querySelectorAll("[data-livery]").forEach((b) => (b.onclick = () => { Y.look.livery = +b.dataset.livery; show(); }));
  let typed = 0;
  $("y-name").oninput = (e) => {
    Y.name = e.target.value;
    clearTimeout(typed);
    typed = setTimeout(() => sheet.setLook(Y.look, Y.name), 200); // the title block shows the name
  };
  $("y-name-dice").onclick = (e) => { spin(e.currentTarget); newName(); show(); };
  const randomise = () => { newName(); Y.look = randomShipLook(); show(); };

  show();
  sheet.start();
  $("y-go").focus();

  return new Promise((resolve) => {
    const done = (value) => {
      document.removeEventListener("keydown", onKey, true);
      offTheme();
      sheet.stop();
      root.hidden = true;
      resolve(value);
    };
    const confirm = () => done({ name: Y.name.split(/\s+/).join(" ").trim().slice(0, NAME_MAX) || fallback, look: { ...Y.look } });
    function onKey(e) {
      if (root.hidden) return;
      const typing = e.target.tagName === "INPUT";
      if (e.key === "Enter" && !e.target.closest("button")) { e.preventDefault(); e.stopPropagation(); confirm(); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(null); }
      else if (!typing && (e.key === "r" || e.key === "R")) { e.preventDefault(); e.stopPropagation(); spin($("y-random")); randomise(); }
      else e.stopPropagation(); // keep game hotkeys away while the ship screen is open
    }
    document.addEventListener("keydown", onKey, true);
    $("y-go").onclick = confirm;
    $("y-back").onclick = () => done(null);
    $("y-random").onclick = (e) => { spin(e.currentTarget); randomise(); };
  });
}
