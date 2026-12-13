// Loading screen: intercepted transmissions, lore fragments and tactical ethos shown
// while Pyodide and the rules engine start up. Presentation only.

import { storage } from "./util.js";

const ALPHA_SEEN_KEY = "cold-orbit.alpha.loading.v1";

export const INTERCEPTS = [
  {
    source: "TEST RANGE · BUILD NOTICE",
    meta: "ALPHA PLAYTEST",
    tag: "Alpha",
    tone: "amber",
    text: "This is an early mechanics sandbox: rules, balance and stand-in art are all live targets. Hit Feedback after a mission — your replay tells us what worked and what broke.",
  },
  {
    source: "FLIGHT TEST · PLAYTEST BRIEF",
    meta: "HOW TO HELP",
    tag: "Playtest",
    tone: "amber",
    text: "We are testing five things: creative station combos, fair failures, turns under two minutes, no single dominant trick, and whether you want another go.",
  },
  {
    source: "UNCLAIMED BEACON · BELT",
    meta: "142.8 MHz · SOL+104",
    tag: "Anomaly",
    tone: "amber",
    text: "Colony ship Long Patience went silent forty years ago with eleven thousand sleepers aboard. Last week a belt relay logged three seconds of airlock cycling.",
  },
  {
    source: "SINGULARITY ARCHIVE",
    meta: "SEALED · REF 00-A",
    tag: "Lore",
    tone: "cyan",
    text: "A century after the machines woke up, their minds still run the reactors, the banks and the trade lanes. None of them has ever explained why.",
  },
  {
    source: "CREW BRIEF · HULL PROTOCOL",
    meta: "FIELD NOTE 04",
    tag: "Ethos",
    tone: "cyan",
    text: "Out here, the station itself is a weapon. A cracked window, a cut power bus, a dead spin-ring — vacuum does not care who holds the contract.",
  },
  {
    source: "CREW BRIEF · BEAT TIMING",
    meta: "FIELD NOTE 01",
    tag: "Ethos",
    tone: "cyan",
    text: "Both sides act on the same beat. A guard who steps out of the square dodges the shot — aim where they will stop, not where they were standing.",
  },
  {
    source: "INNER COMPACT · TYCHO",
    meta: "LEDGER NOTICE",
    tag: "Setting",
    tone: "cyan",
    text: "Out past the Moon, every breath you take was bought from someone. Flesh is only a starting point, and every upgrade is another loan.",
  },
  {
    source: "RING MINERS’ UNION · TITAN",
    meta: "HAIL · SATURN RING",
    tag: "Intercept",
    tone: "amber",
    text: "Saturn’s ice keeps the inner worlds alive, yet the crews who cut it lease their own air. Drill 9 has stopped answering Union hails.",
  },
  {
    source: "ARES DIRECTORATE · PHOBOS",
    meta: "ENCRYPTED · FLEET",
    tag: "Intercept",
    tone: "amber",
    text: "Phobos Yard builds the hulls everyone flies and locks its fleet schedules behind three-key ciphers. Someone at Ganymede has been selling copies.",
  },
  {
    source: "CREW BRIEF · ACOUSTICS",
    meta: "FIELD NOTE 07",
    tag: "Ethos",
    tone: "cyan",
    text: "In the dark, listening beats rushing. Every bootstep on steel carries through the bulkhead long before you see a muzzle flash.",
  },
  {
    source: "BELT FREE PORTS · CERES",
    meta: "OPEN BAND · DOCK 7",
    tag: "Setting",
    tone: "cyan",
    text: "Black-market chrome, pirated minds, stripped transponders — the Free Ports ask no questions, provided your credit clears before the lock opens.",
  },
  {
    source: "CREW BRIEF · ZERO-G",
    meta: "ENGINEER’S NOTE",
    tag: "Ethos",
    tone: "cyan",
    text: "Drop the spin gravity and everything loose keeps moving until it meets a wall. Useful for grenades; awkward if you forget your tether.",
  },
  {
    source: "COMPACT BROKER · LUNA",
    meta: "OFFER · UNSIGNED",
    tag: "Contract",
    tone: "amber",
    text: "The berth at Tycho Freeport is the last thing you own outright. Good pay, no questions — and a clause that says you never read the cargo.",
  },
  {
    source: "CREW BRIEF · COOLANT",
    meta: "HAZARD NOTICE",
    tag: "Ethos",
    tone: "cyan",
    text: "Burst a coolant pipe and the corridor vanishes in white fog and black ice. One spark in the wrong room turns frost into fire.",
  },
  {
    source: "CLINIC LOG · VESTA",
    meta: "CORONER’S NOTE",
    tag: "Setting",
    tone: "cyan",
    text: "Wired reflexes shave a tenth of a second off a draw. They do not help when someone vents the corridor behind you.",
  },
  {
    source: "CREW BRIEF · SURVIVAL",
    meta: "FIELD RULE",
    tag: "Ethos",
    tone: "cyan",
    text: "Four mercenaries, three beats, one plan. Skill out here is timing and nerve — never reflexes, and never a fair fight.",
  },
];

const CYCLE_MS = 7000;

function progressFor(msg, current) {
  const s = String(msg || "").toLowerCase();
  if (s.includes("python")) return Math.max(current, 28);
  if (s.includes("pydantic")) return Math.max(current, 56);
  if (s.includes("engine")) return Math.max(current, 82);
  if (s.includes("starting")) return Math.max(current, 72);
  return Math.min(92, Math.max(current + 12, 16));
}

function shuffleIndices(n) {
  const arr = Array.from({ length: n }, (_, i) => i);
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

export function initLoading() {
  const root = document.getElementById("loading");
  const card = document.getElementById("loading-intercept");
  const sourceEl = document.getElementById("li-source");
  const metaEl = document.getElementById("li-meta");
  const bodyEl = document.getElementById("li-body");
  const tagEl = document.getElementById("li-tag");
  const nextBtn = document.getElementById("li-next");
  const fillEl = document.getElementById("loading-fill");
  const textEl = document.getElementById("loading-text");

  let order = shuffleIndices(INTERCEPTS.length);
  if (!storage.get(ALPHA_SEEN_KEY)) {
    const alphaIdx = INTERCEPTS.findIndex((x) => x.source === "TEST RANGE · BUILD NOTICE");
    const pos = order.indexOf(alphaIdx);
    if (pos > 0) [order[0], order[pos]] = [order[pos], order[0]];
    storage.set(ALPHA_SEEN_KEY, "1");
  }
  let cursor = 0;
  let timer = 0;
  let pct = 12;

  function renderEntry(entry, animate = true) {
    if (!card || !entry) return;
    card.dataset.tone = entry.tone || "cyan";
    sourceEl.textContent = entry.source;
    metaEl.textContent = entry.meta;
    bodyEl.textContent = entry.text;
    tagEl.textContent = entry.tag;
    if (animate) {
      card.classList.remove("li-swap");
      void card.offsetWidth;
      card.classList.add("li-swap");
    }
  }

  function stopTimer() {
    if (timer) {
      clearInterval(timer);
      timer = 0;
    }
  }

  function startTimer() {
    stopTimer();
    if (!root || root.hidden || root.classList.contains("is-error")) return;
    timer = setInterval(() => next(), CYCLE_MS);
  }

  function next() {
    cursor++;
    if (cursor >= order.length) {
      const last = order[order.length - 1];
      order = shuffleIndices(INTERCEPTS.length);
      if (order.length > 1 && order[0] === last) {
        [order[0], order[1]] = [order[1], order[0]];
      }
      cursor = 0;
    }
    renderEntry(INTERCEPTS[order[cursor]], true);
    startTimer();
  }

  function setFill(value) {
    pct = Math.max(0, Math.min(100, value));
    if (fillEl) fillEl.style.width = `${pct}%`;
  }

  function progress(msg) {
    if (root) root.classList.remove("is-error");
    if (textEl && msg) textEl.textContent = msg;
    setFill(progressFor(msg, pct));
  }

  function error(msg) {
    stopTimer();
    if (root) root.classList.add("is-error");
    if (textEl) textEl.textContent = msg;
  }

  function show(msg) {
    if (!root) return;
    root.classList.remove("is-error");
    root.hidden = false;
    setFill(16);
    if (msg) progress(msg);
    next();
  }

  function hide() {
    stopTimer();
    setFill(100);
    if (root) root.hidden = true;
  }

  if (nextBtn) {
    nextBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      next();
    });
  }
  if (card) {
    card.addEventListener("click", () => next());
  }

  renderEntry(INTERCEPTS[order[cursor]], false);
  setFill(pct);
  startTimer();

  return {
    show,
    hide,
    progress,
    error,
    next,
    entries: INTERCEPTS,
    get current() { return INTERCEPTS[order[cursor]]; },
  };
}
