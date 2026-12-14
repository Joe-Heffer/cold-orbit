// World traffic on the Solar System map (campaign rules W1 to W6). Presentation only: the
// craft, the station board and the news come from the page view's `world`, worked out in
// Python from the campaign seed and the day; nothing here changes a rule.

import { esc } from "./util.js";

const TAU = Math.PI * 2;
const HIT_PX = 8;          // how near the pointer must be to pick a craft
const TRAIL_DAYS = 1.6;    // length of a flight's fading trail, in days of travel
const TICKER_MS = 7000;    // each news item shows this long in the map ticker

export function initTraffic(m) {
  // `m` is what system.js lends: { g, info, world, zoom, reduced, body, bodyScreen, bodyRadius, courseScreen, centre, mapBox, drawLabel }
  const drawn = []; // [{x, y, craft}] as last drawn, for picking
  let tickerCache = { key: "", text: "" };

  const factionColour = (f) => {
    const info = m.info();
    return f && info.factions[f] ? info.factions[f].colour : (info.traffic && info.traffic.independent_colour) || "#9aa3b2";
  };
  const classOf = (c) => (m.info().traffic && m.info().traffic.classes[c.cls]) || { name: c.cls, glyph: "chevron", size: 1 };
  const colourOf = (c) => classOf(c).colour || factionColour(c.faction);
  const factionName = (f) => {
    const info = m.info();
    return f && info.factions[f] ? info.factions[f].short || info.factions[f].name : (info.traffic && info.traffic.independent) || "Independent";
  };
  const stationName = (sid) => (m.info().stations[sid] ? m.info().stations[sid].name : sid);

  function flightScreen(f, day) {
    const span = Math.max(1, f.arrive - f.depart);
    const k = Math.min(1, Math.max(0, (day - f.depart) / span));
    return m.courseScreen(f.from, f.to, k, f.depart, day, f.origin, f.dest, f.arrive);
  }
  function localScreen(c, day, now) {
    const b = m.body(c.body);
    if (!b) return null;
    const p = m.bodyScreen(c.body, day);
    const r = m.bodyRadius(b);
    const rad = (b.rings ? r * 2.4 : r) + 7 + c.ring * 15;
    const a = m.reduced() ? c.phase : c.phase + c.dir * (now / 1000 / c.period_s) * TAU;
    return { p: [p[0] + Math.cos(a) * rad, p[1] + Math.sin(a) * rad], heading: a + c.dir * Math.PI / 2 };
  }

  function glyph(g, kind, s) {
    g.beginPath();
    if (kind === "box") {
      g.rect(-s * 1.2, -s * 0.65, s * 2.1, s * 1.3);
      g.moveTo(s * 0.9, -s * 0.4); g.lineTo(s * 1.5, 0); g.lineTo(s * 0.9, s * 0.4);
    } else if (kind === "diamond") {
      g.moveTo(s * 1.6, 0); g.lineTo(0, -s * 0.8); g.lineTo(-s * 1.3, 0); g.lineTo(0, s * 0.8); g.closePath();
    } else if (kind === "dart") {
      g.moveTo(s * 1.6, 0); g.lineTo(-s, -s * 0.7); g.lineTo(-s * 0.4, 0); g.lineTo(-s, s * 0.7); g.closePath();
    } else {
      g.moveTo(s * 1.3, 0); g.lineTo(-s, -s); g.lineTo(-s * 0.4, 0); g.lineTo(-s, s); g.closePath();
    }
  }
  function drawCraft(g, c, p, heading, alpha, glow) {
    const cls = classOf(c);
    const col = colourOf(c);
    const s = 3.2 * (cls.size || 1) * Math.pow(m.zoom(), 0.18);
    g.save();
    g.globalAlpha = alpha;
    g.translate(p[0], p[1]);
    g.rotate(heading);
    if (glow) {
      const fl = g.createLinearGradient(-s, 0, -s * 4.2, 0);
      fl.addColorStop(0, "rgba(255,226,170,.75)"); fl.addColorStop(1, "rgba(255,140,60,0)");
      g.fillStyle = fl;
      g.beginPath(); g.moveTo(-s * 0.8, -s * 0.35); g.lineTo(-s * 4.2, 0); g.lineTo(-s * 0.8, s * 0.35); g.closePath(); g.fill();
    }
    glyph(g, cls.glyph, s);
    g.fillStyle = col;
    g.fill();
    g.lineWidth = 0.8;
    g.strokeStyle = "rgba(4,8,18,.85)";
    g.stroke();
    g.restore();
  }

  function draw(day, now) {
    const g = m.g;
    const w = m.world();
    drawn.length = 0;
    if (!w) return;
    const calm = m.reduced();
    const z = m.zoom();
    const [vw, vh] = m.viewport ? m.viewport() : [innerWidth, innerHeight];
    // W2: flights between stations
    const flights = w.flights || [];
    for (let fi = 0; fi < flights.length; fi++) {
      const f = flights[fi];
      if (day < f.depart || day > f.arrive) continue;
      const span = Math.max(1, f.arrive - f.depart);
      const ends = m.courseEnds ? m.courseEnds(f.from, f.to, f.depart, f.origin, f.dest, f.arrive) : null;
      const ptAt = (d) => {
        const k = Math.min(1, Math.max(0, (d - f.depart) / span));
        return ends ? m.coursePoint(f.from, f.to, k, ends) : m.courseScreen(f.from, f.to, k, f.depart, d, f.origin, f.dest, f.arrive);
      };
      const p = ptAt(day);
      if (p[0] < -120 || p[1] < -120 || p[0] > vw + 120 || p[1] > vh + 120) continue;
      const ahead = ptAt(Math.min(f.arrive, day + span * 0.01 + 0.01));
      const behind = ptAt(Math.max(f.depart, day - 0.05));
      const dx = ahead[0] - behind[0], dy = ahead[1] - behind[1];
      const heading = Math.hypot(dx, dy) > 1e-6 ? Math.atan2(dy, dx) : 0;
      // fade in as it leaves port and out as it arrives, so craft do not pop
      const edge = Math.min(day - f.depart, f.arrive - day);
      const alpha = Math.min(1, 0.25 + edge * 1.5) * 0.92;
      if (!calm) {
        const t0 = Math.max(f.depart, day - TRAIL_DAYS);
        const steps = 6;
        g.save();
        g.strokeStyle = colourOf(f);
        g.lineWidth = 1;
        let prev = ptAt(t0);
        for (let i = 1; i <= steps; i++) {
          const next = i === steps ? p : ptAt(t0 + (day - t0) * (i / steps));
          g.globalAlpha = alpha * 0.4 * (i / steps);
          g.beginPath(); g.moveTo(prev[0], prev[1]); g.lineTo(next[0], next[1]); g.stroke();
          prev = next;
        }
        g.restore();
      }
      // a burn plume while it leaves port and when it brakes to arrive
      const burning = !calm && (day - f.depart < 0.6 || f.arrive - day < 0.6);
      drawCraft(m.g, f, p, heading, alpha, burning);
      drawn.push({ x: p[0], y: p[1], craft: f });
    }
    // W3: local craft circling a port's body, once zoomed in enough to see them apart
    if (z >= 0.6) {
      const alpha = Math.min(1, (z - 0.6) * 2.5) * 0.85;
      const locals = w.locals || [];
      for (let li = 0; li < locals.length; li++) {
        const c = locals[li];
        const q = localScreen(c, day, now);
        if (!q) continue;
        if (q.p[0] < -40 || q.p[1] < -40 || q.p[0] > vw + 40 || q.p[1] > vh + 40) continue;
        drawCraft(g, c, q.p, q.heading, alpha, false);
        drawn.push({ x: q.p[0], y: q.p[1], craft: c });
      }
    }
  }

  function under(x, y) {
    let best = null;
    for (const d of drawn) {
      const r = Math.hypot(d.x - x, d.y - y);
      if (r < HIT_PX && (!best || r < best[0])) best = [r, d.craft];
    }
    return best && best[1];
  }

  // Where a craft is drawn, relative to the map centre (for the camera to follow it).
  function offsetOf(id, day, now) {
    const w = m.world();
    if (!w) return null;
    const [cx, cy] = m.centre();
    const f = (w.flights || []).find((x) => x.id === id);
    if (f) {
      if (day > f.arrive) return null;
      const p = flightScreen(f, Math.max(day, f.depart));
      return [p[0] - cx, p[1] - cy];
    }
    const c = (w.locals || []).find((x) => x.id === id);
    if (c) {
      const q = localScreen(c, day, now);
      return q && [q.p[0] - cx, q.p[1] - cy];
    }
    return null;
  }

  function tipHtml(c, day) {
    const cls = classOf(c);
    let h = `<b>${esc(c.name)}</b> <span style="color:${factionColour(c.faction)}">${esc(factionName(c.faction))}</span><br><span class="muted">${esc(cls.name)}</span>`;
    if (c.origin) {
      const left = Math.max(0, Math.ceil(c.arrive - day));
      h += `<br>${esc(stationName(c.origin))} → ${esc(stationName(c.dest))}`;
      h += `<br><span class="muted">${left ? `Due in ${left} d (day ${c.arrive})` : "Arriving"} · ${esc(c.cargo)}</span>`;
    } else {
      h += `<br><span class="muted">Working round ${esc(stationName(c.station))}</span>`;
    }
    h += `<br><span class="muted small">Click to follow</span>`;
    return h;
  }

  function boardHtml(board, today) {
    if (!board) return "";
    const rows = (list, dir) => list.map((r) => {
      const when = r.day === today ? "today" : r.day < today ? `day ${r.day}` : `day ${r.day}`;
      return `<tr class="${r.day < today ? "past" : ""}"><td class="small">${esc(when)}</td><td><b style="color:${factionColour(r.faction)}">${esc(r.name)}</b><br><span class="small muted">${esc(r.class_name)} · ${esc(r.cargo)}</span></td><td class="small">${dir} ${esc(r.other_name)}</td><td class="small st">${esc(r.status)}</td></tr>`;
    }).join("");
    let h = `<h3>Arrivals</h3>`;
    h += board.arrivals.length ? `<table class="board">${rows(board.arrivals, "from")}</table>` : `<p class="muted small">Nothing due.</p>`;
    h += `<h3>Departures</h3>`;
    h += board.departures.length ? `<table class="board">${rows(board.departures, "to")}</table>` : `<p class="muted small">Nothing leaving.</p>`;
    return h;
  }

  function newsHtml(items) {
    if (!items || !items.length) return `<p class="muted small">No news.</p>`;
    return `<div class="sp-log news">${items.map((n) => `<div class="ev ${n.kind}"><span class="d">${n.day}</span> <span class="dot" style="background:${factionColour(n.faction)}"></span>${esc(n.text)}</div>`).join("")}</div>`;
  }

  // W6: a one-line ticker under the map toolbar, cycling the latest news.
  function drawTicker(now) {
    const w = m.world();
    const items = (w && w.news) || [];
    if (!items.length) return;
    const g = m.g;
    const [x0, y0, x1] = m.mapBox();
    const ty = y0 + 62;
    const i = m.reduced() ? 0 : Math.floor(now / TICKER_MS) % Math.min(items.length, 6);
    const n = items[i];
    const k = m.reduced() ? 1 : Math.min(1, ((now % TICKER_MS) / 500));
    const maxW = Math.max(120, x1 - x0 - 40);
    g.save();
    g.font = "500 11.5px system-ui, sans-serif";
    const tkey = `${i}|${n.day}|${n.text}|${Math.round(maxW)}`;
    let text;
    if (tickerCache.key === tkey) {
      text = tickerCache.text;
    } else {
      text = `Day ${n.day} · ${n.text}`;
      while (text.length > 8 && g.measureText(text).width > maxW) text = `${text.slice(0, -2)}…`;
      tickerCache = { key: tkey, text };
    }
    g.globalAlpha = 0.85 * k;
    g.fillStyle = factionColour(n.faction);
    g.beginPath(); g.arc(x0 + 14, ty - 4, 3, 0, TAU); g.fill();
    m.drawLabel(text, x0 + 22, ty, "rgba(205,222,245,.92)", g.font, "left");
    g.restore();
  }

  return { draw, under, offsetOf, tipHtml, boardHtml, newsHtml, drawTicker };
}
