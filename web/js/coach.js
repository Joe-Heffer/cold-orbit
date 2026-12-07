// First-game coaching tips overlay. Shown once per browser; resettable from How to play.

import { $, storage } from "./util.js";

const COACH_KEY = "cold-orbit.coach.v1";
const TIPS = [
  { at: "crew", text: "<b>Your crew.</b> Four mercenaries, each with a role. Click one, or press <kbd>Tab</kbd>. Green pips are health, blue dots are actions left this turn." },
  { at: "timeline", text: "<b>The timeline.</b> A turn has <b>3 beats</b>. Each crew member places <b>2 actions</b> on them. On each beat, everyone (guards too) acts <b>at the same time</b>." },
  { at: "stage", text: "<b>Click a lit square</b> to move there. <b>Click a guard</b> to shoot it. Hover first: the red line shows exactly what the shot would hit." },
  { at: "actions", text: "<b>Guards that move dodge plain shots.</b> Use <b>Overwatch</b> (<kbd>O</kbd>, or <kbd>Shift</kbd>-click) to cover a line: the first guard that walks into it is shot." },
  { at: "objective", text: "<b>Goal:</b> start the glowing green <b>drill</b> (stand next to it, <b>Use</b>), then get everyone back to the striped dock. Press <b>End turn</b> when your plan is set." },
  { at: "objective", text: "<b>Side jobs are optional.</b> A gold <b>salvage</b> cache or a purple <b>transmitter</b> point pays extra, but only if whoever does it gets out alive. Grab it, or cut your losses." },
];

export function initCoach() {
  const state = { i: 0, on: false };

  function show() {
    const el = $("coach");
    if (!state.on || state.i >= TIPS.length) {
      el.hidden = true;
      if (state.on) { state.on = false; storage.set(COACH_KEY, "1"); }
      return;
    }
    const tip = TIPS[state.i];
    el.innerHTML = `<div>${tip.text}</div><div class="row"><span class="n">Tip ${state.i + 1} of ${TIPS.length}</span><button id="c-skip">Skip tips</button><button class="primary" id="c-next">${state.i === TIPS.length - 1 ? "Let’s go" : "Next"}</button></div>`;
    el.hidden = false;
    const r = $(tip.at).getBoundingClientRect();
    const w = 340;
    let x, y;
    if (tip.at === "stage") { x = innerWidth / 2 - w / 2 - 150; y = innerHeight / 2 - 60; }
    else if (tip.at === "crew" || tip.at === "timeline") { x = r.left; y = r.top - el.offsetHeight - 12; }
    else if (tip.at === "actions") { x = r.left - w - 14; y = r.top; }
    else { x = r.left; y = r.bottom + 10; }
    el.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, x))}px`;
    el.style.top = `${Math.max(56, Math.min(innerHeight - 160, y))}px`;
    $("c-next").onclick = () => { state.i++; show(); };
    $("c-skip").onclick = () => { state.i = TIPS.length; show(); };
  }

  return {
    start() {
      if (storage.get(COACH_KEY)) return;
      state.on = true;
      state.i = 0;
      show();
    },
    event(what) {
      if (!state.on) return;
      if ((what === "selected" && state.i === 0) || (what === "placed" && state.i === 2)) { state.i++; show(); }
      if (what === "turn") { state.on = false; storage.set(COACH_KEY, "1"); $("coach").hidden = true; }
    },
    reset() {
      storage.remove(COACH_KEY);
      state.i = 0;
      state.on = true;
      show();
    },
  };
}
