// Help buttons: any element with data-guide="<section id>" opens the guide that holds that
// section (How to play or the campaign guide), unfolds it and scrolls it into view.

import { esc } from "./util.js";

export function openGuide(id) {
  const sec = document.getElementById(id);
  const dlg = sec && sec.closest("dialog");
  if (!dlg) return;
  if (!dlg.open) dlg.showModal();
  if (sec.tagName === "DETAILS") sec.open = true;
  sec.scrollIntoView({ block: "start" });
  sec.classList.remove("guide-flash");
  void sec.offsetWidth; // restart the highlight
  sec.classList.add("guide-flash");
  sec.addEventListener("animationend", () => sec.classList.remove("guide-flash"), { once: true });
}

// A small round "?" button that opens the guide at `id`.
export function guideBtn(id, about) {
  return `<button type="button" class="guide-btn" data-guide="${esc(id)}" title="More about ${esc(about)}" aria-label="More about ${esc(about)}">?</button>`;
}

// A "More…" text link to the guide at `id`, for tips and prompts.
export function guideLink(id, text = "More…") {
  return `<button type="button" class="guide-link" data-guide="${esc(id)}">${esc(text)}</button>`;
}

export function initGuide() {
  document.addEventListener("click", (ev) => {
    const b = ev.target.closest && ev.target.closest("[data-guide]");
    if (!b) return;
    ev.preventDefault();
    ev.stopPropagation();
    openGuide(b.dataset.guide);
  }, true);
}
