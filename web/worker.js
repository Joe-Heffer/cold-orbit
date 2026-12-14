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

async function fetchJson(path) {
  return JSON.parse(await fetchText(path));
}

async function loadAssets() {
  const manifest = await fetchJson("manifest.json");
  if (manifest.bundle) {
    try {
      const b = await fetchJson(manifest.bundle);
      return {
        pyFiles: Object.entries(b.python),
        config: b.config,
        maps: b.maps,
        campaign: b.campaign || {},
      };
    } catch {
      // Fall back to individual files if the bundle is unavailable.
    }
  }
  const [pyFiles, config, mapEntries, campEntries] = await Promise.all([
    Promise.all(manifest.python.map(async (f) => [f.replace(/^py\//, ""), await fetchText(f)])),
    fetchText(manifest.config),
    Promise.all(manifest.maps.map(async (m) => [m, await fetchText(m)])),
    Promise.all(Object.entries(manifest.campaign || {}).map(async ([name, path]) => [name, await fetchText(path)])),
  ]);
  return {
    pyFiles,
    config,
    maps: Object.fromEntries(mapEntries),
    campaign: Object.fromEntries(campEntries),
  };
}

async function init() {
  const assetsPromise = loadAssets();
  postMessage({ progress: "Loading Python…" });
  py = await loadPyodide();
  postMessage({ progress: "Loading pydantic…" });
  await py.loadPackage("pydantic");
  postMessage({ progress: "Loading the game engine…" });
  const assets = await assetsPromise;
  const root = "/home/pyodide/site";
  const madeDirs = new Set();
  for (const [rel, text] of assets.pyFiles) {
    const dest = `${root}/${rel}`;
    const dir = dest.slice(0, dest.lastIndexOf("/"));
    if (!madeDirs.has(dir)) {
      madeDirs.add(dir);
      py.FS.mkdirTree(dir);
    }
    py.FS.writeFile(dest, text);
  }
  py.runPython(`import sys\nsys.path.insert(0, ${JSON.stringify(root)})`);
  texts.config = assets.config;
  texts.maps = assets.maps;
  api = py.pyimport("cold_orbit.web_api");
  const byName = Object.fromEntries(
    Object.entries(texts.maps).map(([p, t]) => [p.replace(/^.*\//, "").replace(/\.toml$/, ""), t])
  );
  api.set_data(JSON.stringify({ config: texts.config, maps: byName, campaign: assets.campaign }));
  postMessage({ ready: true, maps: Object.keys(texts.maps) });
}

const ready = init().catch((e) => postMessage({ fatal: String(e) }));

onmessage = async ({ data: { id, fn, args } }) => {
  await ready;
  try {
    let result;
    if (fn === "start") {
      const [mapName, seed, crew] = args;
      result = api.start(texts.maps[mapName], texts.config, seed, crew || "");
    } else if (fn === "loadout_options") {
      result = api.loadout_options(texts.config);
    } else {
      result = api[fn](...args);
    }
    postMessage({ id, result });
  } catch (e) {
    postMessage({ id, error: String(e) });
  }
};
