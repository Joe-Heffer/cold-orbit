// Ship preview: the Kittiwake as a 3D model you can turn and zoom, with her current state beside
// her. Presentation only. The model is web/models/kittiwake.glb, built by art/kittiwake/build.py
// (see docs/browser-build.md). three.js 0.170.0 is self-hosted in web/vendor/three/ and
// lazy-loaded only when the preview first opens (no external CDN or import map needed).

import { reducedMotion } from "./feel.js";
import { $, esc } from "./util.js";

const MODEL_URL = new URL("../models/kittiwake.glb", import.meta.url).href;

// Parts of the ship to fly the camera to. `at` is in the model's own frame (metres, glTF Y-up,
// bow towards +Z), `from` is where the camera sits relative to it.
const PARTS = [
  { id: "whole", name: "Whole ship", at: [0, 0, 0], from: [54, 27, 60], text: "A Ring Miners’ Union ice hauler, about sixty-six metres from scoop to nozzles: broad, flat and built to work, not to be admired. Rust-red and cream co-operative paint under the scrapes and frost." },
  { id: "scoop", name: "Bow scoop", at: [0, -3.5, 26], from: [18, 9, 32], text: "A toothed intake between two pontoons, made to bite ice out of Saturn’s rings. Frost never quite leaves the teeth." },
  { id: "well", name: "Cargo well", at: [0, 1, 3.5], from: [12, 26, 20], text: "An open well behind the scoop where ring ice rides in heavy netting under a dorsal propellant rack. Most jobs fill it with something other than ice." },
  { id: "radiators", name: "Radiators", at: [13.5, -2, -1.5], from: [24, 9, 13], text: "Tilted panels and coolant runs down both flanks. She runs hot: firing and burning build heat, and venting it through these costs a beat." },
  { id: "bridge", name: "Bridge", at: [0, 5, -17], from: [18, 10, 18], text: "A small cab perched high at the stern, where the four stations sit: helm, guns, engines and sensors." },
  { id: "drive", name: "Drive", at: [0, -3.5, -30], from: [24, 8, -33], text: "Two engine pods, four nozzles apiece, firing past the aft hatch. The glow at each exit is where the plume leaves." },
];

let three = null;   // { THREE, OrbitControls, GLTFLoader } once loaded
let view = null;    // the running scene while the dialog is open
let loadToken = 0;  // incremented on open/stop to cancel stale async loads
let getShip = () => null;

// The campaign layer tells the preview where to read the ship's current state from.
export function setShipSource(fn) { getShip = fn || (() => null); }

async function loadThree() {
  if (three) return three;
  const [THREE, { OrbitControls }, { GLTFLoader }] = await Promise.all([
    import("../vendor/three/three.module.min.js"),
    import("../vendor/three/OrbitControls.js"),
    import("../vendor/three/GLTFLoader.js"),
  ]);
  three = { THREE, OrbitControls, GLTFLoader };
  return three;
}

function tagStage(err, stage) {
  const wrapped = err instanceof Error ? err : new Error(String(err));
  if (!wrapped.shipPreviewStage) wrapped.shipPreviewStage = stage;
  return wrapped;
}

function createRenderer(THREE, canvas) {
  try {
    return new THREE.WebGLRenderer({ canvas, antialias: true });
  } catch (firstErr) {
    try {
      return new THREE.WebGLRenderer({ canvas, antialias: false });
    } catch (err) {
      throw tagStage(err || firstErr, "webgl");
    }
  }
}

function disposeObject(root) {
  if (!root) return;
  const disposedTex = new Set();
  const texSlots = ["map", "normalMap", "roughnessMap", "metalnessMap", "emissiveMap", "aoMap", "alphaMap"];
  root.traverse((o) => {
    if (o.geometry) o.geometry.dispose();
    if (o.material) {
      for (const m of [].concat(o.material)) {
        for (const slot of texSlots) {
          if (m[slot] && !disposedTex.has(m[slot])) {
            disposedTex.add(m[slot]);
            m[slot].dispose();
          }
        }
        m.dispose();
      }
    }
  });
}

function dialog() {
  let d = $("ship-preview");
  if (!d) {
    d = document.createElement("dialog");
    d.id = "ship-preview";
    d.setAttribute("aria-label", "Ship preview");
    document.body.appendChild(d);
    d.addEventListener("close", stop);
  }
  return d;
}

function statsHtml(s) {
  if (!s) return `<p class="small muted">Start a campaign to see her hull, fuel and fittings here.</p>`;
  const bar = (n, max, cls) => `<div class="spv-bar ${cls}"><i style="width:${max ? Math.round((100 * n) / max) : 0}%"></i></div>`;
  let h = `<div class="spv-stat"><span>Hull</span><b>${s.hull}/${s.hull_max}</b></div>${bar(s.hull, s.hull_max, s.hull * 3 < s.hull_max ? "low" : "")}`;
  h += `<div class="spv-stat"><span>Fuel</span><b>${s.fuel}/${s.fuel_max}</b></div>${bar(s.fuel, s.fuel_max, "fuel")}`;
  h += `<div class="spv-stat"><span>Cargo</span><b>${s.cargo_max}</b></div>`;
  if (s.speed) h += `<div class="spv-stat"><span>Cruise</span><b>${s.speed.cruise.toFixed(2)} AU a day</b></div>`;
  h += `<div class="small muted" style="margin-top:6px">${s.upgrades && s.upgrades.length ? `Fitted: ${s.upgrades.map(esc).join(", ")}` : "No refits yet: every shipyard upgrade bolts on somewhere."}</div>`;
  return h;
}

// Open the preview. `ship` is the campaign view's ship (with upgrade names already resolved),
// or nothing on the title screen.
export async function openShipPreview(ship = getShip()) {
  return show(ship, null);
}

// A new campaign's first screen: the ship turning in the dock with a name to give her. Resolves
// with the chosen name, or null when the player goes back. `names` is the pool the dice draws from.
export function christenShip(name, names, nameMax = 24) {
  return new Promise((resolve) => {
    let cur = name;
    show({ name }, { name, names, nameMax, get: () => cur, set: (v) => { cur = v; }, resolve });
  });
}

async function show(ship, christen) {
  const d = dialog();
  stop();
  const token = ++loadToken;
  const name = (ship && ship.name) || "Kittiwake";
  const side = christen
    ? `<div class="k small muted">Your ship</div>
      <label class="spv-name"><input id="spv-name" maxlength="${christen.nameMax}" spellcheck="false" aria-label="Ship name" value="${esc(christen.name)}">
        <button type="button" class="dice" id="spv-dice" title="Another ship name" aria-label="Another ship name">🎲</button></label>
      <p class="small muted">Give her a name. It follows her through every contract, and the crew come next.</p>`
    : `<h2>The ${esc(name)}</h2>`;
  const state = christen ? "" : `<h3>State</h3>${statsHtml(ship)}`;
  const foot = christen
    ? `<div class="row end" style="margin-top:auto"><button type="button" id="spv-back" title="Back to the title (Esc)">Back</button><button type="button" id="spv-go" class="primary" title="Meet the crew (Enter)">Meet the crew ▶</button></div>`
    : `<div class="row end" style="margin-top:auto"><form method="dialog"><button class="primary">Close</button></form></div>`;
  d.classList.toggle("christening", !!christen);
  d.innerHTML = `<div class="spv-wrap">
    <div class="spv-stage"><canvas aria-label="The ${esc(name)}, a 3D model: drag to turn, scroll or pinch to zoom"></canvas><div class="spv-status small muted">Loading the model…</div>
      <p class="spv-hint small muted">Drag to turn · scroll to zoom · right-drag to pan</p>
      <div class="spv-modes" role="group" aria-label="Lighting mode"><button type="button" data-mode="orbit" class="on">Orbit</button><button type="button" data-mode="dock">Dock</button></div></div>
    <div class="spv-side">
      ${side}
      <div class="spv-parts" role="group" aria-label="Parts of the ship">${PARTS.map((p, i) => `<button type="button" data-part="${p.id}" class="${i ? "" : "on"}">${p.name}</button>`).join("")}</div>
      <p class="spv-text">${PARTS[0].text}</p>
      ${state}
      ${foot}
    </div></div>`;
  if (christen) {
    const input = d.querySelector("#spv-name");
    let settled = false;
    const finish = (value) => { if (settled) return; settled = true; d.removeEventListener("close", onClose); d.removeEventListener("keydown", onKey); if (d.open) d.close(); christen.resolve(value); };
    const onClose = () => finish(null); // Esc
    const onKey = (e) => { if (e.key === "Enter" && !e.target.closest("button")) { e.preventDefault(); finish(input.value.split(/\s+/).join(" ").trim() || christen.name); } };
    d.addEventListener("close", onClose);
    d.addEventListener("keydown", onKey);
    input.oninput = () => christen.set(input.value);
    d.querySelector("#spv-dice").onclick = () => {
      const pool = christen.names.filter((n) => n !== input.value);
      input.value = pool[Math.floor(Math.random() * pool.length)];
      christen.set(input.value);
    };
    d.querySelector("#spv-go").onclick = () => finish(input.value.split(/\s+/).join(" ").trim() || christen.name);
    d.querySelector("#spv-back").onclick = () => finish(null);
  }
  if (!d.open) d.showModal();
  if (christen) d.querySelector("#spv-name").focus();
  d.querySelectorAll("[data-part]").forEach((b) => (b.onclick = () => focusPart(b.dataset.part)));
  d.querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => setLightingMode(b.dataset.mode)));
  try {
    await start(d, token);
  } catch (err) {
    console.error("Ship preview failed:", err);
    if (token !== loadToken || !d.open) return;
    const st = d.querySelector(".spv-status");
    if (!st) return;
    if (err && err.shipPreviewStage === "webgl") {
      st.textContent = "The 3D view could not start (WebGL 2 is not available in this browser).";
      return;
    }
    const msg = document.createElement("span");
    msg.textContent = err && (err.shipPreviewStage === "three" || err.shipPreviewStage === "model")
      ? "The ship model could not be loaded. Check your connection and try again."
      : "The 3D view could not be opened.";
    const retry = document.createElement("button");
    retry.type = "button";
    retry.textContent = "Try again";
    retry.onclick = () => show(ship, christen);
    st.replaceChildren(msg, retry);
  }
}

async function start(d, token) {
  let mod;
  try {
    mod = await loadThree();
  } catch (err) {
    throw tagStage(err, "three");
  }
  if (token !== loadToken || !d.open) return;

  const { THREE, OrbitControls, GLTFLoader } = mod;
  let gltf;
  try {
    gltf = await new GLTFLoader().loadAsync(MODEL_URL);
  } catch (err) {
    throw tagStage(err, "model");
  }
  if (token !== loadToken || !d.open) {
    disposeObject(gltf.scene);
    return;
  }

  let renderer = null;
  let scene = null;
  let envRT = null;
  let controls = null;
  let ro = null;

  try {
    const canvas = d.querySelector("canvas");
    const stage = d.querySelector(".spv-stage");
    renderer = createRenderer(THREE, canvas);
    renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    scene = new THREE.Scene();
    scene.background = new THREE.Color(0x04070e);
    try {
      envRT = buildOrbitalEnv(THREE, renderer);
      scene.environment = envRT.texture;
    } catch (err) {
      console.warn("Ship preview orbital environment map unavailable:", err);
      if (envRT) envRT.dispose();
      envRT = null;
    }

    const camera = new THREE.PerspectiveCamera(36, 1, 0.5, 2600);
    controls = new OrbitControls(camera, canvas);
    controls.enableDamping = true;
    controls.minDistance = 18;
    controls.maxDistance = 220;
    controls.autoRotate = !reducedMotion();
    controls.autoRotateSpeed = 0.55;

    // Four-light space rig: cold sunlight (shadows), icy ring-shine rim, warm gas-giant bounce,
    // soft hemisphere fill, plus local practical lights at the drive nozzles and bridge windows.
    const sun = new THREE.DirectionalLight(0xf6faff, 3.4);
    sun.position.set(36, 72, 58);
    sun.castShadow = true;
    const shadowSize = Math.min(2048, renderer.capabilities.maxTextureSize || 2048);
    sun.shadow.mapSize.set(shadowSize, shadowSize);
    sun.shadow.camera.left = -44;
    sun.shadow.camera.right = 44;
    sun.shadow.camera.top = 44;
    sun.shadow.camera.bottom = -44;
    sun.shadow.camera.near = 20;
    sun.shadow.camera.far = 175;
    sun.shadow.bias = -0.0004;
    sun.shadow.normalBias = 0.08;

    const rim = new THREE.DirectionalLight(0x78cbff, 1.75);
    rim.position.set(-62, 34, -56);

    const bounce = new THREE.DirectionalLight(0xffb363, 1.25);
    bounce.position.set(26, -58, -18);

    const bowFill = new THREE.DirectionalLight(0xcce4ff, 0.45);
    bowFill.position.set(12, 14, 70);

    const hemi = new THREE.HemisphereLight(0x90b6e0, 0x3b2614, 0.45);

    const plumeLight = new THREE.PointLight(0x52dcff, 22, 42, 1.7);
    plumeLight.position.set(0, -2, -35);

    const bridgeLight = new THREE.PointLight(0x62d9f0, 4.5, 14, 2);
    bridgeLight.position.set(0, 6.5, -10.5);

    scene.add(sun, rim, bounce, bowFill, hemi, plumeLight, bridgeLight);
    scene.add(stars(THREE));
    const saturn = saturnBackdrop(THREE);
    scene.add(saturn);
    const dust = ringDust(THREE);
    scene.add(dust);

    const ship = gltf.scene;
    ship.traverse((o) => {
      if (!o.isMesh) return;
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      for (const m of mats) {
        m.vertexColors = Boolean(o.geometry.attributes.color);
        if (m.name === "EngineCore") m.emissiveIntensity = 1.65;
        else if (m.name === "BridgeGlass") { m.emissiveIntensity = 1.25; m.envMapIntensity = 1.5; }
        else if (m.name === "RingIce") { m.emissiveIntensity = 0.65; m.envMapIntensity = 1.35; }
        else if (m.name === "DarkMetal" || m.name === "CopperPipes") { m.envMapIntensity = 1.35; }
        else if (m.name === "RadiatorLouvers") { m.emissiveIntensity = 0.75; m.envMapIntensity = 1.05; }
        else if (m.name.startsWith("Light")) { m.emissiveIntensity = 1.9; }
        else m.envMapIntensity = 0.8;
        m.needsUpdate = true;
      }
      const emissiveOnly = mats.every((m) => m.name === "EngineCore" || m.name.startsWith("Light"));
      o.castShadow = !emissiveOnly;
      o.receiveShadow = !emissiveOnly;
    });
    scene.add(ship);

    const plumes = enginePlumes(THREE, ship);
    scene.add(plumes);
    const beacons = navBeaconHalos(THREE, ship);
    scene.add(beacons);

    const st = d.querySelector(".spv-status");
    if (st) st.remove();

    const resize = () => {
      const w = stage.clientWidth, h = stage.clientHeight;
      renderer.setSize(w, h, false);
      camera.aspect = w / Math.max(1, h);
      camera.updateProjectionMatrix();
      if (view) view.dirty = true;
    };
    ro = new ResizeObserver(resize);
    ro.observe(stage);
    resize();

    view = {
      THREE, renderer, scene, camera, controls, ro, envRT,
      lights: { sun, rim, bounce, bowFill, hemi, plumeLight, bridgeLight },
      saturn, dust, plumes, beacons,
      raf: 0, fly: null, t0: performance.now(), mode: "orbit", dirty: true,
    };
    setLightingMode("orbit");
    focusPart("whole", true);
    controls.addEventListener("start", () => { if (view) { view.fly = null; view.dirty = true; } });
    controls.addEventListener("change", () => { if (view) view.dirty = true; });

    const tick = (now) => {
      if (!view) return;
      view.raf = requestAnimationFrame(tick);
      const dtSec = (now - view.t0) * 0.001;
      if (view.fly) {
        const f = view.fly, k = Math.min(1, (now - f.t) / f.ms), e = 1 - (1 - k) ** 3;
        camera.position.lerpVectors(f.p0, f.p1, e);
        controls.target.lerpVectors(f.q0, f.q1, e);
        if (k >= 1) view.fly = null;
        view.dirty = true;
      }
      const rm = reducedMotion();
      const flick = rm ? 1 : 0.88 + 0.12 * Math.sin(dtSec * 14.3) * Math.sin(dtSec * 5.8);
      plumes.children.forEach((p) => {
        p.userData.halo.scale.setScalar(p.userData.haloSize * flick);
        p.userData.cones.scale.set(1, 1, 0.88 + 0.16 * flick);
      });
      plumeLight.intensity = (view.mode === "orbit" ? 22 : 12) * flick;
      beacons.children.forEach((b) => {
        if (b.userData.blink) {
          const pulse = rm ? 1 : 0.35 + 0.65 * Math.max(0, Math.sin(dtSec * 3.1));
          b.scale.setScalar(b.userData.size * (0.75 + 0.35 * pulse));
          b.material.opacity = 0.35 + 0.65 * pulse;
        }
      });
      if (!rm) dust.rotation.y = dtSec * 0.008;
      const moved = controls.update();
      if (!rm || view.dirty || moved) {
        renderer.render(scene, camera);
        view.dirty = false;
      }
    };
    view.raf = requestAnimationFrame(tick);
  } catch (err) {
    if (ro) ro.disconnect();
    if (controls) controls.dispose();
    disposeObject(scene);
    if (gltf && gltf.scene && gltf.scene.parent !== scene) disposeObject(gltf.scene);
    if (envRT) envRT.dispose();
    if (renderer) renderer.dispose();
    throw err;
  }
}

function setLightingMode(mode) {
  const d = $("ship-preview");
  if (d) d.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("on", b.dataset.mode === mode));
  if (!view) return;
  view.mode = mode;
  view.dirty = true;
  const { sun, rim, bounce, bowFill, hemi, plumeLight, bridgeLight } = view.lights;
  if (mode === "dock") {
    view.scene.background.setHex(0x0b101b);
    view.scene.environmentIntensity = 1.25;
    sun.color.setHex(0xfffaf2);
    sun.intensity = 2.55;
    sun.position.set(42, 68, 52);
    rim.color.setHex(0xbdd6f5);
    rim.intensity = 2.25;
    bounce.color.setHex(0xb4cae2);
    bounce.intensity = 1.9;
    bowFill.intensity = 1.1;
    hemi.color.setHex(0xd0deef);
    hemi.groundColor.setHex(0x5c6472);
    hemi.intensity = 1.15;
    plumeLight.intensity = 12;
    bridgeLight.intensity = 3;
    view.saturn.visible = false;
    view.dust.visible = false;
  } else {
    view.scene.background.setHex(0x04070e);
    view.scene.environmentIntensity = 1.0;
    sun.color.setHex(0xf6faff);
    sun.intensity = 3.4;
    sun.position.set(36, 72, 58);
    rim.color.setHex(0x78cbff);
    rim.intensity = 1.75;
    bounce.color.setHex(0xffb363);
    bounce.intensity = 1.25;
    bowFill.intensity = 0.45;
    hemi.color.setHex(0x90b6e0);
    hemi.groundColor.setHex(0x3b2614);
    hemi.intensity = 0.45;
    plumeLight.intensity = 22;
    bridgeLight.intensity = 4.5;
    view.saturn.visible = true;
    view.dust.visible = true;
  }
}

function stop() {
  loadToken++;
  if (!view) return;
  cancelAnimationFrame(view.raf);
  view.ro.disconnect();
  view.controls.dispose();
  disposeObject(view.scene);
  if (view.envRT) view.envRT.dispose();
  view.renderer.dispose();
  view = null;
}

function focusPart(id, instant = false) {
  const p = PARTS.find((x) => x.id === id);
  const d = $("ship-preview");
  if (!p || !d) return;
  d.querySelectorAll("[data-part]").forEach((b) => b.classList.toggle("on", b.dataset.part === id));
  const text = d.querySelector(".spv-text");
  if (text) text.textContent = p.text;
  if (!view) return;
  const { THREE, camera, controls } = view;
  const q1 = new THREE.Vector3(...p.at);
  const p1 = q1.clone().add(new THREE.Vector3(...p.from));
  controls.autoRotate = id === "whole" && !reducedMotion();
  view.dirty = true;
  if (instant || reducedMotion()) {
    camera.position.copy(p1);
    controls.target.copy(q1);
    view.fly = null;
    return;
  }
  view.fly = { t: performance.now(), ms: 900, p0: camera.position.clone(), p1, q0: controls.target.clone(), q1 };
}

// Procedural equirectangular orbital environment map for realistic PBR metal, glass, and ice reflections.
function buildOrbitalEnv(THREE, renderer) {
  const c = document.createElement("canvas");
  c.width = 512;
  c.height = 256;
  const g = c.getContext("2d");
  const sky = g.createLinearGradient(0, 0, 0, 256);
  sky.addColorStop(0.0, "#040812");
  sky.addColorStop(0.42, "#0b1628");
  sky.addColorStop(0.54, "#1e2e44");
  sky.addColorStop(0.70, "#50351d");
  sky.addColorStop(1.0, "#7c5228");
  g.fillStyle = sky;
  g.fillRect(0, 0, 512, 256);

  // Bright cold solar reflection hotspot upper-front-starboard
  const sun = g.createRadialGradient(340, 58, 2, 340, 58, 92);
  sun.addColorStop(0, "rgba(255,255,255,1)");
  sun.addColorStop(0.25, "rgba(215,235,255,0.65)");
  sun.addColorStop(1, "rgba(120,165,220,0)");
  g.fillStyle = sun;
  g.fillRect(0, 0, 512, 256);

  // Subtle cool icy ring-shine reflection strip along opposite horizon
  const ring = g.createRadialGradient(115, 118, 8, 115, 118, 120);
  ring.addColorStop(0, "rgba(130,205,245,0.48)");
  ring.addColorStop(1, "rgba(40,80,120,0)");
  g.fillStyle = ring;
  g.fillRect(0, 0, 512, 256);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.mapping = THREE.EquirectangularReflectionMapping;
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envRT = pmrem.fromEquirectangular(tex);
  tex.dispose();
  pmrem.dispose();
  return envRT;
}

// Multi-hue starfield sphere far outside the camera orbit bounds.
function stars(THREE) {
  let s = 7;
  const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647);
  const pos = [];
  const col = [];
  const palette = [
    [0.82, 0.88, 1.0],
    [1.0, 0.96, 0.88],
    [0.72, 0.84, 1.0],
    [1.0, 0.86, 0.72],
  ];
  for (let i = 0; i < 1800; i++) {
    const u = rnd() * 2 - 1, a = rnd() * Math.PI * 2, r = 1300 + rnd() * 450, q = Math.sqrt(1 - u * u);
    pos.push(r * q * Math.cos(a), r * u, r * q * Math.sin(a));
    const p = palette[Math.floor(rnd() * palette.length)];
    const br = 0.45 + 0.55 * rnd();
    col.push(p[0] * br, p[1] * br, p[2] * br);
  }
  const c = document.createElement("canvas");
  c.width = c.height = 32;
  const ctx = c.getContext("2d");
  const grad = ctx.createRadialGradient(16, 16, 0, 16, 16, 16);
  grad.addColorStop(0, "rgba(255,255,255,1)");
  grad.addColorStop(0.4, "rgba(220,235,255,0.6)");
  grad.addColorStop(1, "rgba(220,235,255,0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 32, 32);

  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  return new THREE.Points(
    g,
    new THREE.PointsMaterial({
      size: 2.3,
      sizeAttenuation: false,
      vertexColors: true,
      map: new THREE.CanvasTexture(c),
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    }),
  );
}

// Distant Saturn-like gas giant and ring plane low on the horizon behind the ship's orbit.
function saturnBackdrop(THREE) {
  const group = new THREE.Group();
  group.position.set(-220, -490, -760);

  // Subtly banded ochre-umber planetary canvas texture with upper limb atmospheric darkening
  const pc = document.createElement("canvas");
  pc.width = 512;
  pc.height = 256;
  const pg = pc.getContext("2d");
  const bands = pg.createLinearGradient(0, 0, 0, 256);
  bands.addColorStop(0.0, "#3a2f24");
  bands.addColorStop(0.18, "#6a5842");
  bands.addColorStop(0.32, "#8f795b");
  bands.addColorStop(0.46, "#b09872");
  bands.addColorStop(0.55, "#877052");
  bands.addColorStop(0.68, "#a28a66");
  bands.addColorStop(0.84, "#67543e");
  bands.addColorStop(1.0, "#322820");
  pg.fillStyle = bands;
  pg.fillRect(0, 0, 512, 256);
  for (let y = 16; y < 240; y += 9) {
    pg.fillStyle = y % 18 === 0 ? "rgba(255,240,210,0.08)" : "rgba(40,28,16,0.12)";
    pg.fillRect(0, y, 512, 4);
  }
  const planetTex = new THREE.CanvasTexture(pc);
  planetTex.colorSpace = THREE.SRGBColorSpace;
  const planet = new THREE.Mesh(
    new THREE.SphereGeometry(270, 44, 30),
    new THREE.MeshStandardMaterial({ map: planetTex, roughness: 0.94, metalness: 0.0, envMapIntensity: 0.14 }),
  );
  planet.scale.set(1, 0.902, 1);
  group.add(planet);

  // Faint radial ice ring texture
  const rc = document.createElement("canvas");
  rc.width = 256;
  rc.height = 16;
  const rg = rc.getContext("2d");
  const rGrad = rg.createLinearGradient(0, 0, 256, 0);
  rGrad.addColorStop(0.0, "rgba(170,155,132,0)");
  rGrad.addColorStop(0.15, "rgba(182,168,142,0.22)");
  rGrad.addColorStop(0.46, "rgba(212,198,174,0.44)");
  rGrad.addColorStop(0.56, "rgba(130,118,104,0.08)");
  rGrad.addColorStop(0.62, "rgba(204,190,168,0.34)");
  rGrad.addColorStop(0.92, "rgba(172,160,142,0.18)");
  rGrad.addColorStop(1.0, "rgba(172,160,142,0)");
  rg.fillStyle = rGrad;
  rg.fillRect(0, 0, 256, 16);
  const ringTex = new THREE.CanvasTexture(rc);
  ringTex.colorSpace = THREE.SRGBColorSpace;

  const rGeom = new THREE.RingGeometry(330, 590, 96, 1);
  const pos = rGeom.attributes.position;
  const uv = rGeom.attributes.uv;
  const v3 = new THREE.Vector3();
  for (let i = 0; i < pos.count; i++) {
    v3.fromBufferAttribute(pos, i);
    uv.setXY(i, (v3.length() - 330) / (590 - 330), 0.5);
  }
  const ring = new THREE.Mesh(
    rGeom,
    new THREE.MeshBasicMaterial({ map: ringTex, side: THREE.DoubleSide, transparent: true, opacity: 0.45, depthWrite: false }),
  );
  ring.rotation.x = Math.PI * 0.42;
  ring.rotation.y = 0.24;
  group.add(ring);

  group.rotation.z = -0.22;
  return group;
}

// Sparse distant drifting ice ring motes well outside the camera orbit bounds.
function ringDust(THREE) {
  let s = 19;
  const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647);
  const pos = [];
  for (let i = 0; i < 220; i++) {
    const a = rnd() * Math.PI * 2;
    const r = 135 + rnd() * 230;
    const y = (rnd() - 0.5) * 90;
    pos.push(r * Math.cos(a), y, r * Math.sin(a));
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  return new THREE.Points(
    g,
    new THREE.PointsMaterial({ color: 0xbadcf0, size: 1.5, sizeAttenuation: false, transparent: true, opacity: 0.48 }),
  );
}

// Wispy crossed-plane Gaussian cyan thruster plumes + nozzle exit halos.
// The model stores nozzle exits in Blender's frame (Z up, stern towards +Y), converted to glTF (Y up, stern -Z).
function enginePlumes(THREE, ship) {
  const group = new THREE.Group();
  let exits = [];
  ship.traverse((o) => { if (o.userData && Array.isArray(o.userData.engines)) exits = o.userData.engines; });

  // Throat halo texture
  const hc = document.createElement("canvas");
  hc.width = hc.height = 64;
  const hg = hc.getContext("2d");
  const hGrad = hg.createRadialGradient(32, 32, 0, 32, 32, 32);
  hGrad.addColorStop(0, "rgba(210,250,255,0.92)");
  hGrad.addColorStop(0.32, "rgba(72,208,250,0.48)");
  hGrad.addColorStop(1, "rgba(50,180,245,0)");
  hg.fillStyle = hGrad;
  hg.fillRect(0, 0, 64, 64);
  const haloTex = new THREE.CanvasTexture(hc);

  // 2D Gaussian wispy plume texture (top y=0 is nozzle mouth, bottom y=128 is aft tail)
  const pw = 64, ph = 128;
  const pc = document.createElement("canvas");
  pc.width = pw;
  pc.height = ph;
  const pg = pc.getContext("2d");
  const img = pg.createImageData(pw, ph);
  const data = img.data;
  for (let y = 0; y < ph; y++) {
    const t = y / (ph - 1); // 0 at nozzle mouth, 1 at tail
    const sigma = 0.42 * (1.0 - 0.58 * t) + 0.14;
    const lenFade = (1.0 - t) ** 1.75;
    const mach = 0.88 + 0.12 * Math.cos(t * 20.0);
    const coreT = Math.exp(-t * 5.2);
    for (let x = 0; x < pw; x++) {
      const dx = Math.abs(x - (pw - 1) * 0.5) / ((pw - 1) * 0.5);
      const radial = Math.exp(-((dx / sigma) ** 2) * 1.9);
      const alpha = Math.min(1, radial * lenFade * mach * (0.48 + 0.36 * coreT));
      const idx = (y * pw + x) * 4;
      data[idx] = Math.round(58 + 165 * coreT * radial);
      data[idx + 1] = Math.round(196 + 56 * coreT * radial);
      data[idx + 2] = 255;
      data[idx + 3] = Math.round(alpha * 255);
    }
  }
  pg.putImageData(img, 0, 0);
  const plumeTex = new THREE.CanvasTexture(pc);
  plumeTex.colorSpace = THREE.SRGBColorSpace;

  const basePlane = new THREE.PlaneGeometry(3.2, 11.2);
  basePlane.translate(0, -5.6, 0);
  basePlane.rotateX(Math.PI / 2);

  const plumeMat = new THREE.MeshBasicMaterial({
    map: plumeTex,
    transparent: true,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    side: THREE.DoubleSide,
  });
  const haloMat = new THREE.SpriteMaterial({ map: haloTex, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true });

  for (const [bx, by, bz] of exits) {
    const unit = new THREE.Group();
    const exitPos = new THREE.Vector3(bx, bz, -by);
    const sp = new THREE.Sprite(haloMat);
    sp.position.copy(exitPos).add(new THREE.Vector3(0, 0, 0.55));
    sp.scale.setScalar(2.8);
    unit.add(sp);

    const cones = new THREE.Group();
    cones.position.copy(exitPos).add(new THREE.Vector3(0, 0, 0.70));
    for (let k = 0; k < 3; k++) {
      const card = new THREE.Mesh(basePlane, plumeMat);
      card.rotation.z = (k * Math.PI) / 3;
      cones.add(card);
    }
    unit.add(cones);

    unit.userData = { halo: sp, haloSize: 2.8, cones };
    group.add(unit);
  }
  return group;
}

// Subtle additive glow sprites at navigation beacons and bow worklights exported in extras.navLights.
function navBeaconHalos(THREE, ship) {
  const group = new THREE.Group();
  let specs = [];
  ship.traverse((o) => { if (o.userData && Array.isArray(o.userData.navLights)) specs = o.userData.navLights; });
  if (!specs.length) return group;

  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d");
  const grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, "rgba(255,255,255,0.95)");
  grad.addColorStop(0.35, "rgba(255,255,255,0.40)");
  grad.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 64, 64);
  const tex = new THREE.CanvasTexture(c);

  for (const l of specs) {
    const m = new THREE.SpriteMaterial({
      map: tex,
      color: new THREE.Color(l.color),
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      transparent: true,
    });
    const sp = new THREE.Sprite(m);
    sp.position.set(l.pos[0], l.pos[1], l.pos[2]);
    sp.scale.setScalar(l.size || 1.8);
    sp.userData = { size: l.size || 1.8, blink: Boolean(l.blink) };
    group.add(sp);
  }
  return group;
}

// Any element with data-ship-preview opens the preview.
document.addEventListener("click", (ev) => {
  const b = ev.target.closest && ev.target.closest("[data-ship-preview]");
  if (b) openShipPreview();
});
