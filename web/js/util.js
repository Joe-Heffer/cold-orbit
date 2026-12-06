// Shared browser helpers: DOM lookup, HTML escaping, grid maths and private-mode-safe storage.

export const $ = (id) => document.getElementById(id);

export const esc = (s) =>
  String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

export const key = (p) => `${p[0]},${p[1]}`;
export const same = (a, b) => !!(a && b && a[0] === b[0] && a[1] === b[1]);
export const cheb = (a, b) => Math.max(Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1]));

export const storage = {
  get(k, fallback = null) {
    try { return localStorage.getItem(k) ?? fallback; } catch { return fallback; }
  },
  set(k, v) {
    try { localStorage.setItem(k, v); } catch { /* private mode or sandboxed frame */ }
  },
  remove(k) {
    try { localStorage.removeItem(k); } catch { /* private mode or sandboxed frame */ }
  },
  getJson(k, fallback = null) {
    const raw = storage.get(k);
    if (raw === null) return fallback;
    try { return JSON.parse(raw); } catch { return fallback; }
  },
  setJson(k, v) {
    storage.set(k, JSON.stringify(v));
  },
};
