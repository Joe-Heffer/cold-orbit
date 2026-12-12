// The hero futuristic spaceship that glides across the prologue screen.
// Pure Canvas 2D procedural rendering, scaled cleanly at any DPR. Presentation only.
//
// Local coordinates: nose at +x (~148), stern at -x (~-136), dorsal at -y, ventral at +y.
// Sunlit from the upper-left (cool silver-blue highlights); underside catches warm golden
// bounce light from Saturn and its rings.

const TAU = Math.PI * 2;

function glowDot(ctx, x, y, r, inner, outer) {
  const g = ctx.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, inner);
  g.addColorStop(0.35, outer);
  g.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, TAU);
  ctx.fill();
}

function drawPlume(ctx, x0, y0, len, halfH, t, phase = 0, intensity = 1) {
  const flicker = 1 + 0.045 * Math.sin(t * 17 + phase) + 0.025 * Math.sin(t * 31 + phase * 2.1);
  const L = len * flicker;
  const H = halfH * (0.97 + 0.03 * Math.sin(t * 23 + phase));

  ctx.save();
  ctx.globalCompositeOperation = "lighter";

  // Broad outer ion aura.
  const outer = ctx.createLinearGradient(x0, y0, x0 - L * 1.18, y0);
  outer.addColorStop(0, `rgba(110, 215, 255, ${0.42 * intensity})`);
  outer.addColorStop(0.28, `rgba(60, 165, 255, ${0.22 * intensity})`);
  outer.addColorStop(0.68, `rgba(38, 110, 230, ${0.07 * intensity})`);
  outer.addColorStop(1, "rgba(30, 80, 200, 0)");
  ctx.fillStyle = outer;
  ctx.beginPath();
  ctx.moveTo(x0, y0 - H * 1.75);
  ctx.quadraticCurveTo(x0 - L * 0.45, y0 - H * 2.2, x0 - L * 1.18, y0);
  ctx.quadraticCurveTo(x0 - L * 0.45, y0 + H * 2.2, x0, y0 + H * 1.75);
  ctx.closePath();
  ctx.fill();

  // Tight electric-cyan plasma cone.
  const mid = ctx.createLinearGradient(x0, y0, x0 - L * 0.85, y0);
  mid.addColorStop(0, `rgba(225, 250, 255, ${0.92 * intensity})`);
  mid.addColorStop(0.2, `rgba(120, 225, 255, ${0.65 * intensity})`);
  mid.addColorStop(0.58, `rgba(55, 170, 255, ${0.22 * intensity})`);
  mid.addColorStop(1, "rgba(55, 170, 255, 0)");
  ctx.fillStyle = mid;
  ctx.beginPath();
  ctx.moveTo(x0, y0 - H);
  ctx.quadraticCurveTo(x0 - L * 0.35, y0 - H * 0.85, x0 - L * 0.85, y0);
  ctx.quadraticCurveTo(x0 - L * 0.35, y0 + H * 0.85, x0, y0 + H);
  ctx.closePath();
  ctx.fill();

  // White-hot fusion core at the nozzle throat.
  const core = ctx.createLinearGradient(x0, y0, x0 - L * 0.28, y0);
  core.addColorStop(0, `rgba(255, 255, 255, ${0.95 * intensity})`);
  core.addColorStop(0.55, `rgba(180, 242, 255, ${0.45 * intensity})`);
  core.addColorStop(1, "rgba(180, 242, 255, 0)");
  ctx.fillStyle = core;
  ctx.beginPath();
  ctx.moveTo(x0 + 1, y0 - H * 0.55);
  ctx.lineTo(x0 - L * 0.28, y0);
  ctx.lineTo(x0 + 1, y0 + H * 0.55);
  ctx.closePath();
  ctx.fill();

  // Pulsing Mach shock diamonds along the plasma axis.
  for (let i = 1; i <= 4; i++) {
    const dx = i * (L * 0.13) + Math.sin(t * 11 + i + phase) * 1.2;
    const w = H * (0.68 - i * 0.11);
    const a = (0.48 - i * 0.09) * intensity;
    if (a <= 0 || w <= 0.3) continue;
    ctx.fillStyle = `rgba(215, 248, 255, ${a})`;
    ctx.beginPath();
    ctx.moveTo(x0 - dx + w * 1.4, y0);
    ctx.lineTo(x0 - dx, y0 - w * 0.55);
    ctx.lineTo(x0 - dx - w * 1.6, y0);
    ctx.lineTo(x0 - dx, y0 + w * 0.55);
    ctx.closePath();
    ctx.fill();
  }

  // Drifting ion sparks in the wake.
  for (let i = 0; i < 9; i++) {
    const u = ((t * (0.65 + (i % 3) * 0.22) + i * 0.37 + phase) % 1);
    const px = x0 - (0.08 + u * 1.05) * L;
    const py = y0 + Math.sin(i * 4.3 + u * 5) * H * (0.35 + u * 1.15);
    const a = (1 - u) * (1 - u) * 0.55 * intensity;
    ctx.fillStyle = `rgba(170, 235, 255, ${a})`;
    ctx.fillRect(px, py - 0.5, 2.5 + (1 - u) * 3, 1);
  }

  // Soft nozzle throat halo.
  glowDot(ctx, x0 - 2, y0, H * 2.4, `rgba(210, 246, 255, ${0.55 * intensity})`, `rgba(79, 195, 247, ${0.2 * intensity})`);
  ctx.restore();
}

// Glowing thermal radiator fin (classic hard-sci-fi heat rejection panels).
function drawRadiatorWing(ctx, side, t) {
  // side: -1 = dorsal (upper/far), +1 = ventral (lower/near)
  ctx.save();
  const s = side;
  const xBase = -52, xTip = -104;
  const yBase = s * 10, yTip = s * 46;

  // Support boom.
  ctx.strokeStyle = s < 0 ? "#4c5f78" : "#2e394b";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(xBase + 6, yBase);
  ctx.lineTo(xTip + 14, yTip);
  ctx.moveTo(xBase - 22, yBase);
  ctx.lineTo(xTip - 2, yTip * 0.92);
  ctx.stroke();

  // Outer radiator frame.
  ctx.beginPath();
  ctx.moveTo(xBase + 4, yBase + s * 2);
  ctx.lineTo(xTip + 18, yTip);
  ctx.lineTo(xTip - 10, yTip - s * 3);
  ctx.lineTo(xBase - 30, yBase + s * 2);
  ctx.closePath();
  ctx.fillStyle = "#141923";
  ctx.fill();
  ctx.strokeStyle = s < 0 ? "rgba(155, 185, 220, 0.45)" : "rgba(240, 175, 110, 0.28)";
  ctx.lineWidth = 0.9;
  ctx.stroke();

  // Glowing ember heat-pipe panels (hotter near the manifold, cooler at the tip).
  const pulse = 0.92 + 0.08 * Math.sin(t * 1.4 + side);
  const grad = ctx.createLinearGradient(xBase - 12, yBase, xTip + 4, yTip);
  grad.addColorStop(0, `rgba(255, 138, 60, ${0.88 * pulse})`);
  grad.addColorStop(0.42, `rgba(232, 74, 34, ${0.76 * pulse})`);
  grad.addColorStop(0.82, `rgba(148, 28, 18, ${0.62 * pulse})`);
  grad.addColorStop(1, `rgba(82, 16, 14, ${0.45 * pulse})`);

  ctx.fillStyle = grad;
  const cols = 4;
  for (let c = 0; c < cols; c++) {
    const f0 = (c + 0.12) / cols;
    const f1 = (c + 0.88) / cols;
    const ax0 = xBase + 2 + (xBase - 28 - (xBase + 2)) * f0;
    const ax1 = xBase + 2 + (xBase - 28 - (xBase + 2)) * f1;
    const bx0 = xTip + 16 + (xTip - 8 - (xTip + 16)) * f0;
    const bx1 = xTip + 16 + (xTip - 8 - (xTip + 16)) * f1;
    ctx.beginPath();
    ctx.moveTo(ax0, yBase + s * 4.5);
    ctx.lineTo(bx0, yTip - s * 2.5);
    ctx.lineTo(bx1, yTip - s * 3.5);
    ctx.lineTo(ax1, yBase + s * 4.5);
    ctx.closePath();
    ctx.fill();
  }

  // Subtle dark transverse louvers across the radiator.
  ctx.strokeStyle = "rgba(12, 15, 22, 0.55)";
  ctx.lineWidth = 0.85;
  for (let r = 1; r <= 4; r++) {
    const f = r / 5;
    const y = yBase + (yTip - yBase) * f;
    const xl = xBase - 30 + (xTip - 10 - (xBase - 30)) * f;
    const xr = xBase + 4 + (xTip + 18 - (xBase + 4)) * f;
    ctx.beginPath();
    ctx.moveTo(xl, y);
    ctx.lineTo(xr, y);
    ctx.stroke();
  }

  // Faint warm glow halo around the radiator.
  ctx.globalCompositeOperation = "lighter";
  const mx = (xBase + xTip) * 0.5 - 6;
  const my = (yBase + yTip) * 0.5;
  glowDot(ctx, mx, my, 24, `rgba(255, 105, 45, ${0.14 * pulse})`, `rgba(210, 55, 20, ${0.05 * pulse})`);
  ctx.restore();
}

// 3D foreshortened rotating centrifuge habitat ring.
// half: "back" (drawn behind spine, cos(a) < 0) or "front" (drawn over spine, cos(a) >= 0).
function drawCentrifuge(ctx, cx, rx, ry, t, half) {
  const spin = t * 0.42;
  const isFront = half === "front";
  const segs = 28;

  ctx.save();
  // Radial spokes (4 main structural spokes).
  for (let k = 0; k < 4; k++) {
    const a = spin + (k * TAU) / 4;
    const ca = Math.cos(a), sa = Math.sin(a);
    if (isFront ? ca < 0 : ca >= 0) continue;
    const sx = cx + ca * rx;
    const sy = sa * ry;
    ctx.strokeStyle = isFront ? (sa < 0 ? "#7c95b0" : "#3a495e") : "#1d2534";
    ctx.lineWidth = isFront ? 2.4 : 1.8;
    ctx.beginPath();
    ctx.moveTo(cx, 0);
    ctx.lineTo(sx, sy);
    ctx.stroke();
    // Collar joint at the rim.
    ctx.fillStyle = isFront ? "#93adc9" : "#2a3446";
    ctx.beginPath();
    ctx.arc(sx, sy, isFront ? 2.4 : 1.7, 0, TAU);
    ctx.fill();
  }

  // Segmented torus ring.
  for (let i = 0; i < segs; i++) {
    const a0 = spin + (i / segs) * TAU;
    const a1 = spin + ((i + 1) / segs) * TAU;
    const am = (a0 + a1) * 0.5;
    const cam = Math.cos(am), sam = Math.sin(am);
    if (isFront ? cam < 0 : cam >= 0) continue;

    const x0 = cx + Math.cos(a0) * rx, y0 = Math.sin(a0) * ry;
    const x1 = cx + Math.cos(a1) * rx, y1 = Math.sin(a1) * ry;

    // Outer metallic ring body: top catches sunlight, bottom catches Saturn bounce.
    const sunAmt = Math.max(0, -sam * 0.75 + cam * 0.35);
    const saturnAmt = Math.max(0, sam * 0.7);
    const baseR = isFront ? 38 + sunAmt * 118 + saturnAmt * 52 : 20 + sunAmt * 38;
    const baseG = isFront ? 48 + sunAmt * 132 + saturnAmt * 38 : 26 + sunAmt * 44;
    const baseB = isFront ? 64 + sunAmt * 145 + saturnAmt * 16 : 36 + sunAmt * 54;

    ctx.strokeStyle = `rgb(${baseR | 0},${baseG | 0},${baseB | 0})`;
    ctx.lineWidth = isFront ? 6.2 : 4.8;
    ctx.lineCap = "butt";
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();

    // Specular edge highlight on the sunlit rim.
    if (isFront && sunAmt > 0.25) {
      ctx.strokeStyle = `rgba(225, 242, 255, ${sunAmt * 0.55})`;
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.moveTo(x0 - 1.2, y0 - 1.2);
      ctx.lineTo(x1 - 1.2, y1 - 1.2);
      ctx.stroke();
    }

    // Lit habitat viewport windows sliding around the ring!
    if (i % 2 === 0) {
      const wx = cx + cam * rx;
      const wy = sam * ry;
      const vis = isFront ? 0.55 + 0.45 * cam : 0.28;
      ctx.fillStyle = i % 6 === 0
        ? `rgba(145, 232, 255, ${vis})`
        : `rgba(255, 214, 138, ${vis})`;
      ctx.fillRect(wx - 1.1, wy - 0.9, 2.2, 1.8);
    }
  }
  ctx.restore();
}

function drawEngineBell(ctx, x, y, len, rIn, rOut) {
  // Metallic thruster bell with cooling ribs and glowing throat.
  const g = ctx.createLinearGradient(x, y - rOut, x, y + rOut);
  g.addColorStop(0, "#7f95ae");
  g.addColorStop(0.28, "#3e4e64");
  g.addColorStop(0.65, "#19202e");
  g.addColorStop(1, "#4a3b2e"); // subtle Saturn bounce on underside
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.moveTo(x + len, y - rIn);
  ctx.lineTo(x, y - rOut);
  ctx.lineTo(x, y + rOut);
  ctx.lineTo(x + len, y + rIn);
  ctx.closePath();
  ctx.fill();

  ctx.strokeStyle = "rgba(195, 222, 248, 0.35)";
  ctx.lineWidth = 0.7;
  ctx.stroke();

  // Magnetic containment rings around the nozzle.
  ctx.strokeStyle = "rgba(120, 215, 255, 0.55)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(x + len * 0.35, y - rOut * 0.88);
  ctx.lineTo(x + len * 0.35, y + rOut * 0.88);
  ctx.moveTo(x + len * 0.7, y - rOut * 0.74);
  ctx.lineTo(x + len * 0.7, y + rOut * 0.74);
  ctx.stroke();

  // Glowing nozzle exit rim.
  ctx.strokeStyle = "rgba(180, 240, 255, 0.9)";
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.moveTo(x, y - rOut * 0.85);
  ctx.lineTo(x, y + rOut * 0.85);
  ctx.stroke();
}

// Occasional delicate cold-gas RCS manoeuvring puff.
function drawRcsPuff(ctx, x, y, dx, dy, t, period, offset) {
  const u = ((t + offset) % period) / period;
  if (u > 0.08) return;
  const k = u / 0.08;
  const a = Math.sin(k * Math.PI) * 0.42;
  const len = 8 + k * 14;
  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  const g = ctx.createLinearGradient(x, y, x + dx * len, y + dy * len);
  g.addColorStop(0, `rgba(210, 242, 255, ${a})`);
  g.addColorStop(1, "rgba(160, 220, 255, 0)");
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(x + dx * len - dy * 3.5, y + dy * len + dx * 3.5);
  ctx.lineTo(x + dx * len + dy * 3.5, y + dy * len - dx * 3.5);
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

export function drawPrologueShip(ctx, x, y, scale, t, angle, { alpha = 1 } = {}) {
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.scale(scale, scale);

  // 1. Plasma drive plumes (drawn first so engine bells sit cleanly over the throat).
  drawPlume(ctx, -128, -9.5, 165, 5.4, t, 0.0, 1.0);
  drawPlume(ctx, -128, 9.5, 165, 5.4, t, 1.9, 1.0);
  drawPlume(ctx, -118, 0, 115, 3.4, t, 3.7, 0.8);

  // 2. Far-side (dorsal) glowing thermal radiator wing.
  drawRadiatorWing(ctx, -1, t);

  // 3. Back half of the 3D rotating centrifuge habitat ring.
  drawCentrifuge(ctx, -14, 15, 42, t, "back");

  // 4. Aft engineering block & drive nacelles.
  drawEngineBell(ctx, -128, -9.5, 18, 4.2, 6.2);
  drawEngineBell(ctx, -128, 9.5, 18, 4.2, 6.2);
  drawEngineBell(ctx, -118, 0, 13, 3.0, 4.2);

  // Engineering reactor cowling.
  const engGrad = ctx.createLinearGradient(0, -16, 0, 16);
  engGrad.addColorStop(0, "#6d849e");
  engGrad.addColorStop(0.32, "#35455b");
  engGrad.addColorStop(0.7, "#161d2b");
  engGrad.addColorStop(1, "#3d3328");
  ctx.fillStyle = engGrad;
  ctx.beginPath();
  ctx.moveTo(-112, -14);
  ctx.lineTo(-76, -15.5);
  ctx.lineTo(-68, -11);
  ctx.lineTo(-68, 11);
  ctx.lineTo(-76, 15.5);
  ctx.lineTo(-112, 14);
  ctx.closePath();
  ctx.fill();
  ctx.strokeStyle = "rgba(180, 210, 240, 0.35)";
  ctx.lineWidth = 0.8;
  ctx.stroke();

  // Subtle cyan reactor core vents on engineering block.
  for (let i = 0; i < 4; i++) {
    ctx.fillStyle = `rgba(95, 215, 255, ${0.45 + 0.15 * Math.sin(t * 3 + i)})`;
    ctx.fillRect(-104 + i * 7, -3.5, 4.2, 1.5);
    ctx.fillRect(-104 + i * 7, 2.0, 4.2, 1.5);
  }

  // 5. Midship structural truss spine & cryo-fuel spheres / cargo modules.
  ctx.fillStyle = "#18202e";
  ctx.fillRect(-68, -7.5, 112, 15);

  // Exposed structural ribs & X-bracing along the spine.
  ctx.strokeStyle = "#4d6078";
  ctx.lineWidth = 1.1;
  ctx.beginPath();
  for (let gx = -64; gx <= 36; gx += 12) {
    ctx.moveTo(gx, -8.5);
    ctx.lineTo(gx, 8.5);
    if (gx < 36) {
      ctx.moveTo(gx, -7.5);
      ctx.lineTo(gx + 12, 7.5);
    }
  }
  ctx.stroke();

  // Dorsal & ventral spine rails (sunlit top, warm Saturn-bounce bottom).
  ctx.strokeStyle = "#8ca4bf";
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ctx.moveTo(-68, -8.5);
  ctx.lineTo(44, -8.5);
  ctx.stroke();
  ctx.strokeStyle = "#5c4a38";
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.moveTo(-68, 8.5);
  ctx.lineTo(44, 8.5);
  ctx.stroke();

  // Cryo-propellant spheres tucked along the aft-mid truss.
  for (const [tx, ty, tr] of [[-54, -9, 6.2], [-40, -9, 6.2], [-54, 9, 6.2], [-40, 9, 6.2]]) {
    const tg = ctx.createRadialGradient(tx - tr * 0.35, ty - tr * 0.4, 0.6, tx, ty, tr);
    tg.addColorStop(0, "#b8cee6");
    tg.addColorStop(0.45, "#4d6078");
    tg.addColorStop(0.85, "#192232");
    tg.addColorStop(1, "#4e3c2c");
    ctx.fillStyle = tg;
    ctx.beginPath();
    ctx.arc(tx, ty, tr, 0, TAU);
    ctx.fill();
    ctx.strokeStyle = "rgba(255,255,255,0.16)";
    ctx.lineWidth = 0.5;
    ctx.stroke();
  }

  // Modular freight pods forward of the centrifuge.
  for (let i = 0; i < 3; i++) {
    const px = 8 + i * 12;
    const pg = ctx.createLinearGradient(px, -13, px, 13);
    pg.addColorStop(0, "#758ca6");
    pg.addColorStop(0.4, "#2d3c52");
    pg.addColorStop(0.75, "#141c2a");
    pg.addColorStop(1, "#46382b");
    ctx.fillStyle = pg;
    ctx.fillRect(px, -12.5, 9.5, 25);
    ctx.strokeStyle = "rgba(190, 218, 245, 0.28)";
    ctx.lineWidth = 0.6;
    ctx.strokeRect(px, -12.5, 9.5, 25);
    // Tiny amber cargo-lock indicator.
    ctx.fillStyle = "rgba(255, 195, 110, 0.65)";
    ctx.fillRect(px + 2, -10.5, 5.5, 1.3);
  }

  // 6. Main forward armoured hull & tapered command prow.
  const hullGrad = ctx.createLinearGradient(42, -17, 42, 17);
  hullGrad.addColorStop(0, "#9ab2cc");
  hullGrad.addColorStop(0.22, "#5c728c");
  hullGrad.addColorStop(0.52, "#2b394e");
  hullGrad.addColorStop(0.82, "#141b29");
  hullGrad.addColorStop(1, "#4c3c2d"); // Saturn warm reflected bounce

  ctx.fillStyle = hullGrad;
  ctx.beginPath();
  ctx.moveTo(42, -14.5);
  ctx.lineTo(86, -15);
  ctx.lineTo(126, -7.5);
  ctx.lineTo(138, -2.5);
  ctx.lineTo(138, 3);
  ctx.lineTo(122, 8.5);
  ctx.lineTo(82, 14.5);
  ctx.lineTo(42, 14);
  ctx.closePath();
  ctx.fill();

  // Sunlit upper carapace facet (catches crisp silver-blue light).
  const topFacet = ctx.createLinearGradient(42, -15, 136, -3);
  topFacet.addColorStop(0, "rgba(215, 236, 255, 0.28)");
  topFacet.addColorStop(0.6, "rgba(185, 215, 245, 0.16)");
  topFacet.addColorStop(1, "rgba(235, 248, 255, 0.34)");
  ctx.fillStyle = topFacet;
  ctx.beginPath();
  ctx.moveTo(42, -14.5);
  ctx.lineTo(86, -15);
  ctx.lineTo(126, -7.5);
  ctx.lineTo(138, -2.5);
  ctx.lineTo(120, -2);
  ctx.lineTo(82, -5.5);
  ctx.lineTo(42, -5);
  ctx.closePath();
  ctx.fill();

  // Warm Saturn-shine rim reflection along the ventral keel.
  ctx.strokeStyle = "rgba(248, 192, 118, 0.52)";
  ctx.lineWidth = 1.25;
  ctx.beginPath();
  ctx.moveTo(44, 13.8);
  ctx.lineTo(82, 14.3);
  ctx.lineTo(122, 8.3);
  ctx.lineTo(137, 2.8);
  ctx.stroke();

  // Crisp sunlit dorsal ridge highlight.
  ctx.strokeStyle = "rgba(225, 244, 255, 0.72)";
  ctx.lineWidth = 1.1;
  ctx.beginPath();
  ctx.moveTo(42, -14.5);
  ctx.lineTo(86, -15);
  ctx.lineTo(126, -7.5);
  ctx.lineTo(138, -2.5);
  ctx.stroke();

  // Hull livery stripe (Cold Orbit teal-cyan & industrial amber).
  ctx.fillStyle = "rgba(79, 195, 247, 0.42)";
  ctx.beginPath();
  ctx.moveTo(64, -14.2);
  ctx.lineTo(72, -14.3);
  ctx.lineTo(66, 14);
  ctx.lineTo(58, 13.8);
  ctx.closePath();
  ctx.fill();
  ctx.fillStyle = "rgba(255, 188, 92, 0.55)";
  ctx.beginPath();
  ctx.moveTo(74, -14.4);
  ctx.lineTo(77, -14.5);
  ctx.lineTo(71, 14.1);
  ctx.lineTo(68, 14);
  ctx.closePath();
  ctx.fill();

  // Recessed armour panel seams.
  ctx.strokeStyle = "rgba(10, 15, 24, 0.55)";
  ctx.lineWidth = 0.75;
  ctx.beginPath();
  ctx.moveTo(86, -14.8); ctx.lineTo(82, 14.2);
  ctx.moveTo(108, -10.8); ctx.lineTo(104, 11.2);
  ctx.moveTo(44, -4.8); ctx.lineTo(135, -1.5);
  ctx.moveTo(44, 4.5); ctx.lineTo(124, 5.5);
  ctx.stroke();

  // Stepped dorsal command bridge tower.
  ctx.fillStyle = "#4e637d";
  ctx.beginPath();
  ctx.moveTo(68, -14.8);
  ctx.lineTo(76, -21.5);
  ctx.lineTo(96, -21.5);
  ctx.lineTo(105, -12.5);
  ctx.closePath();
  ctx.fill();
  ctx.strokeStyle = "rgba(220, 242, 255, 0.65)";
  ctx.lineWidth = 0.85;
  ctx.stroke();

  // Panoramic glowing cyan bridge observation strip.
  ctx.fillStyle = "#b8f2ff";
  ctx.fillRect(84, -19.4, 11, 2.2);
  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  glowDot(ctx, 90, -18.3, 9, "rgba(140, 235, 255, 0.45)", "rgba(79, 195, 247, 0.12)");
  ctx.restore();

  // Forward illuminated cabin window arrays (warm gold + occasional cyan telemetry).
  for (let i = 0; i < 8; i++) {
    const wx = 49 + i * 6.5;
    if (i === 2 || i === 5) continue;
    ctx.fillStyle = i === 6 ? "rgba(145, 235, 255, 0.85)" : "rgba(255, 218, 150, 0.85)";
    ctx.fillRect(wx, -1.6, 2.6, 1.3);
  }
  for (let i = 0; i < 5; i++) {
    const wx = 86 + i * 6.2;
    ctx.fillStyle = "rgba(255, 215, 145, 0.78)";
    ctx.fillRect(wx, 1.8, 2.4, 1.2);
  }

  // Twin forward sensor booms, lidar antenna & comms dish.
  ctx.strokeStyle = "#9ab4cf";
  ctx.lineWidth = 1.05;
  ctx.beginPath();
  ctx.moveTo(134, -3.5); ctx.lineTo(154, -5.2);
  ctx.moveTo(136, 1.2); ctx.lineTo(149, 2.2);
  // Dorsal comms mast on bridge.
  ctx.moveTo(81, -21.5); ctx.lineTo(79, -28.5);
  ctx.stroke();

  // Small parabolic dish on ventral prow.
  ctx.strokeStyle = "#7c94b0";
  ctx.lineWidth = 1.1;
  ctx.beginPath();
  ctx.arc(106, 14.5, 4.2, 0.25, Math.PI - 0.25);
  ctx.stroke();

  // 7. Front half of the 3D rotating centrifuge habitat ring (over the spine!).
  drawCentrifuge(ctx, -14, 15, 42, t, "front");

  // 8. Near-side (ventral) glowing thermal radiator wing.
  drawRadiatorWing(ctx, 1, t);

  // 9. Navigation strobes & running beacons.
  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  // Red port beacon (aft-dorsal radiator tip) — steady pulse.
  if ((t * 1.15) % 1 < 0.22) {
    glowDot(ctx, -102, -45, 10, "rgba(255, 120, 110, 0.95)", "rgba(255, 65, 65, 0.35)");
  }
  // Cyan-green starboard beacon (aft-ventral radiator tip).
  if ((t * 1.15 + 0.5) % 1 < 0.22) {
    glowDot(ctx, -102, 45, 10, "rgba(140, 255, 215, 0.95)", "rgba(60, 220, 175, 0.32)");
  }
  // White-cyan anti-collision strobe on the bridge mast & nose tip.
  if ((t * 0.85) % 1 < 0.1) {
    glowDot(ctx, 79, -28.5, 12, "rgba(235, 250, 255, 0.98)", "rgba(120, 215, 255, 0.38)");
  }
  if ((t * 0.85 + 0.35) % 1 < 0.12) {
    glowDot(ctx, 154, -5.2, 9, "rgba(255, 232, 185, 0.92)", "rgba(255, 185, 95, 0.3)");
  }
  ctx.restore();

  // 10. Subtle RCS attitude-control gas puffs.
  drawRcsPuff(ctx, 124, -7.5, -0.15, -1, t, 7.3, 1.2);
  drawRcsPuff(ctx, -105, 14, -0.15, 1, t, 7.3, 4.8);

  ctx.restore();
}
