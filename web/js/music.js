// Background music: named scenes that cross-fade, started by the first click or key press
// (browsers block autoplay). Mute and volume are remembered between visits.
//
// The mission scene is a shuffled playlist of three tracks. The campaign scenes (the Solar
// System map, one per faction's stations, and the derelict) are looping pieces in
// audio/campaign/. A missing campaign file falls back to the map piece, then to the mission
// playlist, so the page is never silent for want of a file. See docs/campaign-audio.md.

import { storage } from "./util.js";

const TRACKS = ["ice-and-static", "red-grit", "linked-moves"];
const CAMPAIGN = "audio/campaign/";
const SCENES = {
  mission: TRACKS.map((t) => `audio/${t}`),
  extraction: ["audio/extraction"], // optional high-tension extraction track; falls back to mission
  title: [`${CAMPAIGN}title`], // the opening screen; falls back to the map piece
  map: [`${CAMPAIGN}map`],
  "faction-inner": [`${CAMPAIGN}inner`],
  "faction-ares": [`${CAMPAIGN}ares`],
  "faction-belt": [`${CAMPAIGN}belt`],
  "faction-ring": [`${CAMPAIGN}ring`],
  hulk: [`${CAMPAIGN}hulk`],
  intro: [`${CAMPAIGN}intro`], // the prologue (web/js/intro.js); falls back to the map piece
};
const STORE = "cold-orbit.music";
const DEFAULT_VOLUME = 0.4;
const SCENE_GAIN = { intro: 0.25 }; // keep the prologue underscore well under the spoken narration
const FADE_MS = 1500; // fade in at the start, and out on mute
const CROSS_MS = 3000; // cross-fade between scenes
const INTRO_FADE_MS = 800; // clear previous music quickly when the prologue starts
const BEAT_NOTES = [146.83, 174.61, 220.0]; // D3, F3, A3 — subtle 3-beat cadence
const COMBO_NOTES = [293.66, 440.0, 523.25, 659.25, 880.0]; // D minor 9th shimmer

const load = () => ({ muted: false, volume: DEFAULT_VOLUME, ...storage.getJson(STORE, {}) });
const save = (s) => storage.setJson(STORE, { muted: s.muted, volume: s.volume });
function shuffled(list) {
  const a = [...list];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}
const list = (x) => (Array.isArray(x) ? x : x ? [x] : []);

// Controls may be mirrored (the campaign screen has its own header): pass `buttons` and
// `sliders`, or the single `button` and `slider`.
export function initMusic({ button, slider, buttons, sliders }) {
  const btns = list(buttons || button);
  const sliderEls = list(sliders || slider);
  const players = [new Audio(), new Audio()];
  const ext = players[0].canPlayType('audio/ogg; codecs="opus"') ? "ogg" : "m4a";
  const playlists = { ...SCENES, mission: shuffled(SCENES.mission) };
  const place = Object.fromEntries(Object.keys(SCENES).map((k) => [k, 0])); // track index per scene
  const failed = new Set(); // scenes whose files would not load
  const s = load();
  const sceneOf = [null, null]; // the scene each player last carried
  let active = 0; // the player carrying the current scene
  let playing = "mission"; // the scene on that player
  let wanted = "mission"; // the scene the page last asked for
  let started = false;
  let errors = 0; // consecutive load errors inside one scene
  const mission = { phase: "plan", vacuum: false, powerOff: false, zeroG: false, extracting: false };
  let ctx = null;
  let fx = null; // Web Audio graph for reactive mission mix & stings
  let duckTimer = null;

  const sceneGain = (scene = wanted) => SCENE_GAIN[scene] ?? 1;
  const target = (scene = wanted) => (s.muted ? 0 : s.volume * sceneGain(scene));
  const src = (scene) => `${playlists[scene][place[scene] % playlists[scene].length]}.${ext}`;
  const isMissionScene = (scene) => scene === "mission" || scene === "extraction";

  // Route both <audio> players through a Web Audio graph so missions can shape EQ, level,
  // ducking and subtle atmospheric layers without extra audio files. Falls back quietly if
  // Web Audio is unavailable.
  function ensureFx() {
    if (fx || ctx) {
      if (ctx && ctx.state === "suspended" && !s.muted) ctx.resume().catch(() => {});
      return;
    }
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    try {
      ctx = new AC();
      if (ctx.state === "suspended" && !s.muted) ctx.resume().catch(() => {});
      const filter = ctx.createBiquadFilter();
      filter.type = "lowpass";
      filter.frequency.value = 20000;
      filter.Q.value = 0.7;

      const phaseGain = ctx.createGain();
      phaseGain.gain.value = 1;

      const duckGain = ctx.createGain();
      duckGain.gain.value = 1;

      for (const el of players) ctx.createMediaElementSource(el).connect(filter);
      filter.connect(phaseGain);
      phaseGain.connect(duckGain);
      duckGain.connect(ctx.destination);

      // Subtle synthesised mission layers (vacuum sub-rumble, zero-G shimmer) and tonal cues,
      // scaled by the user's music volume and muted together with the music.
      const bedGain = ctx.createGain();
      bedGain.gain.value = target();
      bedGain.connect(duckGain);

      const vacOsc = ctx.createOscillator();
      vacOsc.type = "sine";
      vacOsc.frequency.value = 48;
      const vacGain = ctx.createGain();
      vacGain.gain.value = 0;
      vacOsc.connect(vacGain);
      vacGain.connect(bedGain);
      vacOsc.start();

      const zeroGGain = ctx.createGain();
      zeroGGain.gain.value = 0;
      const zeroGFilter = ctx.createBiquadFilter();
      zeroGFilter.type = "bandpass";
      zeroGFilter.frequency.value = 920;
      zeroGFilter.Q.value = 1.2;
      const zeroGLfo = ctx.createOscillator();
      zeroGLfo.type = "sine";
      zeroGLfo.frequency.value = 0.16;
      const zeroGLfoDepth = ctx.createGain();
      zeroGLfoDepth.gain.value = 180;
      zeroGLfo.connect(zeroGLfoDepth);
      zeroGLfoDepth.connect(zeroGFilter.frequency);
      zeroGLfo.start();
      for (const [f, lv] of [[587.33, 0.55], [880.9, 0.45]]) {
        const o = ctx.createOscillator();
        o.type = "sine";
        o.frequency.value = f;
        const g = ctx.createGain();
        g.gain.value = lv;
        o.connect(g);
        g.connect(zeroGFilter);
        o.start();
      }
      zeroGFilter.connect(zeroGGain);
      zeroGGain.connect(bedGain);

      const cueBus = ctx.createGain();
      cueBus.gain.value = target();
      cueBus.connect(ctx.destination);

      fx = { filter, phaseGain, duckGain, bedGain, vacGain, zeroGGain, cueBus };
      applyMissionFx(0.05);
    } catch {
      ctx = null;
      fx = null;
    }
  }

  function applyMissionFx(tcOverride = null) {
    if (!ctx || !fx) return;
    const now = ctx.currentTime;
    const level = target();
    fx.bedGain.gain.setTargetAtTime(level, now, 0.12);
    fx.cueBus.gain.setTargetAtTime(level, now, 0.08);
    if (!isMissionScene(playing) || s.muted) {
      fx.filter.frequency.setTargetAtTime(20000, now, 0.35);
      fx.filter.Q.setTargetAtTime(0.7, now, 0.35);
      fx.phaseGain.gain.setTargetAtTime(1, now, 0.35);
      fx.vacGain.gain.setTargetAtTime(0, now, 0.3);
      fx.zeroGGain.gain.setTargetAtTime(0, now, 0.35);
      return;
    }
    let freq = 2200;
    let q = 0.7;
    let gain = 0.78;
    if (mission.phase === "watch") {
      freq = 18000;
      gain = mission.extracting ? 1.08 : 1.0;
    } else if (mission.phase === "end") {
      freq = 1100;
      gain = 0.6;
    }
    if (mission.powerOff) {
      gain *= 0.68;
      if (mission.phase === "plan") freq = Math.min(freq, 1500);
    }
    if (mission.vacuum) {
      freq = mission.phase === "watch" ? 650 : 420;
      q = 1.5;
      gain *= 0.85;
    }
    const tc = tcOverride ?? (mission.phase === "watch" || mission.vacuum ? 0.18 : 0.55);
    fx.filter.frequency.setTargetAtTime(freq, now, tc);
    fx.filter.Q.setTargetAtTime(q, now, tc);
    fx.phaseGain.gain.setTargetAtTime(gain, now, tc);
    fx.vacGain.gain.setTargetAtTime(mission.vacuum ? 0.11 : 0, now, 0.35);
    fx.zeroGGain.gain.setTargetAtTime(mission.zeroG && !mission.vacuum ? 0.032 : 0, now, 0.6);
  }

  function setMissionState(patch) {
    Object.assign(mission, patch);
    applyMissionFx();
  }

  function duck(ms = 900, level = 0.55) {
    if (!ctx || !fx || s.muted || !started || !isMissionScene(playing)) return;
    const now = ctx.currentTime;
    fx.duckGain.gain.setTargetAtTime(level, now, 0.06);
    clearTimeout(duckTimer);
    duckTimer = setTimeout(() => {
      if (ctx && fx) fx.duckGain.gain.setTargetAtTime(1, ctx.currentTime, 0.25);
    }, ms);
  }

  function tone(freq, { type = "sine", start = 0, attack = 0.01, decay = 0.25, peak = 0.08, filterHz = null } = {}) {
    if (!ctx || !fx || s.muted || !started || ctx.state !== "running") return;
    const t0 = ctx.currentTime + start;
    const o = ctx.createOscillator();
    o.type = type;
    o.frequency.setValueAtTime(freq, t0);
    const g = ctx.createGain();
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(peak, t0 + attack);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + attack + decay);
    if (filterHz) {
      const f = ctx.createBiquadFilter();
      f.type = "lowpass";
      f.frequency.setValueAtTime(filterHz, t0);
      o.connect(f);
      f.connect(g);
    } else {
      o.connect(g);
    }
    g.connect(fx.cueBus);
    o.start(t0);
    o.stop(t0 + attack + decay + 0.05);
  }

  function onCommit() {
    if (!ctx || !fx || s.muted || !started || !isMissionScene(playing)) return;
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    const t0 = ctx.currentTime;
    const o = ctx.createOscillator();
    o.type = "triangle";
    o.frequency.setValueAtTime(73.42, t0);
    o.frequency.exponentialRampToValueAtTime(110.0, t0 + 0.28);
    const f = ctx.createBiquadFilter();
    f.type = "lowpass";
    f.frequency.setValueAtTime(280, t0);
    const g = ctx.createGain();
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(0.14, t0 + 0.06);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.42);
    o.connect(f); f.connect(g); g.connect(fx.cueBus);
    o.start(t0); o.stop(t0 + 0.48);
  }

  function onBeat(beatNum = 1) {
    if (!ctx || !fx || s.muted || !started || !isMissionScene(playing)) return;
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    const freq = BEAT_NOTES[(Math.max(1, beatNum) - 1) % BEAT_NOTES.length];
    tone(freq, { type: "sine", attack: 0.008, decay: 0.22, peak: 0.085 });
    tone(freq * 2, { type: "triangle", attack: 0.005, decay: 0.1, peak: 0.028, filterHz: 1400 });
  }

  function onCombo(depth = 2) {
    if (!ctx || !fx || s.muted || !started || !isMissionScene(playing)) return;
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    const count = depth >= 3 ? COMBO_NOTES.length : 4;
    for (let i = 0; i < count; i++) {
      tone(COMBO_NOTES[i], { type: "sine", start: i * 0.035, attack: 0.045, decay: 1.25, peak: 0.05 });
    }
  }

  function onExtraction() {
    mission.extracting = true;
    applyMissionFx();
    if (ctx && fx && !s.muted && started && isMissionScene(playing)) {
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
      for (const [i, f] of [146.83, 220.0, 293.66, 329.63].entries()) {
        tone(f, { type: i === 0 ? "triangle" : "sine", start: i * 0.06, attack: 0.05, decay: 1.6, peak: 0.065, filterHz: 2200 });
      }
    }
    setScene("extraction");
  }

  function fadeEl(el, volume, ms, then) {
    cancelAnimationFrame(el._fade);
    const from = el.volume;
    const t0 = performance.now();
    const step = (now) => {
      const k = Math.min(1, (now - t0) / ms);
      el.volume = Math.min(1, Math.max(0, from + (volume - from) * k));
      if (k < 1) el._fade = requestAnimationFrame(step);
      else if (then) then();
    };
    el._fade = requestAnimationFrame(step);
  }
  // Only a refusal to autoplay means "try again at the next gesture"; a file that will not load
  // is the error handler's business.
  const play = (el) => el.play().catch((err) => { if (err && err.name === "NotAllowedError" && el === players[active]) started = false; });

  // A scene that cannot load gives way to the map piece, then to the mission playlist.
  // Extraction falls straight back to the mission playlist rather than the campaign map.
  function resolve(scene) {
    if (!SCENES[scene]) scene = "map";
    if (!failed.has(scene)) return scene;
    if (scene === "extraction") return "mission";
    if (scene !== "map" && !failed.has("map")) return "map";
    return "mission";
  }

  function enter(scene, ms) {
    const prev = players[active];
    const next = players[1 - active];
    active = 1 - active;
    playing = scene;
    errors = 0;
    if (ctx && ctx.state === "suspended" && !s.muted) ctx.resume().catch(() => {});
    applyMissionFx();
    // The scene we are returning to is still sounding (a piece failed to load, or the player
    // changed their mind mid-fade): bring it back rather than restarting it.
    if (sceneOf[active] === scene && !next.paused && !next.error) {
      cancelAnimationFrame(next._fade);
      fadeEl(next, target(), ms);
      if (!prev.paused) fadeEl(prev, 0, ms, () => prev.pause());
      return;
    }
    sceneOf[active] = scene;
    next.loop = scene !== "mission" && playlists[scene].length === 1;
    next.src = src(scene);
    next.volume = 0;
    play(next);
    fadeEl(next, target(), ms);
    if (!prev.paused) fadeEl(prev, 0, ms, () => prev.pause());
  }

  function setScene(name) {
    const prevGain = sceneGain(wanted);
    wanted = SCENES[name] ? name : "map";
    if (!started || s.muted) return; // start() and unmuting pick up `wanted`
    if (ctx && ctx.state === "suspended") ctx.resume().catch(() => {});
    const scene = resolve(wanted);
    const ms = wanted === "intro" ? INTRO_FADE_MS : CROSS_MS;
    if (scene !== playing) enter(scene, ms);
    else {
      if (players[active].paused && players[active].src && !players[active].error) {
        play(players[active]);
        fadeEl(players[active], target(), ms);
      } else if (sceneGain(wanted) !== prevGain) {
        fadeEl(players[active], target(), ms);
      }
      applyMissionFx();
    }
  }

  function start() {
    if (started || s.muted) return;
    started = true;
    ensureFx();
    const scene = resolve(wanted);
    if (scene === playing && players[active].src && !players[active].error) { play(players[active]); fadeEl(players[active], target(), FADE_MS); applyMissionFx(); return; }
    enter(scene, FADE_MS);
  }

  // The player carrying the scene reports a track that ended or a file that will not load.
  function advance(el, isError = false) {
    if (el !== players[active] || !started) return;
    const files = playlists[playing];
    place[playing] = (place[playing] + 1) % files.length;
    if (isError && ++errors >= files.length && playing !== "mission") {
      failed.add(playing);
      enter(resolve(wanted), CROSS_MS);
      return;
    }
    el.src = src(playing);
    play(el);
  }
  for (const el of players) {
    el.addEventListener("ended", () => { errors = 0; advance(el, false); });
    el.addEventListener("error", () => {
      if (el !== players[active] || !started) return;
      if (playing === "mission" && ++errors > playlists.mission.length) return; // every track failed: give up quietly
      if (playing === "mission") { place.mission = (place.mission + 1) % playlists.mission.length; el.src = src("mission"); play(el); return; }
      advance(el, true);
    });
  }

  function paint() {
    for (const b of btns) {
      b.setAttribute("aria-pressed", String(!s.muted));
      b.classList.toggle("on", !s.muted);
      b.textContent = s.muted ? "♪̸" : "♪";
    }
    for (const sl of sliderEls) sl.value = String(Math.round(s.volume * 100));
  }
  function toggle() {
    s.muted = !s.muted;
    save(s);
    paint();
    if (s.muted) {
      for (const el of players) if (!el.paused) fadeEl(el, 0, FADE_MS, () => el.pause());
      applyMissionFx();
    } else if (!started) start();
    else {
      ensureFx();
      const scene = resolve(wanted);
      if (scene !== playing) enter(scene, FADE_MS);
      else { play(players[active]); fadeEl(players[active], target(), FADE_MS); applyMissionFx(); }
    }
  }

  for (const b of btns) b.addEventListener("click", toggle);
  for (const sl of sliderEls) {
    sl.addEventListener("input", () => {
      s.volume = sl.value / 100;
      if (s.volume > 0 && s.muted) { s.muted = false; paint(); if (!started) start(); else toggleOn(); }
      const el = players[active];
      cancelAnimationFrame(el._fade);
      el.volume = target();
      applyMissionFx(0.05);
      save(s);
      paint();
    });
  }
  function toggleOn() {
    ensureFx();
    const scene = resolve(wanted);
    if (scene !== playing) enter(scene, FADE_MS);
    else { play(players[active]); applyMissionFx(); }
  }
  document.addEventListener("visibilitychange", () => {
    if (!started) return;
    const el = players[active];
    if (document.hidden) {
      el.pause();
      if (ctx && ctx.state === "running") ctx.suspend().catch(() => {});
    } else if (!s.muted) {
      if (ctx && ctx.state === "suspended") ctx.resume().catch(() => {});
      play(el);
    }
  });
  // The controls handle their own first press, so they do not also start the music.
  const gesture = (ev) => {
    if (btns.includes(ev.target) || sliderEls.includes(ev.target)) return;
    if (ev.type === "keydown" && ev.key.toLowerCase() === "p") return;
    if (!started) return start();
    if (s.muted) return;
    if (ctx && ctx.state === "suspended") ctx.resume().catch(() => {});
    const el = players[active];
    if (el.paused && el.src && !el.error) {
      play(el);
      if (el.volume === 0) fadeEl(el, target(), FADE_MS);
    }
  };
  for (const type of ["pointerdown", "keydown"]) window.addEventListener(type, gesture, { passive: true });
  paint();
  return {
    toggle,
    setScene,
    hasScene: (name) => Boolean(SCENES[name]),
    setMissionState,
    duck,
    onCommit,
    onBeat,
    onCombo,
    onExtraction,
    get scene() { return playing; },
    get wanted() { return wanted; },
    get failed() { return [...failed]; },
    get missionState() { return { ...mission }; },
  };
}
