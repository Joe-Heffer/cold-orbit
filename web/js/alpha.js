// Alpha playtest briefing and build metadata: explains what this sandbox is, what we
// are trying to prove, and how players can help. Presentation only.

import { FEEDBACK_REPO } from "./feedback.js";
import { $, esc } from "./util.js";

function formatLabel(version, build) {
  return [version ? `v${version}` : "", build || ""].filter(Boolean).join(" · ");
}

function copyTextFallback(text, host) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.cssText = "position:fixed;left:-9999px;top:0;opacity:0;";
  host.appendChild(ta);
  ta.select();
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  ta.remove();
  return ok;
}

export function initAlpha({ onFeedback = () => {}, onOpen = () => {}, onClose = () => {} } = {}) {
  const dlg = $("alpha-dialog");
  const info = { version: "", build: "", label: "" };
  let copyTimer = 0;

  function syncUi() {
    for (const el of document.querySelectorAll("[data-build-label]")) {
      el.textContent = el.classList.contains("alpha-ver") ? info.label : (info.label || "alpha");
    }
    if (info.label) {
      const tip = `Alpha playtest (${info.label}) — what to expect and how you can help`;
      for (const el of document.querySelectorAll("[data-alpha-open]")) el.title = tip;
    }
  }

  const ready = fetch("manifest.json")
    .then((r) => (r.ok ? r.json() : {}))
    .then((m) => {
      info.version = m.version || "";
      info.build = m.build || "";
      info.label = formatLabel(info.version, info.build);
      syncUi();
      return { ...info };
    })
    .catch(() => ({ ...info }));

  syncUi();

  if (dlg) {
    dlg.addEventListener("close", () => onClose());
  }

  document.addEventListener("click", (ev) => {
    const trigger = ev.target.closest && ev.target.closest("[data-alpha-open]");
    if (!trigger) return;
    ev.preventDefault();
    open();
  });

  async function copyBuildInfo(btn) {
    const text = `Cold Orbit Alpha${info.label ? ` (${info.label})` : ""} · ${innerWidth}×${innerHeight}`;
    let copied = false;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        copied = true;
      } catch {
        copied = false;
      }
    }
    if (!copied) copied = copyTextFallback(text, dlg || document.body);
    if (!btn) return;
    clearTimeout(copyTimer);
    btn.textContent = copied ? "Copied ✓" : text;
    copyTimer = setTimeout(() => {
      if (btn.isConnected) btn.textContent = "Copy build info";
    }, 2200);
  }

  function render() {
    if (!dlg) return;
    const repoUrl = `https://github.com/${FEEDBACK_REPO}`;
    const issuesUrl = `${repoUrl}/issues`;
    const contribUrl = `${repoUrl}/blob/main/CONTRIBUTING.md`;
    dlg.innerHTML = `<div class="alpha-shell">
      <div class="alpha-kicker">ALPHA PLAYTEST${info.label ? ` · ${esc(info.label)}` : ""}</div>
      <h2 id="alpha-title">Welcome to the Cold Orbit alpha</h2>
      <p class="alpha-lead">You are playing an early mechanics sandbox — built to test simultaneous-turn tactics and the Solar System campaign before we lock anything down for the final game.</p>
      <div class="alpha-grid">
        <section class="alpha-card">
          <h3>What you are dealing with</h3>
          <ul>
            <li><b>Provisional rules &amp; balance:</b> Every number is tuned from playtests and bot runs, so difficulty and mechanics shift between builds.</li>
            <li><b>Work-in-progress art &amp; sound:</b> Several station scenes and sprites are procedural stand-ins or early renders.</li>
            <li><b>Local browser saves:</b> Campaigns save in this browser only, and alpha updates may occasionally break or reset older saves.</li>
            <li><b>Honest local telemetry:</b> Replays record how long each turn took to plan locally; nothing is uploaded unless you choose to send feedback.</li>
          </ul>
        </section>
        <section class="alpha-card">
          <h3>What we are trying to prove</h3>
          <ul>
            <li><b>Creative combos</b> — turning vacuum, zero-G, coolant and breaches into tactics we did not plan for.</li>
            <li><b>Earned wins &amp; clear losses</b> — when a turn goes sideways, you can tell why.</li>
            <li><b>Brisk turns</b> — planning a turn in under two minutes without fighting the interface.</li>
            <li><b>No single trick</b> — no move or loadout that beats every map on its own.</li>
            <li><b>One more go</b> — finishing a mission wanting to try another angle.</li>
          </ul>
        </section>
      </div>
      <section class="alpha-help-box">
        <h3>How you can help</h3>
        <ul>
          <li><b>Play a mission or a short campaign</b>, then press <b>Feedback</b> (in the top bar, menu, or end-of-mission screen). It takes about two minutes, every answer is optional, and your replay attaches automatically.</li>
          <li><b>No GitHub account?</b> Pick <b>Download only</b> in the feedback form and send the file to whoever shared the link with you.</li>
          <li><b>Spot a bug, an exploit or a rule worth arguing with?</b> Open an issue or read the contributing notes:</li>
        </ul>
        <div class="alpha-links">
          <a href="${esc(issuesUrl)}" target="_blank" rel="noopener">GitHub issues ↗</a>
          <a href="${esc(contribUrl)}" target="_blank" rel="noopener">Contributing guide ↗</a>
          <a href="${esc(repoUrl)}" target="_blank" rel="noopener">Source repository ↗</a>
        </div>
      </section>
      <div class="alpha-foot">
        <button type="button" id="alpha-copy">Copy build info</button>
        <button type="button" id="alpha-close">Got it</button>
        <button type="button" id="alpha-fb" class="alpha-cta">Send feedback ▶</button>
      </div>
    </div>`;
    const copyBtn = dlg.querySelector("#alpha-copy");
    if (copyBtn) copyBtn.onclick = () => copyBuildInfo(copyBtn);
    const closeBtn = dlg.querySelector("#alpha-close");
    if (closeBtn) closeBtn.onclick = () => dlg.close();
    const fbBtn = dlg.querySelector("#alpha-fb");
    if (fbBtn) fbBtn.onclick = () => { dlg.close(); onFeedback(); };
  }

  function open() {
    if (!dlg || dlg.open) return;
    render();
    onOpen();
    dlg.showModal();
    const shell = dlg.querySelector(".alpha-shell");
    if (shell) shell.scrollTop = 0;
  }

  return { open, isOpen: () => !!(dlg && dlg.open), getBuild: () => ({ ...info }), ready };
}
