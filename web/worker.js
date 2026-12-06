// Runs the Cold Orbit engine in Pyodide, off the main thread.
// Messages in: {id, fn, args}. Messages out: {id, result} or {id, error}.
const PYODIDE_VERSION = "0.27.7";
importScripts(`https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/pyodide.js`);

let py = null;
let api = null;
const texts = {};

async function fetchText(path) {
  const res = await fetch(path);
  if (!res.ok) {
    const hint = path === "manifest.json" ? " (run `uv run python scripts/build_web.py` first)" : "";
    throw new Error(`Could not load ${path} (HTTP ${res.status})${hint}`);
  }
  return res.text();
}

async function init() {
  postMessage({ progress: "Loading Python…" });
  py = await loadPyodide();
  postMessage({ progress: "Loading pydantic…" });
  await py.loadPackage("pydantic");
  postMessage({ progress: "Loading the game engine…" });
  const manifest = JSON.parse(await fetchText("manifest.json"));
  const root = "/home/pyodide/site";
  const files = await Promise.all(
    manifest.python.map(async (f) => [f, await fetchText(f)])
  );
  for (const [f, text] of files) {
    const dest = `${root}/${f.replace(/^py\//, "")}`;
    py.FS.mkdirTree(dest.slice(0, dest.lastIndexOf("/")));
    py.FS.writeFile(dest, text);
  }
  py.runPython(`import sys\nsys.path.insert(0, ${JSON.stringify(root)})`);
  texts.config = await fetchText(manifest.config);
  texts.maps = {};
  for (const m of manifest.maps) {
    texts.maps[m] = await fetchText(m);
  }
  const campaign = {};
  for (const [name, path] of Object.entries(manifest.campaign || {})) {
    campaign[name] = await fetchText(path);
  }
  api = py.pyimport("cold_orbit.web_api");
  const byName = Object.fromEntries(Object.entries(texts.maps).map(([p, t]) => [p.replace(/^.*\//, "").replace(/\.toml$/, ""), t]));
  api.set_data(JSON.stringify({ config: texts.config, maps: byName, campaign }));
  postMessage({ ready: true, maps: Object.keys(texts.maps) });
}

const ready = init().catch((e) => postMessage({ fatal: String(e) }));

onmessage = async ({ data: { id, fn, args } }) => {
  await ready;
  try {
    let result;
    if (fn === "start") {
      const [mapName, seed] = args;
      result = api.start(texts.maps[mapName], texts.config, seed);
    } else {
      result = api[fn](...args);
    }
    postMessage({ id, result });
  } catch (e) {
    postMessage({ id, error: String(e) });
  }
};
