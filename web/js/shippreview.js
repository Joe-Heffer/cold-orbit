// Ship preview: the Kittiwake as a 3D model you can turn and zoom, with her current state beside
// her. Presentation only. The model is web/models/kittiwake.glb, built from Concept E in
// docs/ship-concepts.md (see docs/browser-build.md). three.js (mapped in index.html's import map) loads from
// cdn.jsdelivr.net, the CDN that already serves Pyodide, the first time the screen opens; the rest of the game never needs it.

import { reducedMotion } from "./feel.js";
import { $, esc } from "./util.js";

const MODEL_URL = "models/kittiwake.glb";

// Parts of the ship to fly the camera to. `at` is in the model's own frame (metres, glTF Y-up,
// bow towards +Z), `from` is where the camera sits relative to it.
const PARTS = [
  { id: "whole", name: "Whole ship", at: [0, 0, 0], from: [62, 34, 70], text: "A Ring Miners’ Union ice hauler, about sixty-six metres from scoop to nozzles: broad, flat and built to work, not to be admired. Rust-red and cream co-operative paint under the scrapes." },
  { id: "scoop", name: "Bow scoop", at: [0, -4, 27], from: [18, 10, 34], text: "A toothed intake between two pontoons, made to bite ice out of Saturn’s rings. Frost never quite leaves the teeth." },
  { id: "well", name: "Cargo well", at: [0, 1, 4], from: [10, 30, 22], text: "An open well behind the scoop where ring ice rides in heavy netting. Most jobs fill it with something other than ice." },
  { id: "radiators", name: "Radiators", at: [14, -2, -2], from: [26, 12, 14], text: "Tilted panels and coolant runs down both flanks. She runs hot: firing and burning build heat, and venting it through these costs a beat." },
  { id: "bridge", name: "Bridge", at: [0, 5, -17], from: [-16, 12, 18], text: "A small cab perched high at the stern, where the four stations sit: helm, guns, engines and sensors." },
  { id: "drive", name: "Drive", at: [0, -4, -30], from: [-26, 10, -36], text: "Two engine pods, four nozzles apiece, firing past the aft hatch. The glow at each exit is where the plume leaves." },
];

let three = null;   // { THREE, OrbitControls, GLTFLoader } once loaded
let view = null;    // the running scene while the dialog is open
let getShip = () => null;

// The campaign layer tells the preview where to read the ship's current state from.
export function setShipSource(fn) { getShip = fn || (() => null); }

async function loadThree() {
  if (three) return three;
  const [THREE, { OrbitControls }, { GLTFLoader }] = await Promise.all([
    import("three"),
    import("three/addons/controls/OrbitControls.js"),
    import("three/addons/loaders/GLTFLoader.js"),
  ]);
  three = { THREE, OrbitControls, GLTFLoader };
  return three;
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
  const d = dialog();
  const name = (ship && ship.name) || "Kittiwake";
  d.innerHTML = `<div class="spv-wrap">
    <div class="spv-stage"><canvas aria-label="The ${esc(name)}, a 3D model: drag to turn, scroll or pinch to zoom"></canvas><p class="spv-status small muted">Loading the model…</p>
      <p class="spv-hint small muted">Drag to turn · scroll to zoom · right-drag to pan</p></div>
    <div class="spv-side">
      <h2>The ${esc(name)}</h2>
      <div class="spv-parts" role="group" aria-label="Parts of the ship">${PARTS.map((p, i) => `<button data-part="${p.id}" class="${i ? "" : "on"}">${p.name}</button>`).join("")}</div>
      <p class="spv-text">${PARTS[0].text}</p>
      <h3>State</h3>${statsHtml(ship)}
      <div class="row end" style="margin-top:auto"><form method="dialog"><button class="primary">Close</button></form></div>
    </div></div>`;
  d.showModal();
  d.querySelectorAll("[data-part]").forEach((b) => (b.onclick = () => focusPart(b.dataset.part)));
  try {
    await start(d);
  } catch (err) {
    console.error(err);
    const st = d.querySelector(".spv-status");
    if (st) st.textContent = "The model could not be loaded (it needs a connection to cdn.jsdelivr.net the first time).";
  }
}

async function start(d) {
  const { THREE, OrbitControls, GLTFLoader } = await loadThree();
  if (!d.open) return;
  stop();
  const canvas = d.querySelector("canvas");
  const stage = d.querySelector(".spv-stage");
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x05070c);
  const camera = new THREE.PerspectiveCamera(36, 1, 0.5, 2000);
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.minDistance = 18;
  controls.maxDistance = 220;
  controls.autoRotate = !reducedMotion();
  controls.autoRotateSpeed = 0.6;

  // Cold sunlight from the upper left, a warm bounce from a gas giant below, a faint fill.
  const sun = new THREE.DirectionalLight(0xf4f8ff, 3.2);
  sun.position.set(-60, 70, 40);
  const bounce = new THREE.DirectionalLight(0xffb36b, 0.9);
  bounce.position.set(30, -60, -20);
  scene.add(sun, bounce, new THREE.HemisphereLight(0x9fb7d8, 0x2a1d14, 0.55));
  scene.add(stars(THREE));

  const gltf = await new GLTFLoader().loadAsync(MODEL_URL);
  const ship = gltf.scene;
  ship.traverse((o) => {
    if (o.isMesh) o.material.vertexColors = true;
  });
  scene.add(ship);
  const glows = engineGlows(THREE, ship);
  scene.add(glows);

  const st = d.querySelector(".spv-status");
  if (st) st.remove();

  const resize = () => {
    const w = stage.clientWidth, h = stage.clientHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / Math.max(1, h);
    camera.updateProjectionMatrix();
  };
  const ro = new ResizeObserver(resize);
  ro.observe(stage);
  resize();

  view = { THREE, renderer, scene, camera, controls, ro, glows, raf: 0, fly: null, t0: performance.now() };
  focusPart("whole", true);
  controls.addEventListener("start", () => { if (view) view.fly = null; });

  const tick = (now) => {
    if (!view) return;
    view.raf = requestAnimationFrame(tick);
    if (view.fly) {
      const f = view.fly, k = Math.min(1, (now - f.t) / f.ms), e = 1 - (1 - k) ** 3;
      camera.position.lerpVectors(f.p0, f.p1, e);
      controls.target.lerpVectors(f.q0, f.q1, e);
      if (k >= 1) view.fly = null;
    }
    const flick = reducedMotion() ? 1 : 0.85 + 0.15 * Math.sin((now - view.t0) / 70) * Math.sin((now - view.t0) / 173);
    glows.children.forEach((g) => g.scale.setScalar(g.userData.size * flick));
    controls.update();
    renderer.render(scene, camera);
  };
  view.raf = requestAnimationFrame(tick);
}

function stop() {
  if (!view) return;
  cancelAnimationFrame(view.raf);
  view.ro.disconnect();
  view.controls.dispose();
  view.scene.traverse((o) => {
    if (o.geometry) o.geometry.dispose();
    if (o.material) [].concat(o.material).forEach((m) => { if (m.map) m.map.dispose(); m.dispose(); });
  });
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
  if (instant || reducedMotion()) {
    camera.position.copy(p1);
    controls.target.copy(q1);
    view.fly = null;
    return;
  }
  view.fly = { t: performance.now(), ms: 900, p0: camera.position.clone(), p1, q0: controls.target.clone(), q1 };
}

// A sphere of faint points, far enough out that they never cross the ship.
function stars(THREE) {
  let s = 7;
  const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647);
  const pos = [];
  for (let i = 0; i < 1400; i++) {
    const u = rnd() * 2 - 1, a = rnd() * Math.PI * 2, r = 700 + rnd() * 300, q = Math.sqrt(1 - u * u);
    pos.push(r * q * Math.cos(a), r * u, r * q * Math.sin(a));
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  return new THREE.Points(g, new THREE.PointsMaterial({ color: 0xc8d6ee, size: 1.6, sizeAttenuation: false }));
}

// Soft cyan sprites at the nozzle exits. The model stores them in Blender's frame (Z up,
// stern towards +Y), so turn them into glTF's (Y up, stern towards -Z).
function engineGlows(THREE, ship) {
  const group = new THREE.Group();
  let exits = [];
  ship.traverse((o) => { if (o.userData && Array.isArray(o.userData.engines)) exits = o.userData.engines; });
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d");
  const grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, "rgba(220,250,255,1)");
  grad.addColorStop(0.35, "rgba(120,220,240,.55)");
  grad.addColorStop(1, "rgba(120,220,240,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 64, 64);
  const tex = new THREE.CanvasTexture(c);
  for (const [x, y, z] of exits) {
    const m = new THREE.SpriteMaterial({ map: tex, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true });
    const sp = new THREE.Sprite(m);
    sp.position.set(x, z, -y - 0.6);
    sp.userData.size = 4.2;
    sp.scale.setScalar(4.2);
    group.add(sp);
  }
  return group;
}

// Any element with data-ship-preview opens the preview.
document.addEventListener("click", (ev) => {
  const b = ev.target.closest && ev.target.closest("[data-ship-preview]");
  if (b) openShipPreview();
});
