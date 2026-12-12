// Touch gestures for a map canvas: one finger drags to pan, two fingers pinch to zoom (and pan
// with the midpoint), and a long press stands in for a right-click. A tap that does not move is
// left alone, so the browser turns it into the usual click. Mouse input is untouched.
//
//   touchGestures(canvas, { pan(dx, dy), zoom(factor, x, y), longPress(x, y), enabled() })
//
// x and y are client coordinates, as a mouse event's clientX and clientY are.

const SLOP = 9; // pixels a finger may wander before a tap becomes a drag
const LONG_PRESS_MS = 520;

export function isTouchDevice() {
  return matchMedia("(pointer: coarse)").matches || navigator.maxTouchPoints > 0;
}

export function touchGestures(canvas, { pan, zoom, longPress, enabled = () => true }) {
  let g = null; // the gesture in progress

  const mid = (ts) => [(ts[0].clientX + ts[1].clientX) / 2, (ts[0].clientY + ts[1].clientY) / 2];
  const gap = (ts) => Math.hypot(ts[0].clientX - ts[1].clientX, ts[0].clientY - ts[1].clientY) || 1;
  const clearTimer = () => { if (g && g.timer) { clearTimeout(g.timer); g.timer = null; } };

  function start(ev) {
    const ts = ev.touches;
    if (ts.length === 1) {
      const t = ts[0];
      g = { x0: t.clientX, y0: t.clientY, x: t.clientX, y: t.clientY, moved: false, multi: false, pressed: false };
      if (longPress) {
        g.timer = setTimeout(() => {
          if (g && !g.moved && !g.multi) {
            g.pressed = true;
            g.timer = null;
            if (navigator.vibrate) navigator.vibrate(12);
            longPress(g.x, g.y);
          }
        }, LONG_PRESS_MS);
      }
    } else if (ts.length === 2) {
      clearTimer();
      if (!g) g = { moved: false, pressed: false };
      g.multi = true;
      g.moved = true;
      g.mid = mid(ts);
      g.gap = gap(ts);
    }
  }

  canvas.addEventListener("touchstart", (ev) => {
    if (!enabled()) { g = null; return; }
    start(ev);
  }, { passive: true });

  canvas.addEventListener("touchmove", (ev) => {
    if (!g || !enabled()) return;
    ev.preventDefault();
    const ts = ev.touches;
    if (ts.length >= 2 && g.multi) {
      const m = mid(ts), d = gap(ts);
      pan(m[0] - g.mid[0], m[1] - g.mid[1]);
      zoom(d / g.gap, m[0], m[1]);
      g.mid = m;
      g.gap = d;
    } else if (ts.length === 1 && !g.multi) {
      const t = ts[0];
      if (!g.moved && Math.hypot(t.clientX - g.x0, t.clientY - g.y0) > SLOP) {
        g.moved = true;
        clearTimer();
      }
      if (g.moved) pan(t.clientX - g.x, t.clientY - g.y);
      g.x = t.clientX;
      g.y = t.clientY;
    }
  }, { passive: false });

  function end(ev) {
    if (!g) return;
    // A drag, a pinch or a long press is not a tap: stop the browser making a click of it.
    if ((g.moved || g.multi || g.pressed) && ev.cancelable) ev.preventDefault();
    if (ev.touches.length === 0) {
      clearTimer();
      g = null;
    } else if (ev.touches.length === 1 && g.multi) {
      // one finger lifted from a pinch: carry on panning with the other, without a jump
      const t = ev.touches[0];
      g.x = t.clientX;
      g.y = t.clientY;
      g.multi = false;
    }
  }
  canvas.addEventListener("touchend", end, { passive: false });
  canvas.addEventListener("touchcancel", end, { passive: false });
}
