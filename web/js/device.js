// Full-screen and install-to-home-screen buttons, and the service worker that makes the page
// installable. Every button with data-fullscreen or data-install is wired up; each is hidden
// where the browser cannot do what it offers (an iPhone has no full-screen API, an installed
// game needs no install button, an itch.io frame can do neither).

import { ask } from "./ask.js";

const root = document.documentElement;
const fsElement = () => document.fullscreenElement || document.webkitFullscreenElement || null;
const fsEnabled = () => !!(document.fullscreenEnabled || document.webkitFullscreenEnabled);
const standalone = () =>
  matchMedia("(display-mode: standalone), (display-mode: fullscreen)").matches || navigator.standalone === true;
const isIos = () =>
  /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const framed = () => { try { return window.self !== window.top; } catch { return true; } };

export async function toggleFullscreen() {
  try {
    if (fsElement()) {
      await (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    } else {
      const go = root.requestFullscreen || root.webkitRequestFullscreen;
      await go.call(root, { navigationUI: "hide" });
      // a phone held sideways stays sideways; ignored where the browser refuses
      if (screen.orientation && screen.orientation.lock && matchMedia("(pointer: coarse)").matches) {
        screen.orientation.lock("landscape").catch(() => {});
      }
    }
  } catch {
    /* refused (no user gesture, or not allowed in this frame) */
  }
}

export function initDevice() {
  const fsButtons = [...document.querySelectorAll("[data-fullscreen]")];
  const installButtons = [...document.querySelectorAll("[data-install]")];

  // ---- full screen ----
  const syncFs = () => {
    const on = !!fsElement();
    for (const b of fsButtons) {
      b.hidden = !fsEnabled();
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", String(on));
      b.title = on ? "Leave full screen" : "Full screen";
    }
  };
  for (const b of fsButtons) b.addEventListener("click", toggleFullscreen);
  document.addEventListener("fullscreenchange", syncFs);
  document.addEventListener("webkitfullscreenchange", syncFs);
  syncFs();

  // ---- install ----
  let deferred = null; // the browser's install prompt, held until a button is pressed
  const showInstall = (on) => { for (const b of installButtons) b.hidden = !on; };
  showInstall(false);
  window.addEventListener("beforeinstallprompt", (ev) => {
    ev.preventDefault();
    deferred = ev;
    showInstall(true);
  });
  window.addEventListener("appinstalled", () => { deferred = null; showInstall(false); });
  // Safari never offers a prompt: explain Add to Home Screen instead.
  if (isIos() && !standalone() && !framed()) showInstall(true);
  for (const b of installButtons) {
    b.addEventListener("click", async () => {
      if (deferred) {
        deferred.prompt();
        const choice = await deferred.userChoice.catch(() => null);
        deferred = null;
        if (choice && choice.outcome === "accepted") showInstall(false);
      } else if (isIos()) {
        await ask("To install Cold Orbit, tap the Share button in Safari, then Add to Home Screen. It then opens full screen like an app.", { yes: "Got it", no: "Close" });
      }
    });
  }

  if ("serviceWorker" in navigator && !framed() && location.protocol !== "file:") {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  }
}
