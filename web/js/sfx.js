// Sound effects: short clips (generated with scripts/generate_sfx.py) played at the moment
// the matching event appears in the turn playback. Clips are fetched and decoded on the
// first click or key press, because browsers block audio before a gesture. The on/off
// choice is remembered between visits.

import { storage } from "./util.js";

const STORE = "cold-orbit.sfx";
const LEGACY_STORE = "perihelion.sfx";
const GAIN = 0.7;
const BED_LEVEL = 0.35;

// Clip names; anim.js decides which events play which clip.
const CLIPS = [
  "shot", "shot_missed", "aimed", "wounded", "overwatch_burst", "overwatch_fired", "detonated", "hit", "killed", "door_changed", "door_jammed",
  "gravity_changed", "power_changed", "window_broken", "vacuum", "pipe_broken", "ignited",
  "ice_slid", "collided", "moved", "spotted", "noise", "objective", "mission_end",
  "stance_changed", "treated", "thrown", "charge_planted",
  // Optional campaign clips (scripts/generate_sfx.py). Each has a synthesised stand-in below,
  // used while the clip is absent.
  "campaign_ignition", "campaign_arrive", "campaign_load",
];

const loadOn = () => (storage.getJson(STORE) ?? storage.getJson(LEGACY_STORE, {})).on !== false;
const saveOn = (on) => storage.setJson(STORE, { on });

// Campaign cues, synthesised: [frequency, volume, seconds, wave, delay, glide-to] tones, plus
// optional noise washes [volume, seconds, filter, from Hz, to Hz, delay, Q]. A cue may name a
// clip that replaces it once loaded. Softer and more metallic than the mission ticks.
const CAMPAIGN = {
  map_hover: { tones: [[1400, 0.02, 0.035, "sine"], [2100, 0.01, 0.03, "triangle"]] },
  map_select: { tones: [[330, 0.07, 0.09, "sine", 0, 495], [990, 0.03, 0.12, "triangle", 0.02]] },
  plot: { tones: [[620, 0.05, 0.07, "sine"], [930, 0.05, 0.1, "sine", 0.06], [1240, 0.03, 0.12, "triangle", 0.12]] },
  confirm: { tones: [[520, 0.06, 0.08, "sine"], [780, 0.06, 0.1, "sine", 0.07], [1040, 0.04, 0.14, "sine", 0.14]] },
  buy: { tones: [[780, 0.05, 0.07, "sine"], [520, 0.05, 0.1, "sine", 0.07]] },
  sell: { tones: [[520, 0.05, 0.07, "sine"], [780, 0.05, 0.1, "sine", 0.07], [1560, 0.03, 0.12, "triangle", 0.12]] },
  refuel: { noise: [[0.16, 1.1, "bandpass", 300, 1800, 0, 1.2]] },
  load: { clip: "campaign_load", tones: [[110, 0.25, 0.18, "sine", 0, 55]], noise: [[0.06, 0.05, "lowpass", 600, 300, 0, 0.7]] },
  ignition: { clip: "campaign_ignition", tones: [[90, 0.28, 0.5, "sine", 0, 40]], noise: [[0.12, 1.2, "lowpass", 200, 1200, 0, 0.7]] },
  ignition_burn: { clip: "campaign_ignition", tones: [[80, 0.38, 0.7, "sine", 0, 32]], noise: [[0.22, 1.4, "lowpass", 220, 1800, 0, 0.7]] },
  arrive: { clip: "campaign_arrive", tones: [[70, 0.3, 0.35, "sine", 0, 40], [1800, 0.04, 0.02, "square", 0.35], [1300, 0.05, 0.03, "square", 0.5]] },
  // Ship engagements (B1 to B14).
  battle_fire: { tones: [[140, 0.2, 0.18, "sawtooth", 0, 60]], noise: [[0.12, 0.25, "lowpass", 1800, 200, 0, 0.8]] },
  battle_hit: { tones: [[90, 0.3, 0.3, "square", 0, 40]], noise: [[0.25, 0.5, "lowpass", 2400, 120, 0, 0.6]] },
  battle_scram: { tones: [[880, 0.08, 0.15, "square"], [660, 0.08, 0.15, "square", 0.2], [880, 0.08, 0.15, "square", 0.4], [660, 0.08, 0.15, "square", 0.6]] },
  battle_lock: { tones: [[740, 0.06, 0.07, "sine"], [1110, 0.08, 0.11, "triangle", 0.07]] },
  battle_jam: { tones: [[420, 0.05, 0.22, "sawtooth", 0, 220]], noise: [[0.1, 0.24, "bandpass", 1400, 500, 0, 2.5]] },
  battle_brace: { tones: [[130, 0.16, 0.22, "triangle", 0, 95]], noise: [[0.08, 0.16, "lowpass", 650, 280, 0, 0.9]] },
  battle_vent: { noise: [[0.16, 0.42, "bandpass", 1600, 420, 0, 1.4]] },
  battle_system_hit: { tones: [[520, 0.09, 0.08, "sawtooth", 0, 180], [310, 0.09, 0.12, "square", 0.07, 120]] },
  battle_burn: { tones: [[95, 0.15, 0.25, "sine", 0, 55]], noise: [[0.1, 0.3, "lowpass", 700, 250, 0, 0.8]] },
  battle_win: { tones: [[392, 0.08, 0.14, "triangle"], [523, 0.09, 0.22, "triangle", 0.12], [659, 0.1, 0.35, "sine", 0.24]] },
  battle_escape: { tones: [[260, 0.08, 0.22, "sine", 0, 520], [520, 0.06, 0.28, "triangle", 0.12, 780]] },
  // Encounter stings by family.
  sting_hostile: { tones: [[220, 0.1, 0.18, "sawtooth"], [220, 0.1, 0.18, "sawtooth", 0.28], [165, 0.12, 0.5, "sawtooth", 0.56]] },
  sting_neutral: { tones: [[660, 0.07, 0.15, "sine"], [880, 0.07, 0.3, "sine", 0.18]] },
  sting_eerie: { tones: [[330, 0.06, 1.4, "sine"], [338, 0.06, 1.4, "sine"], [497, 0.03, 1.2, "triangle", 0.2]], noise: [[0.05, 1.4, "bandpass", 500, 2400, 0, 2]] },
};
const FAMILY = {
  raiders: "hostile", gunship: "hostile", boarders: "hostile", corsair: "hostile",
  customs: "neutral", smugglers: "neutral", beacon: "neutral", debris: "neutral",
  silent: "eerie", storm: "eerie", leak: "eerie", stowaway: "eerie", picket: "eerie",
};

export function initSfx({ button, buttons }) {
  const btns = [].concat(buttons || button);
  const listeners = [];
  let on = loadOn();
  let ctx = null;
  let master = null;
  const buffers = new Map();
  let loading = false;
  let bedWanted = false;
  let bed = null; // { src, gain } while the corridor loop runs
  let bedBuffer = null;

  async function prepare() {
    if (ctx || loading || !(window.AudioContext || window.webkitAudioContext)) return;
    loading = true;
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    master = ctx.createGain();
    master.gain.value = GAIN;
    master.connect(ctx.destination);
    await Promise.all(CLIPS.map(async (name) => {
      try {
        const res = await fetch(`audio/sfx/${name}.mp3`);
        if (!res.ok) return;
        buffers.set(name, await ctx.decodeAudioData(await res.arrayBuffer()));
      } catch { /* a missing clip just stays silent */ }
    }));
    try {
      const res = await fetch("audio/mission_bed.mp3");
      if (res.ok) bedBuffer = await ctx.decodeAudioData(await res.arrayBuffer());
    } catch { /* no bed: missions stay quiet */ }
    bedSync();
  }

  // The corridor loop under missions: a quiet station bed. The campaign has its own ambience.
  function bedSync() {
    if (!ctx || !bedBuffer) return;
    const want = on && bedWanted;
    if (want && !bed) {
      if (ctx.state === "suspended") ctx.resume();
      const src = ctx.createBufferSource();
      const gain = ctx.createGain();
      src.buffer = bedBuffer;
      src.loop = true;
      gain.gain.setValueAtTime(0.0001, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(BED_LEVEL, ctx.currentTime + 1.5);
      src.connect(gain);
      gain.connect(master);
      src.start();
      bed = { src, gain };
    } else if (!want && bed) {
      const { src, gain } = bed;
      bed = null;
      gain.gain.setTargetAtTime(0, ctx.currentTime, 0.3);
      src.stop(ctx.currentTime + 1.5);
    }
  }
  function setBed(active) {
    bedWanted = active;
    bedSync();
  }

  function play(name) {
    if (!on || !ctx || !buffers.has(name)) return;
    if (ctx.state === "suspended") ctx.resume();
    const src = ctx.createBufferSource();
    src.buffer = buffers.get(name);
    src.connect(master);
    src.start();
  }

  // Interface ticks, synthesised (no clip files): short enough to read as touch, not sound.
  let lastHover = 0;
  const UI = {
    hover: [[2000, 0.035, 0.012, "triangle"]],
    place: [[620, 0.12, 0.05, "square", 0], [930, 0.09, 0.06, "square", 0.035]],
    select: [[440, 0.08, 0.08, "sine", 0, 660]],
    deny: [[140, 0.12, 0.12, "sawtooth"], [110, 0.1, 0.1, "sawtooth", 0.06]],
    button: [[1200, 0.05, 0.02, "triangle"]],
  };
  function ui(kind) {
    if (!on || !ctx || !UI[kind]) return;
    if (kind === "hover") {
      const t = performance.now();
      if (t - lastHover < 40) return;
      lastHover = t;
    }
    tones(UI[kind]);
  }

  function tones(list) {
    if (ctx.state === "suspended") ctx.resume();
    for (const [freq, vol, dur, type, delay = 0, glide] of list) {
      const t0 = ctx.currentTime + delay;
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, t0);
      if (glide) osc.frequency.exponentialRampToValueAtTime(glide, t0 + dur);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(vol, t0 + 0.002);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      osc.connect(g);
      g.connect(master);
      osc.start(t0);
      osc.stop(t0 + dur + 0.02);
    }
  }

  // A filtered noise wash that swells and fades: engines, fuel flowing, a thump's body.
  let noiseBuf = null;
  function wash(list) {
    if (!noiseBuf) {
      noiseBuf = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
      const d = noiseBuf.getChannelData(0);
      for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    }
    for (const [vol, dur, type, from, to, delay = 0, q = 1] of list) {
      const t0 = ctx.currentTime + delay;
      const src = ctx.createBufferSource();
      src.buffer = noiseBuf;
      src.loop = true;
      const f = ctx.createBiquadFilter();
      f.type = type;
      f.Q.value = q;
      f.frequency.setValueAtTime(from, t0);
      f.frequency.exponentialRampToValueAtTime(to, t0 + dur);
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(vol, t0 + Math.min(0.3, dur * 0.35));
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      src.connect(f);
      f.connect(g);
      g.connect(master);
      src.start(t0);
      src.stop(t0 + dur + 0.05);
    }
  }

  // Campaign cues. `name` is a CAMPAIGN key, or "sting" with an encounter id as the second argument.
  function campaign(name, card) {
    if (name === "sting") name = `sting_${FAMILY[card] || "neutral"}`;
    const cue = CAMPAIGN[name];
    if (!on || !ctx || !cue) return;
    if (name === "map_hover") {
      const t = performance.now();
      if (t - lastHover < 60) return;
      lastHover = t;
    }
    if (cue.clip && buffers.has(cue.clip)) return play(cue.clip);
    if (cue.tones) tones(cue.tones);
    if (cue.noise) wash(cue.noise);
  }

  function paint() {
    for (const b of btns) {
      b.setAttribute("aria-pressed", String(on));
      b.classList.toggle("on", on);
      b.textContent = on ? "🔊" : "🔇";
    }
  }
  function toggle() {
    on = !on;
    saveOn(on);
    paint();
    if (on) prepare();
    bedSync();
    for (const fn of listeners) fn(on);
  }

  for (const b of btns) b.addEventListener("click", toggle);
  const gesture = (ev) => {
    if (btns.includes(ev.target)) return;
    if (on) prepare();
  };
  for (const type of ["pointerdown", "keydown"]) window.addEventListener(type, gesture, { passive: true });
  // a muted click on every HUD button press
  window.addEventListener("pointerdown", (ev) => {
    const b = ev.target.closest && ev.target.closest("button:not(:disabled)");
    if (b && !btns.includes(b)) ui("button");
  }, { passive: true });
  paint();
  return {
    play, toggle, ui, campaign, bed: setBed,
    isOn: () => on,
    // The ambience follows the same on/off choice: it is told when it changes.
    onChange: (fn) => listeners.push(fn),
  };
}
