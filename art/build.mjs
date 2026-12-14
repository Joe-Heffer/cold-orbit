// Builds web/sprites/atlas.png and atlas.json from the Forma models in art/models.
//
//   node build.mjs              lint, model, render and pack everything
//   node build.mjs --lint-only  only lint the models
//   node build.mjs --sheet      also write build/sheet.png, a preview of every frame
//
// Each sprite in sprites.mjs names a model and optional parameters. Parameters are written as
// `name = value` lines ahead of the model text, so one model file can make several variants
// (full and cut-away walls, crew roles). Forma writes a GLB per sprite; render.html draws it in
// headless Chromium with a camera matching web/js/iso.js and packs the frames.
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, extname } from "node:path";
import { fileURLToPath } from "node:url";
import { SPRITES } from "./sprites.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const forma = join(here, "node_modules", ".bin", "forma-3d");
const buildDir = join(here, "build");
const outDir = join(here, "..", "web", "sprites");
const args = new Set(process.argv.slice(2));

function source(sprite) {
  const params = Object.entries(sprite.params || {}).map(([k, v]) =>
    `${k} = ${Array.isArray(v) ? `(${v.join(", ")})` : v}`);
  const body = readFileSync(join(here, "models", `${sprite.model}.forma`), "utf8");
  return `${params.join("\n")}\n${body}`;
}

function runForma(cmdArgs, input) {
  try {
    return execFileSync(forma, cmdArgs, { input, encoding: "utf8", stdio: ["pipe", "pipe", "pipe"] });
  } catch (e) {
    throw new Error(`forma ${cmdArgs[0]} failed:\n${e.stdout || ""}${e.stderr || ""}`);
  }
}

mkdirSync(buildDir, { recursive: true });

// 1. lint and model
for (const s of SPRITES) {
  if (s.glb) {
    const glbPath = join(here, "models", s.glb);
    if (!existsSync(glbPath)) throw new Error(`${s.name}: missing GLB ${glbPath}`);
    const magic = readFileSync(glbPath).subarray(0, 4).toString("ascii");
    if (magic !== "glTF") throw new Error(`${s.name}: invalid glTF header in ${s.glb}`);
    continue;
  }
  const src = source(s);
  let lint;
  try { lint = JSON.parse(runForma(["lint", "--json", "-"], src)); } catch (e) { throw new Error(`${s.name}: ${e.message}`); }
  const problems = (lint.diagnostics || lint.errors || []).filter((d) => (d.severity || "error") === "error");
  if (lint.ok === false || problems.length) throw new Error(`lint ${s.name}: ${JSON.stringify(lint)}`);
  if (args.has("--lint-only")) continue;
  writeFileSync(join(buildDir, `${s.name}.forma`), src);
  try { runForma(["eval", "--scene", "--strict", "--out", join(buildDir, `${s.name}.glb`), "-"], src); } catch (e) { throw new Error(`${s.name}: ${e.message}`); }
}
console.log(`${SPRITES.length} sprites checked${args.has("--lint-only") ? "" : " and ready"}`);
if (args.has("--lint-only")) process.exit(0);

// 2. render and pack
let playwright;
let usedFallback = false;
try {
  playwright = require("playwright");
} catch {
  playwright = require("playwright-core");
  usedFallback = true;
}
const { chromium } = playwright;
const executablePath = process.env.CHROME_EXECUTABLE_PATH || (usedFallback
  ? ["/opt/ms-playwright/chromium-1255/chrome-linux64/chrome", "/usr/bin/google-chrome"].find((p) => existsSync(p))
  : undefined);
const browser = await chromium.launch({
  ...(executablePath ? { executablePath } : {}),
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});
const page = await browser.newPage();
page.on("console", (m) => { if (m.type() === "error") console.error("page:", m.text()); });
page.on("pageerror", (e) => { throw e; });
const types = { ".html": "text/html", ".js": "text/javascript", ".glb": "model/gltf-binary" };
await page.route("http://art.local/**", (route) => {
  const path = new URL(route.request().url()).pathname;
  const file = path.startsWith("/three/") ? join(here, "node_modules", path)
    : path.startsWith("/glb/") ? join(buildDir, path.slice(5))
    : path.startsWith("/models/") ? join(here, "models", path.slice(8))
    : join(here, path);
  if (!existsSync(file)) return route.fulfill({ status: 404, body: "missing" });
  route.fulfill({ body: readFileSync(file), contentType: types[extname(file)] || "application/octet-stream" });
});
await page.goto("http://art.local/render.html");
await page.waitForFunction(() => window.ready === true);
for (const s of SPRITES) {
  const url = s.glb ? `/models/${s.glb}` : `/glb/${s.name}.glb`;
  const opts = {
    scale: s.scale ?? 1,
    rotZ: s.rotZ ?? 0,
    mirror: s.mirror ?? true,
    style: s.style ?? "forma",
  };
  await page.evaluate(([n, u, v, o]) => window.renderSprite(n, u, v, o), [s.name, url, s.views ?? 4, opts]);
}
const atlas = await page.evaluate(() => window.packAtlas());
mkdirSync(outDir, { recursive: true });
writeFileSync(join(outDir, "atlas.png"), Buffer.from(atlas.png.split(",")[1], "base64"));
const meta = {
  note: "Generated by art/build.mjs from art/models. Do not edit by hand.",
  scale: 2,
  width: atlas.width,
  height: atlas.height,
  sprites: Object.fromEntries(SPRITES.map((s) => [s.name, { views: s.views ?? 4 }])),
  frames: atlas.frames,
};
writeFileSync(join(outDir, "atlas.json"), JSON.stringify(meta, null, 1) + "\n");
console.log(`atlas ${atlas.width} x ${atlas.height}, ${Object.keys(atlas.frames).length} frames`);
if (args.has("--sheet")) {
  const png = await page.evaluate(() => window.sheet());
  writeFileSync(join(buildDir, "sheet.png"), Buffer.from(png.split(",")[1], "base64"));
  console.log("preview: art/build/sheet.png");
}
await browser.close();
