// Dark drafting film (the default) or warm paper. index.html sets html[data-theme] from storage
// before the page paints; this module switches it, tells the canvases (sheet.js) and keeps every
// button marked data-theme-toggle in step.

import { setSheetTheme } from "./sheet.js";
import { storage } from "./util.js";

export const THEME_KEY = "cold-orbit-theme";
const BAR = { dark: "#161a1f", light: "#ebe5d6" };

export const theme = () => (document.documentElement.dataset.theme === "light" ? "light" : "dark");

export function setTheme(t) {
  t = t === "light" ? "light" : "dark";
  document.documentElement.dataset.theme = t;
  storage.set(THEME_KEY, t);
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = BAR[t];
  setSheetTheme(t === "dark");
  syncButtons();
}

export const toggleTheme = () => setTheme(theme() === "dark" ? "light" : "dark");

function syncButtons() {
  const dark = theme() === "dark";
  for (const b of document.querySelectorAll("[data-theme-toggle]")) {
    b.textContent = b.classList.contains("icon") ? (dark ? "☀" : "☾") : (dark ? "Light sheet" : "Dark sheet");
    b.title = dark ? "Switch to the light paper sheet (Shift+T)" : "Switch to the dark sheet (Shift+T)";
    b.setAttribute("aria-label", b.title);
  }
}

export function initTheme() {
  setTheme(theme());
  for (const b of document.querySelectorAll("[data-theme-toggle]")) b.addEventListener("click", toggleTheme);
}
