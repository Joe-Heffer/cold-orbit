// Game feel: small helpers that make input and impacts read as physical. Presentation
// only; nothing here touches game state.

const motionQuery = typeof matchMedia === "function" ? matchMedia("(prefers-reduced-motion: reduce)") : null;
export const reducedMotion = () => !!(motionQuery && motionQuery.matches);

// Exponential approach: frame-rate independent smoothing towards `target`.
export function approach(cur, target, rate, dtMs) {
  return target + (cur - target) * Math.exp(-rate * dtMs / 1000);
}

// Overshoot ease (0..1 -> 0..1 with a little bounce past 1).
export function backOut(k, s = 1.70158) {
  k = Math.min(1, Math.max(0, k)) - 1;
  return k * k * ((s + 1) * k + s) + 1;
}

// Small deterministic pseudo-random numbers from an integer seed, for effects that must look
// the same every time a beat is replayed or scrubbed.
export function hash01(n) {
  n = (n ^ 61) ^ (n >>> 16);
  n = Math.imul(n, 9) >>> 0;
  n ^= n >>> 4;
  n = Math.imul(n, 0x27d4eb2d) >>> 0;
  n ^= n >>> 15;
  return (n >>> 0) / 4294967296;
}

// Trauma-based camera shake. Impacts add trauma (0..1); the offset grows with its square, so
// small knocks stay subtle and big blasts land hard. Smooth noise, not per-frame randomness,
// so the screen rocks rather than buzzes. A directional kick pushes along a shot's line.
export class Trauma {
  constructor({ maxPx = 14, maxRot = 0.018, decay = 1.6 } = {}) {
    Object.assign(this, { maxPx, maxRot, decay });
    this.level = 0;
    this.kick = [0, 0];
    this.x = 0; this.y = 0; this.rot = 0;
  }

  add(amount, dir = null) {
    if (reducedMotion()) return;
    this.level = Math.min(1, this.level + amount);
    if (dir) {
      const len = Math.hypot(dir[0], dir[1]) || 1;
      this.kick[0] += (dir[0] / len) * amount * 24;
      this.kick[1] += (dir[1] / len) * amount * 24;
    }
  }

  update(dtMs, now) {
    const dt = dtMs / 1000;
    this.level = Math.max(0, this.level - this.decay * dt);
    this.kick[0] = approach(this.kick[0], 0, 14, dtMs);
    this.kick[1] = approach(this.kick[1], 0, 14, dtMs);
    const s = this.level * this.level;
    const t = now / 1000;
    const n = (a, b, c) => Math.sin(t * a + c) * 0.6 + Math.sin(t * b + c * 1.7) * 0.4;
    this.x = s * this.maxPx * n(37, 61, 1.3) + this.kick[0];
    this.y = s * this.maxPx * n(43, 53, 4.1) + this.kick[1];
    this.rot = s * this.maxRot * n(29, 47, 2.7);
  }

  reset() {
    this.level = 0; this.kick = [0, 0]; this.x = 0; this.y = 0; this.rot = 0;
  }
}

const EMPTY_BURSTS = [];

// Short-lived feedback marks in real time (planning ripples, denied clicks).
export class Bursts {
  constructor() { this.list = []; }

  spawn(b) { this.list.push({ born: performance.now(), dur: 450, ...b }); }

  // Live bursts with their age as k (0..1).
  live(now) {
    if (!this.list.length) return EMPTY_BURSTS;
    let write = 0;
    for (let i = 0; i < this.list.length; i++) {
      const b = this.list[i];
      if (now - b.born < b.dur) this.list[write++] = b;
    }
    this.list.length = write;
    if (!write) return EMPTY_BURSTS;
    return this.list.map((b) => ({ ...b, k: (now - b.born) / b.dur }));
  }
}
