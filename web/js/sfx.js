// Sound effects: short clips (generated with scripts/generate_sfx.py) played at the moment
// the matching event appears in the turn playback. Clips are fetched and decoded on the
// first click or key press, because browsers block audio before a gesture. The on/off
// choice is remembered between visits.

const STORE = "perihelion.sfx";
const GAIN = 0.7;

// Clip names; anim.js decides which events play which clip.
const CLIPS = [
  "shot", "overwatch_fired", "detonated", "hit", "killed", "door_changed", "door_jammed",
  "gravity_changed", "power_changed", "window_broken", "vacuum", "pipe_broken", "ignited",
  "ice_slid", "collided", "moved", "spotted", "noise", "objective", "mission_end",
];

function loadOn() {
  try { return JSON.parse(localStorage.getItem(STORE) || "{}").on !== false; } catch { return true; }
}
function saveOn(on) {
  try { localStorage.setItem(STORE, JSON.stringify({ on })); } catch { /* private mode */ }
}

export function initSfx({ button }) {
  let on = loadOn();
  let ctx = null;
  let master = null;
  const buffers = new Map();
  let loading = false;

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
    if (ctx.state === "suspended") ctx.resume();
    for (const [freq, vol, dur, type, delay = 0, glide] of UI[kind]) {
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

  function paint() {
    button.setAttribute("aria-pressed", String(on));
    button.classList.toggle("on", on);
    button.textContent = on ? "🔊" : "🔇";
  }
  function toggle() {
    on = !on;
    saveOn(on);
    paint();
    if (on) prepare();
  }

  button.addEventListener("click", toggle);
  const gesture = (ev) => {
    if (ev.target === button) return;
    if (on) prepare();
  };
  for (const type of ["pointerdown", "keydown"]) window.addEventListener(type, gesture, { passive: true });
  // a muted click on every HUD button press
  window.addEventListener("pointerdown", (ev) => {
    const b = ev.target.closest && ev.target.closest("button:not(:disabled)");
    if (b && b !== button) ui("button");
  }, { passive: true });
  paint();
  return { play, toggle, ui };
}
