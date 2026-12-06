// The campaign's Solar System map. Presentation only: every rule runs in Python
// (src/cold_orbit/campaign) through the worker; this module draws the system, plots
// courses, animates flights and shows the station, encounter and mission screens.

import { ask } from "./ask.js";
import { bioFor, paintAll, portraitHtml } from "./portrait.js";

export const SAVE_KEY = "cold-orbit.campaign.v1";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const ease = (k) => (k < 0 ? 0 : k > 1 ? 1 : k * k * (3 - 2 * k));
const ROLE_NAME = { engineer: "Engineer", gunner: "Gunner", scout: "Scout", leader: "Leader" };
const SERVICE_NAME = { fuel: "Fuel", repair: "Repairs", market: "Market", outfitter: "Outfitter", medbay: "Medbay", hire: "Hiring", shipyard: "Shipyard", contracts: "Contracts" };
const KIT_NAME = { grenades: "grenade", slow_grenades: "slow grenade", decoys: "decoy", charges: "breach charge" };
const ITEMS = ["breach_seal", "tether", "smoke", "medical_foam"];
const REGION_COLOUR = { open: "rgba(120,170,255,.75)", belt: "rgba(255,190,90,.9)" };

export function initSpace({ callJson, setStatus, onLaunch, onExit, onNew, ui = () => {}, audio = {} }) {
  const newRun = () => (onNew ? onNew() : start(true));
  // Music scenes, the ship's ambience and the campaign cues (docs/campaign-audio.md). All optional.
  const music = audio.music || { setScene() {} };
  const sfx = audio.sfx || { campaign() {}, ui() {}, bed() {} };
  const ambience = audio.ambience || { set() {} };
  // The scene for where the ship is: a station plays its faction's piece, the derelict its own, flight the map.
  const placeOf = (sid) => {
    const s = sid && C.info && C.info.stations[sid];
    return !s ? "ship" : s.faction ? s.faction : sid === "hulk" ? "hulk" : "ship";
  };
  function syncAudio(flying = false) {
    const v = C.view;
    const sid = !flying && v && v.station;
    const place = placeOf(sid);
    music.setScene(place === "ship" ? "map" : place === "hulk" ? "hulk" : `faction-${place}`);
    const sh = v && v.ship;
    ambience.set({
      active: C.open, place, flying: flying || !!(v && !v.station), burning: flying === "burn",
      ...(sh ? { hull: sh.hull / sh.hull_max, fuel: sh.fuel / sh.fuel_max } : {}),
    });
  }
  const canvas = $("space-canvas");
  const g = canvas.getContext("2d");
  const C = {
    open: false, info: null, view: null, routes: [], log: [], sel: null, throttle: "cruise", hover: null,
    tab: "jobs", busy: false, anim: null, zoom: 1, panX: 0, panY: 0, drag: null, report: null, launchCrew: null,
    trail: [], burst: null,
  };
  const reduced = () => !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  const stars = [...Array(260)].map((_, i) => [(Math.sin(i * 12.9898) * 43758.5453) % 1, (Math.sin(i * 78.233) * 12543.123) % 1, ((i * 37) % 10) / 10]);

  // ---- geometry: orbits (rule T1, mirrored for drawing) and the screen mapping ----------
  const body = (id) => C.info.bodies.find((b) => b.id === id);
  function auPos(id, day) {
    const b = body(id);
    const [px, py] = b.parent ? auPos(b.parent, day) : [0, 0];
    if (!b.orbit) return [px, py];
    const a = (b.phase + 360 * day / b.period) * Math.PI / 180;
    return [px + b.orbit * Math.cos(a), py + b.orbit * Math.sin(a)];
  }
  const W = () => innerWidth, H = () => innerHeight;
  const sideW = () => (innerWidth > 900 ? 360 : 0);
  // the part of the screen the map shows, clear of the top bar and the side panel
  const mapBox = () => [10, 56, W() - sideW() - 10, sideW() ? H() - 10 : H() * 0.54 - 20];
  function centre() { return [(W() - sideW()) / 2 + C.panX, (H() + 50) / 2 + C.panY]; }
  function maxR() { return Math.min(W() - sideW(), H() - 60) * 0.47 * C.zoom; }
  const R = (au) => maxR() * Math.log(1 + au / 0.3) / Math.log(1 + 10.2 / 0.3);
  function toScreen(p) {
    const [cx, cy] = centre();
    const r = Math.hypot(p[0], p[1]);
    if (r < 1e-9) return [cx, cy];
    const k = R(r) / r;
    return [cx + p[0] * k, cy + p[1] * k];
  }
  const moonPx = (orbit) => (10 + orbit * 120) * Math.sqrt(C.zoom);
  function bodyScreen(id, day) {
    const b = body(id);
    if (!b.parent) return toScreen(auPos(id, day));
    const ps = bodyScreen(b.parent, day);
    const a = (b.phase + 360 * day / b.period) * Math.PI / 180;
    const d = moonPx(b.orbit);
    return [ps[0] + d * Math.cos(a), ps[1] + d * Math.sin(a)];
  }
  const stationAt = (bid) => Object.entries(C.info.stations).find(([, s]) => s.body === bid);
  const stationScreen = (sid, day) => bodyScreen(C.info.stations[sid].body, day);
  // A course is a straight line in AU; on screen its ends are pinned to the bodies drawn.
  function courseScreen(from, to, k, day0, dayK, origin, dest, arrive) {
    const p = [from[0] + (to[0] - from[0]) * k, from[1] + (to[1] - from[1]) * k];
    const s = toScreen(p);
    const s0 = origin ? stationScreen(origin, day0) : toScreen(from), t0 = toScreen(from);
    const s1 = dest ? stationScreen(dest, arrive) : toScreen(to), t1 = toScreen(to);
    return [s[0] + (1 - k) * (s0[0] - t0[0]) + k * (s1[0] - t1[0]), s[1] + (1 - k) * (s0[1] - t0[1]) + k * (s1[1] - t1[1])];
  }

  // ---- drawing --------------------------------------------------------------------------
  function resize() {
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(innerWidth * dpr);
    canvas.height = Math.round(innerHeight * dpr);
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  window.addEventListener("resize", resize);
  resize();

  function dayNow(now) {
    const a = C.anim;
    if (!a) return C.view.day;
    const k = ease((now - a.start) / a.ms);
    return a.fromDay + (a.toDay - a.fromDay) * k;
  }

  function draw(now) {
    if (!C.open) return;
    requestAnimationFrame(draw);
    if (!C.info || !C.view) return;
    if (C.anim && now - C.anim.start >= C.anim.ms) { const done = C.anim.done; C.anim = null; if (done) done(); }
    const day = dayNow(now);
    const w = W(), h = H();
    g.clearRect(0, 0, w, h);
    const bg = g.createRadialGradient(...centre(), 10, ...centre(), Math.max(w, h));
    bg.addColorStop(0, "#0d1428"); bg.addColorStop(1, "#03050c");
    g.fillStyle = bg; g.fillRect(0, 0, w, h);
    for (const [x, y, b] of stars) {
      g.fillStyle = `rgba(200,215,255,${0.15 + b * 0.45})`;
      g.fillRect(Math.abs(x) * w, Math.abs(y) * h, b > 0.8 ? 2 : 1, b > 0.8 ? 2 : 1);
    }
    const [cx, cy] = centre();
    // the belt
    const [bi, bo] = C.info.belt;
    g.save();
    g.beginPath(); g.arc(cx, cy, R(bo), 0, Math.PI * 2); g.arc(cx, cy, R(bi), 0, Math.PI * 2, true);
    g.fillStyle = "rgba(255,190,90,.05)"; g.fill();
    for (let i = 0; i < 420; i++) {
      const a = i * 2.39996 + day * 0.0006, rr = R(bi + (bo - bi) * ((i * 0.618) % 1));
      g.fillStyle = "rgba(220,190,140,.28)"; g.fillRect(cx + rr * Math.cos(a), cy + rr * Math.sin(a), 1.2, 1.2);
    }
    g.restore();
    // orbits
    for (const b of C.info.bodies) {
      if (!b.orbit) continue;
      g.beginPath();
      if (b.parent) { const p = bodyScreen(b.parent, day); g.arc(p[0], p[1], moonPx(b.orbit), 0, Math.PI * 2); }
      else g.arc(cx, cy, R(b.orbit), 0, Math.PI * 2);
      g.strokeStyle = b.kind === "hulk" ? "rgba(160,170,190,.12)" : "rgba(140,170,220,.16)";
      g.setLineDash(b.kind === "hulk" ? [3, 5] : []);
      g.lineWidth = 1; g.stroke(); g.setLineDash([]);
    }
    // faction space
    for (const [, s] of Object.entries(C.info.stations)) {
      if (!s.faction) continue;
      const p = bodyScreen(s.body, day), f = C.info.factions[s.faction];
      const rad = 26 * Math.sqrt(C.zoom);
      const gr = g.createRadialGradient(p[0], p[1], 2, p[0], p[1], rad);
      gr.addColorStop(0, hexA(f.colour, 0.16)); gr.addColorStop(1, hexA(f.colour, 0));
      g.fillStyle = gr; g.beginPath(); g.arc(p[0], p[1], rad, 0, Math.PI * 2); g.fill();
    }
    // the Sun
    const sun = g.createRadialGradient(cx, cy, 0, cx, cy, 26 * Math.sqrt(C.zoom));
    sun.addColorStop(0, "#fff6d0"); sun.addColorStop(0.3, "#ffd36b"); sun.addColorStop(1, "rgba(255,170,60,0)");
    g.fillStyle = sun; g.beginPath(); g.arc(cx, cy, 26 * Math.sqrt(C.zoom), 0, Math.PI * 2); g.fill();

    drawCourse(day, now);

    // bodies and stations
    const v = C.view;
    const jobSites = new Set(v.jobs.map((j) => j.site));
    const arcTarget = v.arc ? (v.arc.held ? v.arc.site : v.arc.offer) : null;
    for (const b of C.info.bodies) {
      if (b.kind === "star") continue;
      const p = bodyScreen(b.id, day);
      const r = b.size * 1.15 * Math.sqrt(C.zoom);
      if (b.rings) {
        g.save(); g.translate(p[0], p[1]); g.rotate(-0.35);
        g.strokeStyle = "rgba(230,215,170,.55)"; g.lineWidth = 2;
        g.beginPath(); g.ellipse(0, 0, r * 2.1, r * 0.7, 0, 0, Math.PI * 2); g.stroke();
        g.restore();
      }
      if (b.kind === "hulk") {
        g.save(); g.translate(p[0], p[1]); g.rotate(day * 0.05);
        g.fillStyle = b.colour; g.fillRect(-r * 1.6, -r * 0.5, r * 3.2, r);
        g.fillRect(-r * 0.4, -r * 1.3, r * 0.8, r * 2.6);
        g.restore();
      } else {
        const sp = g.createRadialGradient(p[0] - r * 0.4, p[1] - r * 0.4, r * 0.1, p[0], p[1], r);
        sp.addColorStop(0, lighten(b.colour)); sp.addColorStop(1, b.colour);
        g.fillStyle = sp; g.beginPath(); g.arc(p[0], p[1], r, 0, Math.PI * 2); g.fill();
      }
      const st = stationAt(b.id);
      if (!st) {
        if (b.kind === "planet") {
          g.font = "500 11px system-ui, sans-serif"; g.textAlign = "right"; g.fillStyle = "rgba(170,185,210,.7)";
          g.fillText(b.name, p[0] - r * (b.rings ? 2.2 : 1) - 8, p[1] + 4);
        }
        continue;
      }
      const [sid, s] = st;
      const col = s.faction ? C.info.factions[s.faction].colour : "#9aa3b2";
      const hot = C.hover === sid || C.sel === sid;
      g.strokeStyle = col; g.lineWidth = hot ? 2 : 1.2;
      const d = r + 5;
      g.beginPath(); g.moveTo(p[0], p[1] - d); g.lineTo(p[0] + d, p[1]); g.lineTo(p[0], p[1] + d); g.lineTo(p[0] - d, p[1]); g.closePath(); g.stroke();
      if (sid === arcTarget) {
        const pulse = 0.5 + 0.5 * Math.sin(now / 300);
        g.strokeStyle = `rgba(255,215,90,${0.4 + 0.5 * pulse})`; g.lineWidth = 2;
        g.beginPath(); g.arc(p[0], p[1], d + 6 + pulse * 3, 0, Math.PI * 2); g.stroke();
      }
      const showLabel = hot || C.zoom > 1.6 || !b.parent || sid === arcTarget || jobSites.has(sid) || sid === v.station;
      if (showLabel) {
        g.font = `${hot ? 600 : 500} 11px system-ui, sans-serif`;
        g.textAlign = "center";
        g.fillStyle = hot ? "#fff" : col;
        const tag = jobSites.has(sid) ? " ◆ job" : "";
        if (b.parent) {
          // a moon's label sits outward from its planet, so planet and moons do not collide
          const pp = bodyScreen(b.parent, day);
          const dx = p[0] - pp[0], dy = p[1] - pp[1], n = Math.hypot(dx, dy) || 1;
          const ux = dx / n, uy = dy / n;
          g.textAlign = ux > 0.35 ? "left" : ux < -0.35 ? "right" : "center";
          g.fillText(s.name + tag, p[0] + ux * (d + 6), p[1] + uy * (d + 8) + 4);
        } else g.fillText(s.name + tag, p[0], p[1] + d + 13);
      }
    }
    drawShip(day, now);
    drawBurst(now);
    placeCard(now);
  }

  function drawCourse(day, now) {
    const v = C.view;
    const t = C.anim ? C.anim.transit : v.transit;
    if (t) {
      const pts = [];
      for (let i = 0; i <= 40; i++) pts.push(courseScreen(t.from, t.to, i / 40, t.depart_day, 0, t.origin, t.dest, t.depart_day + t.days));
      g.strokeStyle = "rgba(79,195,247,.75)"; g.lineWidth = 1.6; g.setLineDash([]);
      g.beginPath(); pts.forEach((p, i) => (i ? g.lineTo(...p) : g.moveTo(...p))); g.stroke();
    }
    if (!v.station || C.anim) return;
    // the chosen course, or a faint preview of the one under the pointer
    const preview = !C.sel && C.hover && C.hover !== v.station;
    const target = C.sel || (preview ? C.hover : null);
    if (!target) return;
    const r = C.routes.find((x) => x.dest === target && x.throttle === (preview ? "cruise" : C.throttle));
    if (!r) return;
    const n = 48;
    g.save();
    g.globalAlpha = preview ? 0.4 : 1;
    g.lineWidth = preview ? 1.5 : 2; g.setLineDash([6, 5]); g.lineDashOffset = -now / (C.throttle === "burn" && !preview ? 30 : 60);
    let prev = null;
    for (let i = 0; i <= n; i++) {
      const k = i / n;
      const p = courseScreen(r.from, r.to, k, v.day, 0, v.station, r.dest, r.arrive);
      if (prev) {
        const dk = v.day + k * r.days;
        const seg = r.segments.find((s) => s.day >= dk) || { region: "open", faction: null };
        g.strokeStyle = seg.region === "faction" && seg.faction ? hexA(C.info.factions[seg.faction].colour, 0.95) : REGION_COLOUR[seg.region] || REGION_COLOUR.open;
        g.beginPath(); g.moveTo(...prev); g.lineTo(...p); g.stroke();
      }
      prev = p;
    }
    g.setLineDash([]);
    // where the target will be when you arrive
    const ghost = stationScreen(r.dest, r.arrive);
    g.strokeStyle = "rgba(255,255,255,.7)"; g.lineWidth = 1;
    g.beginPath(); g.arc(ghost[0], ghost[1], 9, 0, Math.PI * 2); g.stroke();
    if (!preview) {
      // a lock-on ring that tightens round the arrival point
      const k = (now / 900) % 1;
      g.strokeStyle = `rgba(79,195,247,${0.8 * (1 - k)})`; g.lineWidth = 1.5;
      g.beginPath(); g.arc(ghost[0], ghost[1], 26 - 15 * k, 0, Math.PI * 2); g.stroke();
    }
    g.font = "600 11px system-ui, sans-serif"; g.textAlign = "left"; g.fillStyle = "#fff";
    g.fillText(`day ${r.arrive}`, ghost[0] + 12, ghost[1] - 8);
    g.restore();
  }

  // a flare where the ship lit its engine
  function drawBurst(now) {
    const b = C.burst;
    if (!b) return;
    const k = (now - b.start) / 700;
    if (k >= 1) { C.burst = null; return; }
    g.strokeStyle = `rgba(255,190,110,${1 - k})`; g.lineWidth = 3 * (1 - k);
    g.beginPath(); g.arc(b.x, b.y, 6 + 40 * ease(k), 0, Math.PI * 2); g.stroke();
    g.fillStyle = `rgba(255,230,180,${0.6 * (1 - k)})`;
    g.beginPath(); g.arc(b.x, b.y, 10 * (1 - k), 0, Math.PI * 2); g.fill();
  }

  function drawShip(day, now) {
    const v = C.view;
    let p, ang = -Math.PI / 2;
    const t = C.anim ? C.anim.transit : v.transit;
    if (t) {
      const k = C.anim ? C.anim.k0 + (C.anim.k1 - C.anim.k0) * ease((now - C.anim.start) / C.anim.ms) : t.progress / t.days;
      p = courseScreen(t.from, t.to, k, t.depart_day, 0, t.origin, t.dest, t.depart_day + t.days);
      const q = courseScreen(t.from, t.to, Math.min(1, k + 0.01), t.depart_day, 0, t.origin, t.dest, t.depart_day + t.days);
      ang = Math.atan2(q[1] - p[1], q[0] - p[0]);
    } else if (v.station) {
      const b = body(C.info.stations[v.station].body);
      p = stationScreen(v.station, day);
      p = [p[0] + b.size * 1.2 + 10, p[1] - b.size - 8];
      ang = -Math.PI / 4;
    } else return;
    if (C.anim) {
      C.trail.push(p);
      if (C.trail.length > 70) C.trail.shift();
    } else C.trail.length = 0;
    C.trail.forEach((q, i) => {
      const a = i / C.trail.length;
      g.fillStyle = `rgba(255,${150 + 80 * a},${80 + 120 * a},${0.5 * a})`;
      g.beginPath(); g.arc(q[0], q[1], 0.6 + 2 * a, 0, Math.PI * 2); g.fill();
    });
    g.save(); g.translate(p[0], p[1]); g.rotate(ang);
    const glow = g.createRadialGradient(0, 0, 0, 0, 0, 14);
    glow.addColorStop(0, "rgba(79,195,247,.55)"); glow.addColorStop(1, "rgba(79,195,247,0)");
    g.fillStyle = glow; g.beginPath(); g.arc(0, 0, 14, 0, Math.PI * 2); g.fill();
    g.fillStyle = "#e8f6ff"; g.strokeStyle = "#4fc3f7"; g.lineWidth = 1.2;
    g.beginPath(); g.moveTo(8, 0); g.lineTo(-6, -5); g.lineTo(-3, 0); g.lineTo(-6, 5); g.closePath(); g.fill(); g.stroke();
    if (t) {
      const flame = C.anim ? 9 + 4 * Math.sin(now / 40) : 2.2;
      const fl = g.createLinearGradient(-5, 0, -5 - flame, 0);
      fl.addColorStop(0, "rgba(255,235,180,.95)"); fl.addColorStop(1, "rgba(255,120,40,0)");
      g.fillStyle = fl; g.beginPath(); g.moveTo(-4, -2.5); g.lineTo(-5 - flame, 0); g.lineTo(-4, 2.5); g.closePath(); g.fill();
    }
    g.restore();
  }

  // ---- input -----------------------------------------------------------------------------
  function stationUnder(x, y) {
    if (!C.view) return null;
    let best = null;
    for (const [sid, s] of Object.entries(C.info.stations)) {
      const p = stationScreen(sid, C.view.day);
      const b = body(s.body);
      const d = Math.hypot(p[0] - x, p[1] - y);
      if (d < b.size * 1.2 * Math.sqrt(C.zoom) + 10 && (!best || d < best[1])) best = [sid, d];
    }
    return best && best[0];
  }
  canvas.addEventListener("mousemove", (ev) => {
    if (C.drag) { C.panX = C.drag[2] + ev.clientX - C.drag[0]; C.panY = C.drag[3] + ev.clientY - C.drag[1]; return; }
    const sid = stationUnder(ev.clientX, ev.clientY);
    if (sid && sid !== C.hover) sfx.campaign("map_hover");
    C.hover = sid;
    canvas.style.cursor = sid ? "pointer" : "default";
    tip(sid, ev.clientX, ev.clientY);
  });
  canvas.addEventListener("mouseleave", () => { C.hover = null; tip(null); });
  canvas.addEventListener("mousedown", (ev) => { if (ev.button === 2 || ev.button === 1) C.drag = [ev.clientX, ev.clientY, C.panX, C.panY]; });
  window.addEventListener("mouseup", () => { C.drag = null; });
  canvas.addEventListener("contextmenu", (ev) => ev.preventDefault());
  canvas.addEventListener("click", (ev) => {
    const sid = stationUnder(ev.clientX, ev.clientY);
    if (!sid || C.anim || C.busy || !C.view.station) return;
    if (sid === C.sel) return engage(); // click the chosen station again to go
    selectDest(sid === C.view.station ? null : sid);
  });
  canvas.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const z = clamp(C.zoom * (ev.deltaY < 0 ? 1.15 : 1 / 1.15), 0.7, 6);
    const [cx, cy] = centre();
    const f = z / C.zoom;
    C.panX += (ev.clientX - cx) * (1 - f); C.panY += (ev.clientY - cy) * (1 - f);
    C.zoom = z;
  }, { passive: false });
  window.addEventListener("keydown", (ev) => {
    if (!C.open || ev.target.closest("input, select, dialog[open]")) return;
    if (ev.key === "Escape") selectDest(null);
    if (ev.key === "Enter" && C.sel) { ev.preventDefault(); engage(); }
    if ((ev.key === "b" || ev.key === "B") && C.sel) setThrottle(C.throttle === "burn" ? "cruise" : "burn");
    if (ev.key === "0") { C.zoom = 1; C.panX = 0; C.panY = 0; }
  });

  function tip(sid, x, y) {
    const el = $("space-tip");
    if (!sid) { el.hidden = true; return; }
    const s = C.info.stations[sid];
    const f = s.faction ? C.info.factions[s.faction] : null;
    const rc = C.routes.find((r) => r.dest === sid && r.throttle === "cruise");
    const rb = C.routes.find((r) => r.dest === sid && r.throttle === "burn");
    let h = `<b>${esc(s.name)}</b> <span style="color:${f ? f.colour : "#9aa3b2"}">${esc(f ? f.name : "unclaimed")}</span><br><span class="muted">${esc(body(s.body).name)}</span>`;
    h += `<br>${s.services.length ? s.services.map((x) => SERVICE_NAME[x]).join(" · ") : "No services"}`;
    if (sid === C.view.station) h += "<br><i>You are docked here.</i>";
    else if (sid === C.sel) { el.hidden = true; return; } // the course card already says it all
    else if (rc) {
      h += `<br>Cruise ${rc.days} d, ${rc.fuel} fuel · Burn ${rb.days} d, ${rb.fuel} fuel`;
      h += `<br>Risk ${riskWord(rc.expected_encounters)}${rc.refused ? " · <b style='color:#ff8a80'>refuses docking</b>" : ""}`;
    }
    el.innerHTML = h;
    el.hidden = false;
    el.style.left = `${Math.min(x + 16, innerWidth - 280)}px`;
    el.style.top = `${Math.min(y + 12, innerHeight - 120)}px`;
  }
  const riskWord = (e) => (e < 0.3 ? "low" : e < 0.9 ? "moderate" : e < 1.6 ? "high" : "very high") + ` (~${e.toFixed(1)} encounters)`;

  function selectDest(sid) {
    if (sid && sid !== C.sel) sfx.campaign("plot");
    C.sel = sid;
    tip(null);
    if (sid) {
      const rc = C.routes.find((r) => r.dest === sid && r.throttle === "cruise");
      C.throttle = rc && !rc.affordable ? "burn" : "cruise";
    }
    side();
  }
  function setThrottle(t) {
    if (t === C.throttle) return;
    C.throttle = t;
    ui("select");
    side();
  }
  const courseProblem = (r) => (r.refused ? "They would refuse to let you dock." : !r.affordable ? `Needs ${r.fuel} fuel; you have ${C.view.ship.fuel}.` : "");
  function engage() {
    if (!C.sel || C.busy || C.anim) return;
    const r = C.routes.find((x) => x.dest === C.sel && x.throttle === C.throttle);
    const card = $("space-course");
    if (!r || courseProblem(r)) {
      ui("deny");
      card.classList.remove("shake"); void card.offsetWidth; card.classList.add("shake");
      return;
    }
    ui("place");
    const p = stationScreen(C.view.station, C.view.day);
    if (!reduced()) C.burst = { x: p[0], y: p[1], start: performance.now() };
    act({ type: "Travel", dest: C.sel, throttle: C.throttle });
  }

  // ---- the course card: sits on the map beside the destination --------------------------
  function courseCard() {
    const el = $("space-course");
    const v = C.view;
    const r = C.sel && v && v.station && !v.outcome && C.routes.find((x) => x.dest === C.sel && x.throttle === C.throttle);
    if (!r) { el.hidden = true; return; }
    const s = C.info.stations[C.sel];
    const f = s.faction ? C.info.factions[s.faction] : null;
    const regions = {};
    for (const seg of r.segments) regions[seg.region === "faction" ? C.info.factions[seg.faction].short + " space" : seg.region === "belt" ? "the belt" : "open space"] = 1;
    const problem = courseProblem(r);
    const fuelPct = Math.round(100 * clamp(r.fuel / v.ship.fuel_max, 0, 1));
    const leftPct = Math.round(100 * clamp((v.ship.fuel - r.fuel) / v.ship.fuel_max, 0, 1));
    el.innerHTML = `<div class="head"><span><span class="k">Course to</span> <b>${esc(s.name)}</b> <span class="small" style="color:${f ? f.colour : "#9aa3b2"}">${esc(f ? f.short : "unclaimed")}</span></span><button class="x" data-close title="Cancel (Esc)">✕</button></div>
      <div class="seg">${["cruise", "burn"].map((t) => `<button data-throttle="${t}" class="${C.throttle === t ? "on" : ""}">${t === "cruise" ? "Cruise" : "🔥 Hard burn"}</button>`).join("")}</div>
      <div class="stats"><span><b>${r.days}</b> days</span><span>arrive day <b>${r.arrive}</b></span><span><b>${r.fuel}</b> fuel</span></div>
      <div class="fuel" title="Fuel after the trip"><span class="left" style="width:${leftPct}%"></span><span class="use ${problem && !r.refused ? "bad" : ""}" style="width:${fuelPct}%"></span></div>
      <div class="muted small">Through ${Object.keys(regions).join(", ") || "open space"}. Risk ${riskWord(r.expected_encounters)}.</div>
      ${problem ? `<div class="warn small">${esc(problem)}</div>` : ""}
      <button class="primary engage" ${problem ? "disabled" : ""}>${C.throttle === "burn" ? "Burn" : "Engage"} ▶</button>
      <div class="muted small keys">or click ${esc(s.name)} again · <kbd>Enter</kbd> go · <kbd>B</kbd> burn · <kbd>Esc</kbd> cancel</div>`;
    el.hidden = false;
    el.querySelectorAll("[data-throttle]").forEach((b) => (b.onclick = () => setThrottle(b.dataset.throttle)));
    el.querySelector(".engage").onclick = engage;
    C.cardFor = r;
  }
  function placeCard(now) {
    const el = $("space-course");
    if (el.hidden) return;
    if (C.anim || !C.cardFor) { el.hidden = true; return; }
    const r = C.cardFor;
    const a = stationScreen(r.dest, r.arrive);
    const [x0, y0, x1, y1] = mapBox();
    const w = el.offsetWidth, h = el.offsetHeight;
    let x = a[0] + 34;
    if (x + w > x1) x = a[0] - 34 - w;
    x = clamp(x, x0, Math.max(x0, x1 - w));
    const y = clamp(a[1] - h / 2, y0, Math.max(y0, y1 - h));
    el.style.left = `${Math.round(x)}px`; el.style.top = `${Math.round(y)}px`;
    // a leader line from the arrival point to the card
    const ex = clamp(a[0], x, x + w), ey = clamp(a[1], y, y + h);
    g.strokeStyle = "rgba(79,195,247,.5)"; g.lineWidth = 1;
    g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(ex, ey); g.stroke();
  }

  // ---- the server calls -------------------------------------------------------------------
  function take(out) {
    C.view = out.view; C.routes = out.routes || []; C.log = out.log || C.log;
    if (out.info) C.info = out.info;
    if (out.save) localStorage.setItem(SAVE_KEY, JSON.stringify(out.save));
    syncAudio();
  }
  async function act(action) {
    if (C.busy || C.anim) return;
    C.busy = true;
    const before = C.view;
    let out;
    try { out = await callJson("campaign_act", JSON.stringify(action)); }
    finally { C.busy = false; }
    if (out.error) { flash(out.error, true); return; }
    cueFor(action);
    const moving = action.type === "Travel" || (action.type === "Choose" && before.transit) || (action.type === "Debrief" && before.transit);
    if (moving) animateFlight(before, out, action);
    else { take(out); afterAct(out); }
  }
  // The cue for a successful action: trade, fuel and repairs have their own, the rest a soft confirm.
  function cueFor(action) {
    switch (action.type) {
      case "Travel": return sfx.campaign(action.throttle === "burn" ? "ignition_burn" : "ignition");
      case "Buy": sfx.campaign("buy"); return void setTimeout(() => sfx.campaign("load"), 140);
      case "Sell": return sfx.campaign("sell");
      case "Refuel": case "Repair": return sfx.campaign("refuel");
      case "Choose": case "Debrief": return;
      default: return sfx.campaign("confirm");
    }
  }
  function animateFlight(before, out, action) {
    let t;
    if (action.type === "Travel") {
      const r = C.routes.find((x) => x.dest === action.dest && x.throttle === action.throttle);
      t = { from: r.from, to: r.to, depart_day: before.day, days: r.days, origin: before.station, dest: r.dest, progress: 0 };
    } else {
      t = { ...before.transit };
    }
    const k0 = t.progress / t.days;
    const k1 = out.view.transit ? out.view.transit.progress / out.view.transit.days : 1;
    const days = out.view.day - before.day;
    C.sel = null;
    side(true, t.dest);
    syncAudio(action.throttle === "burn" || (t.throttle === "burn") ? "burn" : true);
    C.anim = {
      fromDay: before.day, toDay: out.view.day, start: performance.now(), ms: clamp(days * 80, 900, 4000), transit: { ...t }, k0, k1,
      done: () => { take(out); if (!out.view.transit && out.view.station) sfx.campaign("arrive"); afterAct(out); },
    };
  }
  function afterAct(out) {
    side();
    top();
    const v = C.view;
    if (v.outcome) return showOver();
    if (v.encounter) return showEncounter(out);
    if (v.mission) return showMission(out);
    const notes = (out.events || []).filter((e) => ["crew_healed", "contract_expired", "dock_refused", "arc_advanced", "crew_wounded", "crew_killed"].includes(e.kind));
    if (C.report) { showReport(C.report, out); C.report = null; }
    else if (notes.length) flash(notes.map((e) => e.text).join(" "));
  }

  // ---- panels ------------------------------------------------------------------------------
  function top() {
    const v = C.view, sh = v.ship;
    const reps = Object.entries(v.rep).map(([f, r]) => {
      const fc = C.info.factions[f];
      return `<span class="chip rep" title="${esc(fc.name)}: ${esc(fc.text)}" style="border-color:${fc.colour}55"><span style="color:${fc.colour}">${esc(fc.short)}</span> <b>${r > 0 ? "+" : ""}${r}</b></span>`;
    }).join("");
    $("sp-stats").innerHTML =
      `<span class="chip">Day <b>${v.day}</b></span>`
      + `<span class="chip ${v.credits < 0 ? "bad" : ""}"><b>${v.credits}</b> cr</span>`
      + bar("Fuel", sh.fuel, sh.fuel_max, "#4fc3f7") + bar("Hull", sh.hull, sh.hull_max, sh.hull < sh.hull_max * 0.4 ? "#ff6b6b" : "#66d98f")
      + `<span class="chip">Cargo <b>${sh.cargo_used}</b>/${sh.cargo_max}</span>` + reps;
    const a = v.arc;
    $("space-story").innerHTML = a
      ? `<div class="k">${esc(C.info.title)} · job ${a.stage + 1} of ${a.of}</div><b>${esc(a.title)}</b><div>${a.held ? `Go to <b>${esc(C.info.stations[a.site].name)}</b> and launch the job.` : `Offered at <b>${esc(a.offer_name)}</b>.`}</div>`
      : "";
  }
  const bar = (label, x, max, col) => `<span class="chip meter" title="${label} ${x}/${max}">${label} <span class="m"><span style="width:${Math.round(100 * clamp(x / max, 0, 1))}%;background:${col}"></span></span> <b>${x}</b></span>`;

  function side(flying = false, dest = null) {
    const el = $("space-side");
    const v = C.view;
    courseCard();
    if (v.outcome) {
      el.innerHTML = `<h2>${v.outcome === "campaign_win" ? "Campaign won" : "Campaign lost"}</h2><p class="muted">${esc(v.outcome_reason || "")}</p>
        <button class="primary" id="sp-again">New campaign</button>${logHtml()}`;
      $("sp-again").onclick = newRun;
      return;
    }
    if (flying || !v.station) {
      const d = dest || (v.transit && v.transit.dest);
      el.innerHTML = `<h2>In flight</h2><p class="muted">Bound for <b>${esc(d ? C.info.stations[d].name : "?")}</b>.</p>${logHtml()}`;
      return;
    }
    const d = v.dock;
    const f = d.faction ? C.info.factions[d.faction] : null;
    let h = `<div class="st-head"><h2>${esc(d.name)}</h2><span class="chip" style="color:${f ? f.colour : "#9aa3b2"}">${esc(f ? f.name : "unclaimed")}</span></div>`;
    h += `<p class="muted">${esc(d.text)}</p>`;
    if (d.refused) h += `<p class="warn">The ${esc(f.name)} will not deal with you here. Raise your standing elsewhere.</p>`;
    h += courseBox();
    const tabs = [["jobs", "Jobs"], ["market", "Market"], ["ship", "Ship"], ["crew", "Crew"], ["log", "Log"]];
    h += `<div class="tabs">${tabs.map(([k, n]) => `<button data-tab="${k}" class="${C.tab === k ? "on" : ""}">${n}</button>`).join("")}</div>`;
    h += `<div class="tab-body">${{ jobs: jobsTab, market: marketTab, ship: shipTab, crew: crewTab, log: logHtml }[C.tab]()}</div>`;
    h += `<div class="row foot"><button data-act='${JSON.stringify({ type: "Wait", days: 5 })}' title="Let wounds heal, prices change and new jobs come in">Wait 5 days</button><span class="muted small">Wages ${v.wage_bill} cr every 10 days (next day ${v.next_wage_day})</span></div>`;
    el.innerHTML = h;
    paintAll(el);
    el.querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => { C.tab = b.dataset.tab; side(); }));
    el.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => act(JSON.parse(b.dataset.act))));
    el.querySelectorAll("[data-launch]").forEach((b) => (b.onclick = () => {
      const ids = [...el.querySelectorAll(`[data-pick="${b.dataset.launch}"]:checked`)].map((x) => x.value);
      act({ type: "Launch", contract: b.dataset.launch, crew: ids });
    }));
    const sel = el.querySelector("#sp-outfit");
    if (sel) sel.onchange = () => { if (sel.value) act(JSON.parse(sel.value)); };
  }

  function courseBox() {
    if (!C.sel) return `<div class="course hint"><span>Click a station on the map to plot a course.</span></div>`;
    return `<div class="course hint"><span>Course plotted to <b>${esc(C.info.stations[C.sel].name)}</b>. Engage from the card on the map.</span></div>`;
  }

  function jobsTab() {
    const v = C.view, d = v.dock;
    const fit = v.crew.filter((m) => m.status === "ok").map((m) => m.id);
    let h = "";
    const here = v.jobs.filter((j) => j.site === v.station);
    for (const j of here) {
      h += `<div class="job here ${j.arc ? "arc" : ""}"><div class="row"><b>${esc(j.title)}</b><span class="pay">${j.pay} cr</span></div><div class="small">${esc(j.brief)}</div>
        <div class="small muted">Map: ${esc(j.map.replace(/-/g, " "))} · guards ${j.alert ? "<b>alert</b>" : "normal"}. Who goes?</div>
        <div class="pick">${v.crew.filter((m) => m.status !== "dead").map((m) => `<label><input type="checkbox" data-pick="${j.id}" value="${m.id}" ${fit.includes(m.id) || !fit.length ? "checked" : ""}> ${esc(m.name.split(" ")[0])} (${ROLE_NAME[m.role] || m.role}${m.status === "wounded" ? ", wounded" : ""})</label>`).join("")}</div>
        <button class="primary wide" data-launch="${j.id}">Launch mission ▶</button></div>`;
    }
    if (d.offers.length) h += `<h3>On offer here</h3>`;
    for (const o of d.offers) {
      h += `<div class="job ${o.arc ? "arc" : ""}"><div class="row"><b>${o.arc ? "★ " : ""}${esc(o.title)}</b><span class="pay">${o.pay} cr</span></div><div class="small">${esc(o.brief)}</div>
        <div class="small muted">At ${esc(o.site_name)}${o.arc ? "" : `, by day ${o.deadline}`} · guards ${o.alert ? "<b>alert</b>" : "normal"}</div>
        <button data-act='${JSON.stringify({ type: "Take", contract: o.id })}'>Take the job</button></div>`;
    }
    const away = v.jobs.filter((j) => j.site !== v.station);
    if (away.length) h += `<h3>Contracts held</h3>` + away.map((j) => `<div class="job held"><div class="row"><b>${j.arc ? "★ " : ""}${esc(j.title)}</b><span class="pay">${j.pay} cr</span></div><div class="small muted">At ${esc(j.site_name)}${j.arc ? "" : `, by day ${j.deadline}`}</div></div>`).join("");
    return h || `<p class="muted">No work here. Try another port, or wait for new offers.</p>`;
  }

  function marketTab() {
    const v = C.view, d = v.dock, sh = v.ship;
    let h = "";
    if (d.fuel_price !== undefined) h += `<div class="row"><span>Fuel ${d.fuel_price} cr a unit</span><button ${sh.fuel >= sh.fuel_max ? "disabled" : ""} data-act='${JSON.stringify({ type: "Refuel", amount: null })}'>Fill up (${d.fill_cost} cr)</button></div>`;
    if (!d.market) return h + `<p class="muted">No market here.</p>`;
    h += `<table class="mkt"><tr><th>Good</th><th>Hold</th><th>Buy</th><th>Sell</th><th></th></tr>`;
    const space = sh.cargo_max - sh.cargo_used;
    for (const [gid, p] of Object.entries(d.market)) {
      const have = sh.cargo[gid] || 0;
      const base = C.info.goods[gid].price;
      const cheap = p.buy < base * 0.85 ? "good" : p.buy > base * 1.25 ? "bad" : "";
      const dear = p.sell > base * 1.15 ? "good" : "";
      const canBuy = Math.min(space, Math.floor(v.credits / p.buy));
      h += `<tr><td>${esc(p.name)}</td><td>${have}</td><td class="${cheap}">${p.buy}</td><td class="${dear}">${p.sell}</td><td class="btns">`
        + `<button ${canBuy < 1 ? "disabled" : ""} data-act='${JSON.stringify({ type: "Buy", good: gid, qty: 1 })}'>+1</button>`
        + `<button ${canBuy < 1 ? "disabled" : ""} data-act='${JSON.stringify({ type: "Buy", good: gid, qty: Math.max(1, canBuy) })}'>+${Math.max(0, canBuy)}</button>`
        + `<button ${have < 1 ? "disabled" : ""} data-act='${JSON.stringify({ type: "Sell", good: gid, qty: Math.max(1, have) })}'>Sell all</button></td></tr>`;
    }
    return h + `</table><p class="small muted">Green: cheap to buy or good to sell here, against the system’s usual price.</p>`;
  }

  function shipTab() {
    const v = C.view, d = v.dock, sh = v.ship;
    let h = `<div><b>${esc(sh.name)}</b> · hull ${sh.hull}/${sh.hull_max} · fuel ${sh.fuel}/${sh.fuel_max} · cargo ${sh.cargo_max} · cruise ${sh.speed.cruise.toFixed(2)} AU a day</div>`;
    if (sh.upgrades.length) h += `<div class="small muted">Fitted: ${sh.upgrades.map((u) => esc(C.info.upgrades[u].name)).join(", ")}</div>`;
    if (d.repair_price !== undefined) h += `<div class="row"><span>Repairs ${d.repair_price} cr a point</span><button ${sh.hull >= sh.hull_max ? "disabled" : ""} data-act='${JSON.stringify({ type: "Repair", amount: null })}'>Repair (${d.repair_all} cr)</button></div>`;
    if (d.fuel_price !== undefined) h += `<div class="row"><span>Fuel ${d.fuel_price} cr a unit</span><button ${sh.fuel >= sh.fuel_max ? "disabled" : ""} data-act='${JSON.stringify({ type: "Refuel", amount: null })}'>Fill up (${d.fill_cost} cr)</button></div>`;
    if (d.upgrades) {
      h += `<h3>Shipyard</h3>`;
      for (const u of d.upgrades) h += `<div class="row"><span><b>${esc(u.name)}</b> <span class="small muted">${esc(u.text)}</span></span><button ${u.owned || u.cost > v.credits ? "disabled" : ""} data-act='${JSON.stringify({ type: "Upgrade", upgrade: u.id })}'>${u.owned ? "Fitted" : `${u.cost} cr`}</button></div>`;
    }
    return h;
  }

  function crewTab() {
    const v = C.view, d = v.dock;
    let h = "";
    const opts = [];
    for (const m of v.crew) {
      const st = m.status === "dead" ? "dead" : m.status === "wounded" ? `wounded (heals day ${m.heal_day})` : "fit";
      const kit = Object.entries(m.kit).filter(([, n]) => n).map(([k, n]) => `${n} ${KIT_NAME[k]}${n > 1 ? "s" : ""}`).join(", ");
      h += `<div class="crew-card ${m.status}"><div class="crew-id">${portraitHtml(m, 44)}<div class="grow"><div class="row"><b>${esc(m.name)}</b><span class="small">${ROLE_NAME[m.role] || m.role}</span></div>
        <div class="small bio">${esc(m.bio || bioFor(m.name))}</div></div></div>
        <div class="small ${m.status === "ok" ? "muted" : "warn"}">${st}${m.missions ? ` · ${m.missions} mission${m.missions > 1 ? "s" : ""}` : ""}</div>
        <div class="small muted">${m.status === "dead" ? "" : `${kit || "no kit"} · ${m.item ? m.item.replace(/_/g, " ") : "no escape item"}`}</div>`;
      if (m.status === "wounded" && d.medbay_price !== undefined) h += `<button data-act='${JSON.stringify({ type: "Heal", crew: m.id })}'>Treat (${d.medbay_price} cr)</button>`;
      if (m.status === "dead" && d.hire_price !== undefined) h += `<button data-act='${JSON.stringify({ type: "Hire", crew: m.id })}'>Hire a new ${ROLE_NAME[m.role].toLowerCase()} (${d.hire_price} cr)</button>`;
      h += `</div>`;
      if (m.status === "dead" || !d.kit_prices) continue;
      for (const [k, kit] of Object.entries(C.info.kits)) {
        if (!C.info.roles[m.role].includes(kit.ability) || m.kit[k] >= kit.max) continue;
        opts.push([JSON.stringify({ type: "Outfit", crew: m.id, kit: k, qty: 1 }), `${m.name.split(" ")[0]}: +1 ${KIT_NAME[k]} (${d.kit_prices[k]} cr)`]);
      }
      if (!m.item) for (const it of ITEMS) opts.push([JSON.stringify({ type: "Outfit", crew: m.id, kit: `item:${it}`, qty: 1 }), `${m.name.split(" ")[0]}: ${it.replace(/_/g, " ")} (${d.item_price} cr)`]);
    }
    if (opts.length) h += `<h3>Outfitter</h3><select id="sp-outfit"><option value="">Buy kit…</option>${opts.map(([v_, t]) => `<option value='${v_}'>${esc(t)}</option>`).join("")}</select>`;
    if (d.medbay_price === undefined && v.crew.some((m) => m.status === "wounded")) h += `<p class="small muted">No medbay here: wounds heal with time, or find a medbay.</p>`;
    return h;
  }

  function logHtml() {
    const items = C.log.slice(-40).reverse().filter((e) => e.text && e.kind !== "check_rolled");
    return `<div class="sp-log">${items.map((e) => `<div class="ev ${logClass(e)}"><span class="d">${e.day}</span> ${esc(e.text)}</div>`).join("")}</div>`;
  }
  function logClass(e) {
    if (["crew_killed", "crew_wounded", "contract_failed", "contract_expired", "dock_refused"].includes(e.kind)) return "bad";
    if (["contract_paid", "arc_advanced", "crew_healed", "crew_hired"].includes(e.kind)) return "good";
    if (e.kind === "encounter") return "info";
    return "";
  }

  // ---- dialogs ------------------------------------------------------------------------------
  function dialog(html, buttons) {
    const d = $("space-dialog");
    d.innerHTML = html + `<div class="row end">${buttons.map((b, i) => `<button data-i="${i}" class="${b.primary ? "primary" : ""}" ${b.disabled ? "disabled" : ""} title="${esc(b.title || "")}">${b.label}</button>`).join("")}</div>`;
    d.querySelectorAll("[data-i]").forEach((el) => (el.onclick = () => { const b = buttons[+el.dataset.i]; if (b.keep) return b.run(); d.close(); b.run && b.run(); }));
    if (!d.open) d.showModal();
    paintAll(d);
  }
  function showEncounter(out) {
    const e = C.view.encounter;
    sfx.campaign("sting", e.id);
    const recent = (out.events || []).filter((x) => x.kind === "choice_made" && x.data.outcome).map((x) => `<p class="outcome">${esc(x.text)}</p>`).join("");
    dialog(
      `${recent}<div class="k">${e.region === "faction" && e.faction ? esc(C.info.factions[e.faction].name) + " space" : e.region === "belt" ? "The belt" : "Open space"} · day ${C.view.day}</div><h2>${esc(e.title)}</h2><p>${esc(e.text)}</p>`,
      e.choices.map((c, i) => ({
        label: `${esc(c.label)}${c.chance !== null ? ` <span class="pct">${Math.round(c.chance * 100)}%</span>` : ""}${c.boards ? " <span class='pct'>boarding</span>" : ""}`,
        disabled: !!c.blocked, title: c.blocked || "", primary: false,
        run: () => act({ type: "Choose", choice: i }),
      })),
    );
    $("space-dialog").oncancel = (ev) => ev.preventDefault();
  }
  function showMission(out) {
    const m = C.view.mission;
    const recent = (out.events || []).filter((x) => x.kind === "choice_made" && x.data.outcome).map((x) => `<p class="outcome">${esc(x.text)}</p>`).join("");
    const crew = m.crew.map((c) => {
      const who = C.view.crew.find((x) => x.id === c.id);
      return `<span class="going">${portraitHtml(who, 52)}<span>${esc(who.name.split(" ")[0])}${c.status === "wounded" ? "<br><i>wounded</i>" : ""}</span></span>`;
    }).join("");
    dialog(
      `${recent}<div class="k">${m.boarding ? "Boarding action" : "Mission"}</div><h2>${esc(m.title)}</h2><p>${m.boarding ? "Fight it out aboard." : "Reach the console marked green, start it, and get everyone back to the dock."} Guards: ${m.guards === "ai" ? "normal" : "<b>alert</b>"}.</p><div class="going-in">${crew}</div><p class="small muted">Wounds and deaths carry over. You can withdraw at any time: crew in the dock get away, anyone outside is left behind.</p>`,
      [{ label: "Begin ▶", primary: true, run: launch }],
    );
    $("space-dialog").oncancel = (ev) => ev.preventDefault();
  }
  async function launch() {
    C.busy = true;
    try {
      const out = await callJson("campaign_launch");
      if (out.error) { flash(out.error, true); return; }
      close();
      onLaunch(out);
    } finally { C.busy = false; }
  }
  function showReport(res, out) {
    const lines = (out.events || []).filter((e) => e.text && !["check_rolled", "contracts_offered"].includes(e.kind)).map((e) => `<div class="ev ${logClass(e)}">${esc(e.text)}</div>`).join("");
    dialog(`<div class="k">Debrief</div><h2>${res}</h2><div class="sp-log">${lines}</div>`, [{ label: "Back to the ship", primary: true }]);
  }
  function showOver() {
    const v = C.view;
    const win = v.outcome === "campaign_win";
    const arcDone = C.log.filter((e) => e.kind === "arc_advanced").map((e) => `<p class="outcome">${esc(e.text)}</p>`).join("");
    dialog(
      `<div class="k">Day ${v.day}</div><h2>${win ? "CAMPAIGN WON" : "CAMPAIGN LOST"}</h2><p>${esc(v.outcome_reason || "")}</p>${win ? arcDone : ""}`,
      [{ label: "New campaign", primary: true, run: newRun }, { label: "Skirmish", run: exit }],
    );
  }
  let flashTimer = null;
  function flash(text, bad = false) {
    if (bad) sfx.ui("deny");
    const el = $("space-flash");
    el.textContent = text; el.hidden = false;
    clearTimeout(flashTimer);
    flashTimer = setTimeout(() => (el.hidden = true), 4200);
  }

  // ---- open, close, start ------------------------------------------------------------------
  function open() {
    $("space").hidden = false;
    if (!C.open) { C.open = true; requestAnimationFrame(draw); }
    syncAudio();
    sfx.bed(false);
  }
  // Leaving for a mission or the skirmish: the mission tracks return and the ship falls quiet.
  function close() {
    $("space").hidden = true; C.open = false; tip(null); $("space-course").hidden = true;
    music.setScene("mission");
    ambience.set({ active: false });
    sfx.bed(true);
  }
  function exit() { close(); onExit(); }
  async function start(fresh = false, identity = null) {
    open();
    setStatus("Loading the campaign…");
    const saved = !fresh && localStorage.getItem(SAVE_KEY);
    let out = saved ? await callJson("campaign_load", saved).catch(() => null) : null;
    if (!out) {
      const seed = Math.floor(Math.random() * 1e6);
      out = await callJson("campaign_new", seed, identity ? JSON.stringify(identity) : "");
      C.log = [];
    }
    C.sel = null; C.tab = "jobs"; C.zoom = 1; C.panX = 0; C.panY = 0;
    take(out);
    afterAct({ events: out.log && !saved ? out.log : [] });
    if (!saved || fresh) dialog(`<div class="k">${esc(C.info.title)}</div><h2>The ${esc(C.view.ship.name)}</h2><p>${esc((out.log[0] || {}).text || "")}</p><p class="small muted">Click a station to plot a course. Missions use the usual tactical screen; wounds, deaths and kit carry over between them.</p>`, [{ label: "Begin", primary: true }]);
    setStatus("Campaign");
  }
  async function afterMission(out) {
    open();
    const win = (out.events || []).some((e) => e.kind === "mission_ended" && e.data.win);
    if (out.error) { flash(out.error, true); return; }
    if (out.view.transit || out.view.encounter) {
      C.report = win ? "Mission complete" : "Mission failed";
      take(out);
      showReport(C.report, out);
      C.report = null;
      afterActLater(out);
      return;
    }
    take(out);
    side(); top();
    if (out.view.outcome) return showOver();
    showReport(win ? "Mission complete" : "Mission failed", out);
  }
  function afterActLater(out) {
    const d = $("space-dialog");
    const go = () => { d.removeEventListener("close", go); afterAct({ events: [] }); };
    d.addEventListener("close", go);
  }

  $("sp-skirmish").onclick = exit;
  $("sp-new").onclick = async () => { if (await ask("Start a new campaign? The current one is lost.", { yes: "New campaign" })) newRun(); };
  $("sp-help").onclick = () => $("space-help").showModal();
  document.addEventListener("click", (ev) => { if (ev.target.closest("[data-close]")) selectDest(null); });

  return {
    start, open, close, afterMission, isOpen: () => C.open, state: C, hasSave: () => !!localStorage.getItem(SAVE_KEY),
    screenOf: (sid) => stationScreen(sid, C.view.day), // for automated checks
  };
}

function hexA(hex, a) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}
function lighten(hex) {
  const n = parseInt(hex.slice(1), 16);
  const f = (c) => Math.min(255, Math.round(c + (255 - c) * 0.45));
  return `rgb(${f((n >> 16) & 255)},${f((n >> 8) & 255)},${f(n & 255)})`;
}
