// Runs the Cold Orbit engine in Pyodide, off the main thread.
// Messages in: {id, fn, args}. Messages out: {id, result} or {id, error}.
const PYODIDE_VERSION = "0.27.7";
importScripts(`https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/pyodide.js`);

let py = null;
let api = null;
const texts = {};

async function init() {
  postMessage({ progress: "Loading Python…" });
  py = await loadPyodide();
  postMessage({ progress: "Loading pydantic…" });
  await py.loadPackage("pydantic");
  postMessage({ progress: "Loading the game engine…" });
  const manifest = await (await fetch("manifest.json")).json();
  const root = "/home/pyodide/site";
  const files = await Promise.all(
    manifest.python.map(async (f) => [f, await (await fetch(f)).text()])
  );
  for (const [f, text] of files) {
    const dest = `${root}/${f.replace(/^py\//, "")}`;
    py.FS.mkdirTree(dest.slice(0, dest.lastIndexOf("/")));
    py.FS.writeFile(dest, text);
  }
  py.runPython(`import sys\nsys.path.insert(0, ${JSON.stringify(root)})`);
  texts.config = await (await fetch(manifest.config)).text();
  texts.maps = {};
  for (const m of manifest.maps) {
    texts.maps[m] = await (await fetch(m)).text();
  }
  const campaign = {};
  for (const [name, path] of Object.entries(manifest.campaign || {})) {
    campaign[name] = await (await fetch(path)).text();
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
