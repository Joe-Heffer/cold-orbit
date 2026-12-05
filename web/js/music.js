// Background music: a shuffled playlist that loops, started by the first click or key press
// (browsers block autoplay). Mute and volume are remembered between visits.

const TRACKS = ["ice-and-static", "red-grit", "linked-moves"];
const STORE = "perihelion.music";
const DEFAULT_VOLUME = 0.4;
const FADE_MS = 1500;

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

export function initMusic({ button, slider }) {
  const el = new Audio();
  const ext = el.canPlayType('audio/ogg; codecs="opus"') ? "ogg" : "m4a";
  const order = shuffled(TRACKS);
  const s = load();
  let index = 0;
  let started = false;
  let fade = null; // animation frame id of the running fade

  const src = (i) => `audio/${order[i % order.length]}.${ext}`;
  const target = () => (s.muted ? 0 : s.volume);

  function fadeTo(volume, then) {
    cancelAnimationFrame(fade);
    const from = el.volume;
    const t0 = performance.now();
    const step = (now) => {
      const k = Math.min(1, (now - t0) / FADE_MS);
      el.volume = Math.min(1, Math.max(0, from + (volume - from) * k));
      if (k < 1) fade = requestAnimationFrame(step);
      else if (then) then();
    };
    fade = requestAnimationFrame(step);
  }

  function play() {
    el.play().catch(() => { /* still blocked: the next gesture retries */ started = false; });
  }
  function start() {
    if (started || s.muted) return;
    started = true;
    el.src = src(index);
    el.volume = 0;
    play();
    fadeTo(target());
  }

  function paint() {
    button.setAttribute("aria-pressed", String(!s.muted));
    button.classList.toggle("on", !s.muted);
    button.textContent = s.muted ? "♪̸" : "♪";
    slider.value = String(Math.round(s.volume * 100));
  }
  function toggle() {
    s.muted = !s.muted;
    save(s);
    paint();
    if (s.muted) fadeTo(0, () => el.pause());
    else if (!started) start();
    else { play(); fadeTo(target()); }
  }

  el.addEventListener("ended", () => { index = (index + 1) % order.length; el.src = src(index); play(); });
  el.addEventListener("error", () => {
    // A missing or undecodable file should not stop the rest of the playlist.
    if (!started) return;
    index = (index + 1) % order.length; el.src = src(index); play();
  });
  button.addEventListener("click", toggle);
  slider.addEventListener("input", () => {
    s.volume = slider.value / 100;
    if (s.volume > 0 && s.muted) { s.muted = false; paint(); if (!started) start(); else play(); }
    cancelAnimationFrame(fade);
    el.volume = target();
    save(s);
  });
  document.addEventListener("visibilitychange", () => {
    if (!started) return;
    if (document.hidden) el.pause();
    else if (!s.muted) play();
  });
  // The controls handle their own first press, so they do not also start the music.
  const gesture = (ev) => {
    if (ev.target === button || ev.target === slider) return;
    if (ev.type === "keydown" && ev.key.toLowerCase() === "p") return;
    start();
  };
  for (const type of ["pointerdown", "keydown"]) window.addEventListener(type, gesture, { passive: true });
  paint();
  return { toggle };
}
