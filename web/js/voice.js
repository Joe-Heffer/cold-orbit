// Voice barks: short spoken lines (generated with scripts/generate_voices.py) for the crew
// and guards, played during turn playback. anim.js decides who says which cue; this module
// loads the clips listed in audio/voice/manifest.json on the first click or key press and
// plays one bark at a time, so a busy beat does not turn into babble. The on/off choice is
// remembered between visits.

const STORE = "perihelion.voice";
const GAIN = 0.9;
// Higher wins when two barks want the same moment.
const PRIORITY = { killed: 6, wounded: 5, objective: 4, kill: 3, alarm: 3, spotted: 2, heard: 1, ability: 1 };

function loadOn() {
  try { return JSON.parse(localStorage.getItem(STORE) || "{}").on !== false; } catch { return true; }
}
function saveOn(on) {
  try { localStorage.setItem(STORE, JSON.stringify({ on })); } catch { /* private mode */ }
}

export function initVoice({ button }) {
  let on = loadOn();
  let ctx = null;
  let master = null;
  let lines = {};                 // speaker -> cue -> [clip name]
  const buffers = new Map();
  const turns = new Map();        // speaker/cue -> next variant
  let loading = false;
  let busyUntil = 0;
  let current = null;             // { src, priority }

  async function prepare() {
    if (ctx || loading || !(window.AudioContext || window.webkitAudioContext)) return;
    loading = true;
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    master = ctx.createGain();
    master.gain.value = GAIN;
    master.connect(ctx.destination);
    try {
      const res = await fetch("audio/voice/manifest.json");
      if (res.ok) lines = await res.json();
    } catch { /* no manifest: stay silent */ }
    const names = Object.values(lines).flatMap((cues) => Object.values(cues).flat());
    await Promise.all(names.map(async (name) => {
      try {
        const res = await fetch(`audio/voice/${name}.mp3`);
        if (!res.ok) return;
        buffers.set(name, await ctx.decodeAudioData(await res.arrayBuffer()));
      } catch { /* a missing clip just stays silent */ }
    }));
  }

  function pick(speaker, cue) {
    const variants = (lines[speaker] || {})[cue];
    if (!variants || variants.length === 0) return null;
    const key = `${speaker}/${cue}`;
    const i = turns.get(key) || 0;
    turns.set(key, i + 1);
    return variants[i % variants.length];
  }

  function play(speaker, cue) {
    if (!on || !ctx) return;
    const pr = PRIORITY[cue] || 0;
    const now = ctx.currentTime;
    if (now < busyUntil && current && pr <= current.priority) return;
    const name = pick(speaker, cue);
    if (!name || !buffers.has(name)) return;
    if (ctx.state === "suspended") ctx.resume();
    if (current && now < busyUntil) { try { current.src.stop(); } catch { /* already ended */ } }
    const src = ctx.createBufferSource();
    src.buffer = buffers.get(name);
    src.connect(master);
    src.start();
    busyUntil = now + src.buffer.duration;
    current = { src, priority: pr };
  }

  function paint() {
    button.setAttribute("aria-pressed", String(on));
    button.classList.toggle("on", on);
    button.style.opacity = on ? "" : "0.45";
  }
  function toggle() {
    on = !on;
    saveOn(on);
    paint();
    if (on) prepare();
    else if (current) { try { current.src.stop(); } catch { /* already ended */ } }
  }

  button.addEventListener("click", toggle);
  const gesture = (ev) => {
    if (ev.target === button) return;
    if (on) prepare();
  };
  for (const type of ["pointerdown", "keydown"]) window.addEventListener(type, gesture, { passive: true });
  paint();
  return { play, toggle, get on() { return on; }, get loaded() { return buffers.size; } };
}
