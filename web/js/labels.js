// Map label placement for the campaign map (web/js/system.js). Presentation only.
//
// Labels are queued while the map draws, then placed in priority order: each tries a few
// spots round its anchor and takes the first that overlaps no label already placed, no
// blocked rectangle (the panels over the map) and no world disc. Labels that fit nowhere are
// dropped, so the busiest views show the most important names rather than a pile of text.

const PAD = 2;

export function createLabeller(g) {
  const queue = [];
  const widths = new Map();
  let blocked = [];
  let discs = [];

  const measure = (text, font, spacing) => {
    const key = `${font}|${spacing || 0}|${text}`;
    let w = widths.get(key);
    if (w === undefined) {
      g.font = font;
      g.letterSpacing = spacing || "0px";
      w = g.measureText(text).width;
      g.letterSpacing = "0px";
      if (widths.size > 2000) widths.clear();
      widths.set(key, w);
    }
    return w;
  };

  const hits = (a, b) => a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1];
  const hitsDisc = (r, d) => {
    const nx = Math.max(r[0], Math.min(d[0], r[2])), ny = Math.max(r[1], Math.min(d[1], r[3]));
    return (nx - d[0]) ** 2 + (ny - d[1]) ** 2 < d[2] * d[2];
  };

  /**
   * Queue a label. `lines` is [{ text, fill, font, size }], `x, y` the anchor (the body's
   * centre), `gap` how far from it the label sits, `prio` higher first. `prefer` lists the
   * sides to try in order (right, left, below, above, or "out:<angle>" to push outward).
   * `always` labels are placed even when they collide (the selected station, say).
   */
  function add(lines, x, y, gap, prio, prefer = ["right", "left", "below", "above"], always = false) {
    queue.push({ lines, x, y, gap, prio, prefer, always });
  }
  // a world's disc, so labels do not sit on top of other worlds
  function disc(x, y, r) { discs.push([x, y, r + 1.5]); }
  function setBlocked(rects) { blocked = rects; }

  function boxFor(L, side) {
    let w = 0, h = 0;
    for (const ln of L.lines) { w = Math.max(w, measure(ln.text, ln.font, ln.spacing)); h += ln.size + 2; }
    h -= 2;
    let x0, y0, align = "left";
    if (side === "right") { x0 = L.x + L.gap; y0 = L.y - h / 2; }
    else if (side === "left") { x0 = L.x - L.gap - w; y0 = L.y - h / 2; align = "right"; }
    else if (side === "below") { x0 = L.x - w / 2; y0 = L.y + L.gap; align = "center"; }
    else if (side === "above") { x0 = L.x - w / 2; y0 = L.y - L.gap - h; align = "center"; }
    else {
      // outward along an angle (moons, away from their planet)
      const a = Number(side.slice(4));
      const ux = Math.cos(a), uy = Math.sin(a);
      const cxp = L.x + ux * (L.gap + 2), cyp = L.y + uy * (L.gap + 2);
      x0 = ux > 0.35 ? cxp : ux < -0.35 ? cxp - w : cxp - w / 2;
      y0 = uy > 0.35 ? cyp : uy < -0.35 ? cyp - h : cyp - h / 2;
      align = ux > 0.35 ? "left" : ux < -0.35 ? "right" : "center";
    }
    return { rect: [x0 - PAD, y0 - PAD, x0 + w + PAD, y0 + h + PAD], x0, y0, w, align };
  }

  function flush() {
    queue.sort((a, b) => b.prio - a.prio);
    const placed = [];
    for (const L of queue) {
      let pick = null;
      for (const side of L.prefer) {
        const bx = boxFor(L, side);
        const r = bx.rect;
        if (placed.some((p) => hits(p, r)) || blocked.some((b) => hits(b, r))) continue;
        // a label may sit over its own body's disc edge, but not over another world
        if (discs.some((d) => (d[0] !== L.x || d[1] !== L.y) && hitsDisc(r, d))) continue;
        pick = bx;
        break;
      }
      if (!pick && L.always) pick = boxFor(L, L.prefer[0]);
      if (!pick) continue;
      placed.push(pick.rect);
      let y = pick.y0;
      for (const ln of L.lines) {
        y += ln.size;
        const x = pick.align === "left" ? pick.x0 : pick.align === "right" ? pick.x0 + pick.w : pick.x0 + pick.w / 2;
        g.font = ln.font;
        g.letterSpacing = ln.spacing || "0px";
        g.textAlign = pick.align;
        g.lineWidth = 3.2;
        g.lineJoin = "round";
        g.strokeStyle = "rgba(3,6,16,.86)";
        g.strokeText(ln.text, x, y - 1.5);
        g.fillStyle = ln.fill;
        g.fillText(ln.text, x, y - 1.5);
        y += 2;
      }
      g.letterSpacing = "0px";
    }
    queue.length = 0;
    discs = [];
  }

  return { add, disc, setBlocked, flush };
}
