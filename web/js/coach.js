// Coaching tips. The first game walks through six tips (shown once per browser). After that,
// one-off tips explain a situation the first time it comes up: a dodged shot, the first guard in sight,
// a wound and so on. Each tip links to its section of How to play. Both sets can be reset
// from How to play, and the one-off tips can be turned off.

import { $, storage } from "./util.js";
import { guideLink } from "./guide.js";

const COACH_KEY = "cold-orbit.coach.v1";
const SEEN_KEY = "cold-orbit.tips.v1";
const OFF_KEY = "cold-orbit.tips.off";

const TIPS = [
  { at: "crew", guide: "guide-basics", text: "<b>Your crew.</b> Four mercenaries, each with a role. Click one, or press <kbd>Tab</kbd>. Green pips are health, blue dots are actions left this turn." },
  { at: "timeline", guide: "guide-turn", text: "<b>The timeline.</b> A turn has <b>3 beats</b>. Each crew member places <b>2 actions</b> on them. On each beat, everyone (guards too) acts <b>at the same time</b>." },
  { at: "stage", guide: "guide-actions", text: "<b>Click a lit square</b> to move there. <b>Click a guard</b> to shoot it. Hover first: the red line shows exactly what the shot would hit." },
  { at: "actions", guide: "guide-shooting", text: "<b>Guards that move dodge plain shots.</b> Use <b>Overwatch</b> (<kbd>O</kbd>, or <kbd>Shift</kbd>-click) to cover a line: the first guard that walks into it is shot." },
  { at: "objective", guide: "guide-goal", text: "<b>Goal:</b> start the glowing green <b>drill</b> (stand next to it, <b>Use</b>). Starting it wins the mission. Press <b>End turn</b> when your plan is set." },
  { at: "objective", guide: "guide-goal", text: "<b>Side jobs are optional.</b> A gold <b>salvage</b> cache or a purple <b>transmitter</b> point pays extra, but only if whoever does it gets out alive. Do it before you start the drill, or leave it." },
];

// One-off tips, by id. `at` is the element the tip sits beside.
export const NOTICES = {
  dodge: { at: "mission-hud", guide: "guide-shooting", text: "<b>Dodged.</b> The guard walked off the square you aimed at on the same beat. Shoot guards that are standing still, or set <b>Overwatch</b> (<kbd>O</kbd>) across their path: it fires at the first guard that walks into the line." },
  guard: { at: "mission-hud", guide: "guide-stance", text: "<b>Guard in sight.</b> With a mouse, hover over it to see the red squares it could walk to this beat. If you can see it, it may see you: <b>Sneak</b> or <b>Crawl</b> to stay low, and crouch behind low walls to stay hidden from that side." },
  wounded: { at: "crew", guide: "guide-shooting", text: "<b>Wounded.</b> A wounded crew member has <b>1 action</b> a turn and dies to the next hit. Pull them back, or heal them with med foam if anyone carries it." },
  objective: { at: "objective", guide: "guide-goal", text: "<b>The drill is running.</b> On this job the mission ends once every survivor is back in the dock. The objective chip counts who is in." },
  defend: { at: "objective", guide: "guide-goal", text: "<b>You have been boarded.</b> This is your own ship. The boarders are making for the <b>helm</b>: if one of them works it, they have the ship. Down every boarder, or keep them off the helm until the last turn. Closed doors only slow them down." },
  hazard: { at: "mission-hud", guide: "guide-station", text: "<b>The station is a weapon.</b> You can see a window or a coolant pipe. Shoot a window to vent the room into space; burst a pipe for fog and ice. Keep your own crew clear." },
};

export function initCoach() {
  const state = { i: 0, on: false, notice: null, queue: [] };
  const seen = () => new Set(storage.getJson(SEEN_KEY, []));
  const markSeen = (id) => storage.setJson(SEEN_KEY, [...seen(), id]);
  const tipsOff = () => storage.get(OFF_KEY) === "1";

  function place(el, at) {
    const r = $(at).getBoundingClientRect();
    const w = 340;
    let x, y;
    if (at === "stage") { x = innerWidth / 2 - w / 2; y = innerHeight / 2 - 90; }
    else if (at === "crew" || at === "timeline" || at === "actions") { x = r.left; y = r.top - el.offsetHeight - 12; }
    else { x = r.left; y = r.bottom + 10; }
    el.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, x))}px`;
    el.style.top = `${Math.max(56, Math.min(innerHeight - 160, y))}px`;
  }

  function finishCoach() {
    state.on = false;
    storage.set(COACH_KEY, "1");
  }

  function show() {
    const el = $("coach");
    if (state.on && state.i >= TIPS.length) finishCoach();
    if (state.on) {
      const tip = TIPS[state.i];
      el.innerHTML = `<div>${tip.text} ${guideLink(tip.guide)}</div><div class="row"><span class="n">Tip ${state.i + 1} of ${TIPS.length}</span><button id="c-skip">Skip tips</button><button class="primary" id="c-next">${state.i === TIPS.length - 1 ? "Let’s go" : "Next"}</button></div>`;
      el.hidden = false;
      place(el, tip.at);
      $("c-next").onclick = () => { state.i++; show(); };
      $("c-skip").onclick = () => { state.i = TIPS.length; show(); };
      return;
    }
    state.notice = null;
    while (state.queue.length && !state.notice) {
      const id = state.queue.shift();
      if (!tipsOff() && !seen().has(id)) state.notice = id;
    }
    if (!state.notice) { el.hidden = true; return; }
    const n = NOTICES[state.notice];
    markSeen(state.notice);
    el.innerHTML = `<div>${n.text} ${guideLink(n.guide)}</div><div class="row"><span class="n">Tip</span><button id="c-off" title="Stop these tips. How to play can turn them back on.">Turn tips off</button><button class="primary" id="c-next">Got it</button></div>`;
    el.hidden = false;
    place(el, n.at);
    $("c-next").onclick = () => show();
    $("c-off").onclick = () => { storage.set(OFF_KEY, "1"); state.queue = []; show(); };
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
      if (what === "turn") { finishCoach(); if (!state.notice) $("coach").hidden = true; }
    },
    // Show the one-off tip `id` once, after the first-game tips and any tip already showing.
    notice(id) {
      if (!NOTICES[id] || tipsOff() || seen().has(id) || state.queue.includes(id) || state.notice === id) return;
      state.queue.push(id);
      if (!state.on && !state.notice) show();
    },
    // Show any tips that waited for the first-game tips or a turn to finish.
    flush() {
      if (!state.on && !state.notice && state.queue.length) show();
    },
    // True the first time it is asked about `id` (and tips are on); marks it seen.
    once(id) {
      if (tipsOff() || seen().has(id)) return false;
      markSeen(id);
      return true;
    },
    // Hide a one-off tip while the turn plays out (it stays seen).
    hide() {
      if (state.on) return;
      state.notice = null;
      $("coach").hidden = true;
    },
    reset() {
      storage.remove(COACH_KEY);
      storage.remove(SEEN_KEY);
      storage.remove(OFF_KEY);
      state.queue = [];
      state.notice = null;
      state.i = 0;
      state.on = true;
      show();
    },
  };
}
