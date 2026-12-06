// Background music: named scenes that cross-fade, started by the first click or key press
// (browsers block autoplay). Mute and volume are remembered between visits.
//
// The mission scene is a shuffled playlist of three tracks. The campaign scenes (the Solar
// System map, one per faction's stations, and the derelict) are looping pieces in
// audio/campaign/. A missing campaign file falls back to the map piece, then to the mission
// playlist, so the page is never silent for want of a file. See docs/campaign-audio.md.

const TRACKS = ["ice-and-static", "red-grit", "linked-moves"];
const CAMPAIGN = "audio/campaign/";
const SCENES = {
  mission: TRACKS.map((t) => `audio/${t}`),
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
const FADE_MS = 1500; // fade in at the start, and out on mute
const CROSS_MS = 3000; // cross-fade between scenes

function load() {
  try { return { muted: false, volume: DEFAULT_VOLUME, ...JSON.parse(localStorage.getItem(STORE) || "{}") }; }
  catch { return { muted: false, volume: DEFAULT_VOLUME }; }
}
function save(s) {
  try { localStorage.setItem(STORE, JSON.stringify({ muted: s.muted, volume: s.volume })); } catch { /* private mode */ }
}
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

  const target = () => (s.muted ? 0 : s.volume);
  const src = (scene) => `${playlists[scene][place[scene] % playlists[scene].length]}.${ext}`;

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
  function resolve(scene) {
    if (!SCENES[scene]) scene = "map";
    if (!failed.has(scene)) return scene;
    if (scene !== "map" && !failed.has("map")) return "map";
    return "mission";
  }

  function enter(scene, ms) {
    const prev = players[active];
    const next = players[1 - active];
    active = 1 - active;
    playing = scene;
    errors = 0;
    // The scene we are returning to is still sounding (a piece failed to load, or the player
    // changed their mind mid-fade): bring it back rather than restarting it.
    if (sceneOf[active] === scene && !next.paused && !next.error) {
      cancelAnimationFrame(next._fade);
      fadeEl(next, target(), ms);
      fadeEl(prev, 0, ms, () => prev.pause());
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
    wanted = SCENES[name] ? name : "map";
    if (!started || s.muted) return; // start() and unmuting pick up `wanted`
    const scene = resolve(wanted);
    if (scene !== playing) enter(scene, CROSS_MS);
  }

  function start() {
    if (started || s.muted) return;
    started = true;
    const scene = resolve(wanted);
    if (scene === playing && players[active].src && !players[active].error) { play(players[active]); fadeEl(players[active], target(), FADE_MS); return; }
    enter(scene, FADE_MS);
  }

  // The player carrying the scene reports a file that will not load or a track that ended.
  function advance(el) {
    if (el !== players[active] || !started) return;
    const files = playlists[playing];
    place[playing] = (place[playing] + 1) % files.length;
    if (++errors >= files.length && playing !== "mission") {
      failed.add(playing);
      enter(resolve(wanted), CROSS_MS);
      return;
    }
    el.src = src(playing);
    play(el);
  }
  for (const el of players) {
    el.addEventListener("ended", () => { errors = 0; advance(el); });
    el.addEventListener("error", () => {
      if (el !== players[active] || !started) return;
      if (playing === "mission" && ++errors > playlists.mission.length) return; // every track failed: give up quietly
      if (playing === "mission") { place.mission = (place.mission + 1) % playlists.mission.length; el.src = src("mission"); play(el); return; }
      advance(el);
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
    } else if (!started) start();
    else {
      const scene = resolve(wanted);
      if (scene !== playing) enter(scene, FADE_MS);
      else { play(players[active]); fadeEl(players[active], target(), FADE_MS); }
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
      save(s);
      paint();
    });
  }
  function toggleOn() {
    const scene = resolve(wanted);
    if (scene !== playing) enter(scene, FADE_MS);
    else play(players[active]);
  }
  document.addEventListener("visibilitychange", () => {
    if (!started) return;
    const el = players[active];
    if (document.hidden) el.pause();
    else if (!s.muted) play(el);
  });
  // The controls handle their own first press, so they do not also start the music.
  const gesture = (ev) => {
    if (btns.includes(ev.target) || sliderEls.includes(ev.target)) return;
    if (ev.type === "keydown" && ev.key.toLowerCase() === "p") return;
    start();
  };
  for (const type of ["pointerdown", "keydown"]) window.addEventListener(type, gesture, { passive: true });
  paint();
  return {
    toggle,
    setScene,
    get scene() { return playing; },
    get wanted() { return wanted; },
    get failed() { return [...failed]; },
  };
}
