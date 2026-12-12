// Render web/icons/icon.svg to the PNG app icons listed in web/app.webmanifest.
// Usage: node scripts/make_icons.mjs   (needs Node and Playwright with Chromium)
// The PNGs are committed; run this again only after changing the SVG.

import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const dir = join(dirname(fileURLToPath(import.meta.url)), "..", "web", "icons");
const svg = readFileSync(join(dir, "icon.svg"), "utf8");

const icons = [
  { file: "icon-192.png", size: 192, scale: 1 },
  { file: "icon-512.png", size: 512, scale: 1 },
  { file: "apple-touch-icon.png", size: 180, scale: 1 },
  // maskable: keep the artwork inside the central safe zone so launchers can crop it
  { file: "icon-maskable-512.png", size: 512, scale: 0.78 },
];

const browser = await chromium.launch();
for (const { file, size, scale } of icons) {
  const page = await browser.newPage({ viewport: { width: size, height: size } });
  const inner = Math.round(size * scale);
  await page.setContent(`<body style="margin:0;background:#070b18;display:grid;place-items:center;height:${size}px">
    <div style="width:${inner}px;height:${inner}px">${svg.replace("<svg ", `<svg width="${inner}" height="${inner}" `)}</div></body>`);
  await page.screenshot({ path: join(dir, file), omitBackground: false });
  await page.close();
  console.log(`web/icons/${file}`);
}
await browser.close();
