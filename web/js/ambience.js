// Ambience for the campaign: the sound of living aboard the ship, built entirely from Web
// Audio (no files). A bed of ventilation, reactor thrum and thin air runs under the Solar
// System map and the station screens. Each faction's stations add a room tone on top, and
// hull, fuel and the throttle shape the bed. Random creaks and pings use Math.random: this is
// presentation only and never touches the engine's chance.
//
// It follows the sound-effects on/off choice (`isOn`, `onChange` from sfx.js), and the audio
// context is suspended while the campaign screen is closed so missions pay nothing for it.

const LEVEL = 0.25; // keep the ship bed beneath the campaign music
const THRUM = 0.055; // base reactor thrum gain, scaled up in flight and on hard burns
const FADE = 1.2; // seconds to bring the whole bed in or out
const PLACES = ["inner", "ares", "belt", "ring", "hulk"];

export function initAmbience({ isOn, onChange }) {
  const state = { active: false, place: "ship", hull: 1, fuel: 1, flying: false, burning: false };
  let ctx = null;
  let gesture = false;
  let nodes = null;
  let timer = null;
  let suspendTimer = null;

  function brownNoise(c) {
    const buf = c.createBuffer(1, c.sampleRate * 4, c.sampleRate);
    const d = buf.getChannelData(0);
    let last = 0;
    for (let i = 0; i < d.length; i++) {
      last = (last + 0.02 * (Math.random() * 2 - 1)) / 1.02;
      d[i] = last * 3.5;
    }
    return buf;
  }

  function build() {
    const c = ctx;
    const buf = brownNoise(c);
    const noise = () => {
      const s = c.createBufferSource();
      s.buffer = buf;
      s.loop = true;
      s.loopStart = Math.random() * 2; // so layers do not breathe in step
      s.start(0, s.loopStart);
      return s;
    };
    const gain = (v) => { const g = c.createGain(); g.gain.value = v; return g; };
    const filter = (type, f, q = 0.7) => { const x = c.createBiquadFilter(); x.type = type; x.frequency.value = f; x.Q.value = q; return x; };
    const osc = (type, f) => { const o = c.createOscillator(); o.type = type; o.frequency.value = f; o.start(); return o; };
    // A slow oscillator that moves `param` by +/- depth.
    const lfo = (param, rate, depth, type = "sine") => { const o = osc(type, rate); const g = gain(depth); o.connect(g); g.connect(param); return o; };

    const out = gain(0);
    out.connect(c.destination);
    const bed = gain(1); // scaled down aboard the derelict
    bed.connect(out);

    // Ventilation: brown noise through a low-pass that drifts.
    const vent = gain(0.3);
    const ventF = filter("lowpass", 420);
    noise().connect(ventF); ventF.connect(vent); vent.connect(bed);
    lfo(ventF.frequency, 0.07, 120);

    // Reactor thrum: three detuned partials whose loudness swells slowly.
    const thrum = gain(THRUM);
    thrum.connect(bed);
    const partials = [[50, "sine", 1], [75.4, "sine", 0.55], [100.3, "triangle", 0.25]].map(([f, type, level]) => {
      const o = osc(type, f);
      const g = gain(level);
      o.connect(g); g.connect(thrum);
      lfo(g.gain, 0.09 + level * 0.03, level * 0.35);
      return { o, base: f };
    });

    // Thin air: a faint hiss high in the band.
    const air = gain(0.018);
    const airHp = filter("highpass", 2500);
    const airLp = filter("lowpass", 7000);
    noise().connect(airHp); airHp.connect(airLp); airLp.connect(air); air.connect(bed);

    // The drive: a roar that only sounds in flight.
    const roar = gain(0);
    const roarF = filter("lowpass", 800);
    noise().connect(roarF); roarF.connect(roar); roar.connect(bed);

    // Room tones, one per place, each silent until the ship docks there.
    const rooms = {};
    const room = (name, build_) => { const g = gain(0); g.connect(out); build_(g); rooms[name] = g; };
    room("inner", (g) => { // soft airflow with a faint bright hum
      const f = filter("bandpass", 900, 0.6); noise().connect(f); f.connect(g);
      const h = gain(0.012); osc("sine", 440).connect(h); h.connect(g);
      lfo(f.frequency, 0.05, 150);
    });
    room("ares", (g) => { // low machinery with a slow pulse
      const f = filter("lowpass", 170); noise().connect(f);
      const pulse = gain(0.6); f.connect(pulse); pulse.connect(g);
      lfo(pulse.gain, 0.5, 0.35);
      const s = filter("lowpass", 140); osc("sawtooth", 55).connect(s); const sg = gain(0.05); s.connect(sg); sg.connect(g);
    });
    room("belt", (g) => { // a murmur of many voices: band-passed noise wobbling like formants
      const f = filter("bandpass", 700, 1.2); noise().connect(f);
      const m = gain(0.5); f.connect(m); m.connect(g);
      lfo(f.frequency, 0.31, 220);
      lfo(m.gain, 2.7, 0.18);
    });
    room("ring", (g) => { // heavy plant: a saw rumble and a low roll of noise
      const s = filter("lowpass", 120); osc("sawtooth", 41).connect(s); const sg = gain(0.08); s.connect(sg); sg.connect(g);
      const f = filter("lowpass", 90); noise().connect(f); const ng = gain(0.5); f.connect(ng); ng.connect(g);
    });
    room("hulk", (g) => { // two tones beating against each other, in near silence
      const a = gain(0.03); osc("sine", 61).connect(a); a.connect(g);
      const b = gain(0.025); osc("sine", 61.9).connect(b); b.connect(g);
    });

    nodes = { out, bed, vent, thrum, partials, air, roar, roarF, rooms };
  }

  // One-off sounds scattered through the bed.
  function envelope(node, t0, peak, attack, decay) {
    node.gain.setValueAtTime(0.0001, t0);
    node.gain.exponentialRampToValueAtTime(peak, t0 + attack);
    node.gain.exponentialRampToValueAtTime(0.0001, t0 + attack + decay);
  }
  function creak(t0) {
    const c = ctx;
    const s = c.createBufferSource();
    s.buffer = nodes.creakBuf || (nodes.creakBuf = (() => { const b = c.createBuffer(1, c.sampleRate, c.sampleRate); const d = b.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1; return b; })());
    const f = c.createBiquadFilter();
    f.type = "bandpass"; f.Q.value = 9;
    f.frequency.setValueAtTime(380 + Math.random() * 120, t0);
    f.frequency.exponentialRampToValueAtTime(120 + Math.random() * 40, t0 + 0.9);
    const g = c.createGain();
    envelope(g, t0, 0.07, 0.06, 0.9);
    s.connect(f); f.connect(g); g.connect(nodes.out);
    s.start(t0); s.stop(t0 + 1.2);
  }
  function ping(t0, f0) {
    const c = ctx;
    const o = c.createOscillator(); o.type = "sine"; o.frequency.value = f0;
    const g = c.createGain();
    envelope(g, t0, 0.03, 0.005, 1.6);
    o.connect(g); g.connect(nodes.out);
    o.start(t0); o.stop(t0 + 1.8);
  }
  function clank(t0) {
    const c = ctx;
    for (const f0 of [310, 463]) {
      const o = c.createOscillator(); o.type = "triangle"; o.frequency.value = f0 * (0.95 + Math.random() * 0.1);
      const g = c.createGain();
      envelope(g, t0, 0.04, 0.002, 0.35);
      o.connect(g); g.connect(nodes.out);
      o.start(t0); o.stop(t0 + 0.5);
    }
  }
  function tick(t0) { ping(t0, 1800 + Math.random() * 900); }

  function event() {
    if (!ctx || ctx.state !== "running" || !state.active) return;
    const t0 = ctx.currentTime + 0.05;
    const p = state.place;
    const r = Math.random();
    if (state.hull < 0.4 && r < 0.5) creak(t0);
    else if (p === "ring" || p === "ares") { if (r < 0.45) clank(t0); else if (r < 0.75) creak(t0); else tick(t0); }
    else if (p === "belt" || p === "inner") { if (r < 0.35) ping(t0, p === "belt" ? 740 : 1040); else if (r < 0.7) creak(t0); else tick(t0); }
    else if (p === "hulk") { if (r < 0.7) creak(t0); }
    else if (r < 0.55) creak(t0); else if (r < 0.8) ping(t0, 520 + Math.random() * 200); else tick(t0);
  }
  function schedule() {
    clearTimeout(timer);
    const worn = state.hull < 0.4 ? 0.5 : 1; // a damaged hull talks more
    const wait = (8000 + Math.random() * 17000) * worn;
    timer = setTimeout(() => { timer = null; event(); if (state.active) schedule(); }, wait);
  }

  // Bring the graph in line with `state`: levels ease with a time constant, never jump.
  function apply() {
    const on = isOn() && gesture && state.active;
    if (on && !ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      ctx = new AC();
      build();
    }
    if (!ctx) return;
    const now = ctx.currentTime;
    clearTimeout(suspendTimer);
    if (!on) {
      nodes.out.gain.setTargetAtTime(0, now, FADE / 3);
      clearTimeout(timer);
      timer = null;
      suspendTimer = setTimeout(() => { if (!state.active || !isOn()) ctx.suspend().catch(() => {}); }, FADE * 1500);
      return;
    }
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    const n = nodes;
    const worn = state.hull < 0.4 ? 0.9 + 0.1 * (state.hull / 0.4) : 1; // thrum sags as the hull fails
    const drive = state.flying ? (state.burning ? 1.12 : 1.05) : 1;
    for (const p of n.partials) p.o.frequency.setTargetAtTime(p.base * worn * drive, now, 1.2);
    n.thrum.gain.setTargetAtTime(THRUM * (state.flying ? (state.burning ? 2.2 : 1.5) : 1), now, 0.8);
    n.roar.gain.setTargetAtTime(state.flying ? (state.burning ? 0.22 : 0.05) : 0, now, 0.7);
    n.roarF.frequency.setTargetAtTime(state.burning ? 1400 : 700, now, 0.7);
    n.air.gain.setTargetAtTime(state.fuel < 0.25 ? 0.008 : 0.018, now, 2); // low fuel: the air thins
    n.bed.gain.setTargetAtTime(state.place === "hulk" ? 0.35 : 1, now, 1.2);
    for (const name of PLACES) n.rooms[name].gain.setTargetAtTime(state.place === name ? 0.6 : 0, now, 0.8);
    n.out.gain.setTargetAtTime(LEVEL, now, FADE / 3);
    if (timer === null) schedule();
  }

  // The first gesture lets the context start; later gestures resume it if the browser suspended it.
  const unlock = () => {
    if (!gesture) { gesture = true; apply(); }
    else if (ctx && ctx.state === "suspended" && state.active && isOn()) ctx.resume().catch(() => {});
  };
  for (const type of ["pointerdown", "keydown"]) window.addEventListener(type, unlock, { passive: true });
  onChange(() => apply());

  return {
    // Partial state: { active, place: "ship" | "inner" | "ares" | "belt" | "ring" | "hulk", hull, fuel (0 to 1), flying, burning }
    set(patch) {
      Object.assign(state, patch);
      if (!PLACES.includes(state.place)) state.place = "ship";
      apply();
    },
    get state() { return { ...state }; },
    get running() { return !!ctx && ctx.state === "running" && !!nodes && nodes.out.gain.value > 0.01; },
  };
}
