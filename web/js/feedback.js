// Player feedback: a short form, a downloaded bundle (answers, context, replay) and a
// prefilled GitHub issue. The questions and the issue text come from the Python side
// (src/cold_orbit/feedback.py), so the page and `cold-orbit feedback` agree on them.
// docs/feedback-loop.md describes what happens to the feedback next.

import { esc, storage } from "./util.js";

export const FEEDBACK_REPO = "Joe-Heffer/cold-orbit";
const DRAFT_KEY = "cold-orbit.feedback.draft";
const PLAYER_KEY = "cold-orbit.feedback.player";

// callJson: the worker bridge. context(): async, what the player was doing
// ({mode, map, seed, turn, outcome, ..., replay, campaign_save}).
export function initFeedback({ callJson, context, onOpen = () => {}, onClose = () => {}, onAbout = null }) {
  const dlg = document.getElementById("feedback");
  let form = null; // questions, once loaded
  let build = "";
  let version = "";
  let ctx = null;

  fetch("manifest.json").then((r) => r.json()).then((m) => {
    build = m.build || "";
    version = m.version || "";
  }).catch(() => {});
  dlg.addEventListener("close", () => { saveDraft(); onClose(); });

  const draft = () => storage.getJson(DRAFT_KEY, {});
  function saveDraft() {
    const f = dlg.querySelector("form.fb");
    if (!f) return;
    // Keep draft answers to questions this mode does not show (Ship fights outside the campaign).
    const answers = { ...(draft().answers || {}) };
    for (const ta of f.querySelectorAll("textarea")) {
      if (ta.value.trim()) answers[ta.name] = ta.value;
      else delete answers[ta.name];
    }
    const d = { answers, enjoyment: val("enjoyment"), again: val("again") };
    storage.setJson(DRAFT_KEY, d);
    const p = f.querySelector("[name=player]");
    if (p) storage.set(PLAYER_KEY, p.value.trim());
  }
  function val(name) {
    const el = dlg.querySelector(`[name=${name}]:checked`);
    return el ? el.value : null;
  }

  function describe(c) {
    if (c.mode === "title") return "Title screen";
    const bits = [c.mission_title || c.map || "", c.outcome ? ({ crew_win: "won", guard_win: "lost" }[c.outcome] || c.outcome) : (c.turn ? `turn ${c.turn}` : "")];
    if (c.mode === "campaign") bits.unshift(`Campaign, day ${c.campaign_day ?? "?"}`);
    return bits.filter(Boolean).join(" · ");
  }

  function render() {
    const d = draft();
    const player = storage.get(PLAYER_KEY, "");
    const radios = (name, opts, chosen) => opts.map(([v, label]) =>
      `<label class="pick"><input type="radio" name="${name}" value="${v}"${String(chosen) === String(v) ? " checked" : ""}><span>${esc(label)}</span></label>`).join("");
    const enj = Object.entries(form.enjoyment).map(([k, t]) => [k, `${k} · ${t}`]);
    const again = form.again.map((a) => [a, a[0].toUpperCase() + a.slice(1)]);
    const hasReplay = !!(ctx && ctx.replay);
    const buildLabel = [version ? `v${version}` : "", build].filter(Boolean).join(" · ");
    const contextText = esc(describe(ctx || {}));
    const aboutLink = onAbout ? `${contextText ? " · " : ""}<button type="button" class="guide-link" id="fb-about">What we are testing</button>` : "";
    dlg.innerHTML = `<form class="fb" method="dialog">
      <div class="alpha-kicker">ALPHA PLAYTEST FEEDBACK${buildLabel ? ` · ${esc(buildLabel)}` : ""}</div>
      <h2>Tell us how it went</h2>
      <p class="small muted">${contextText}${aboutLink}</p>
      <p class="fb-lead small">You are helping tune an early alpha. Even a quick rating or one sentence about a confusing turn, bug or favourite trick helps — every question is optional.</p>
      <h3>How much did you enjoy that?</h3>
      <div class="picks">${radios("enjoyment", enj, d.enjoyment)}</div>
      <h3>Would you play again straight away?</h3>
      <div class="picks">${radios("again", again, d.again)}</div>
      <p class="small muted">Answer as many or as few as you like.</p>
      ${form.questions.filter((q) => !q.modes || !q.modes.length || q.modes.includes((ctx || {}).mode)).map((q) => `<label class="q"><b>${esc(q.label)}</b>${q.hint ? ` <span class="muted">${esc(q.hint)}</span>` : ""}
        <textarea name="${q.key}" rows="2">${esc((d.answers || {})[q.key] || "")}</textarea></label>`).join("")}
      <label class="q"><b>Name or handle</b> <span class="muted">optional</span><input name="player" value="${esc(player)}" maxlength="60"></label>
      <label class="check"><input type="checkbox" name="attach"${hasReplay ? " checked" : " disabled"}> Include the replay of this game${hasReplay ? "" : " (none yet)"}</label>
      <p class="small muted">Sending opens a new issue on GitHub (you need an account; the issue is public) and downloads a file to attach to it. No GitHub account? Download the file and send it to whoever invited you to play.</p>
      <div class="row end">
        <button value="cancel" formnovalidate>Not now</button>
        <button type="button" id="fb-download">Download only</button>
        <button type="button" id="fb-send" class="primary">Send via GitHub ▶</button>
      </div>
      <p id="fb-done" class="small" hidden></p>
    </form>`;
    const aboutBtn = dlg.querySelector("#fb-about");
    if (aboutBtn && onAbout) aboutBtn.onclick = () => { dlg.close(); onAbout(); };
    dlg.querySelector("#fb-send").onclick = () => submit(true);
    dlg.querySelector("#fb-download").onclick = () => submit(false);
  }

  function bundle() {
    const f = dlg.querySelector("form.fb");
    const answers = {};
    for (const ta of f.querySelectorAll("textarea")) if (ta.value.trim()) answers[ta.name] = ta.value.trim();
    const { replay, campaign_save, ...c } = ctx || {};
    const id = `fb-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
    return {
      format: "cold-orbit-feedback", version: 1, id, created: new Date().toISOString(), build,
      player: f.querySelector("[name=player]").value.trim(),
      context: c,
      ratings: { enjoyment: val("enjoyment") ? +val("enjoyment") : null, again: val("again") },
      answers,
      replay: f.querySelector("[name=attach]").checked ? replay || null : null,
      campaign_save: campaign_save || null,
    };
  }

  function download(b, filename) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(b)], { type: "application/json" }));
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  }

  async function submit(viaGithub) {
    const b = bundle();
    if (!b.ratings.enjoyment && !b.ratings.again && !Object.keys(b.answers).length) {
      done("Pick a rating or write an answer first.", true);
      return;
    }
    const filename = `cold-orbit-feedback-${b.id}.json`;
    // Open the tab now, while the click still counts, or the browser may block it.
    const tab = viaGithub ? window.open("about:blank", "_blank") : null;
    download(b, filename);
    if (!viaGithub) {
      finish();
      done(`Saved <b>${esc(filename)}</b>. Send it to whoever invited you to play. Thank you.`);
      return;
    }
    const out = await callJson("feedback_issue", FEEDBACK_REPO, JSON.stringify(b), filename);
    if (out.error) { if (tab) tab.close(); done(esc(out.error), true); return; }
    if (tab) { tab.opener = null; tab.location.href = out.url; }
    finish();
    done(`Thank you. A GitHub issue ${tab ? "has opened in a new tab" : `is ready: <a href="${esc(out.url)}" target="_blank" rel="noopener">open it</a>`}. `
      + `Drag <b>${esc(filename)}</b> (just downloaded) into it, then press <i>Submit new issue</i>.`);
  }

  function finish() {
    storage.remove(DRAFT_KEY);
    for (const ta of dlg.querySelectorAll("textarea")) ta.value = "";
    for (const r of dlg.querySelectorAll("input[type=radio]")) r.checked = false;
  }

  function done(html, bad = false) {
    const p = dlg.querySelector("#fb-done");
    p.innerHTML = html;
    p.className = "small " + (bad ? "bad" : "good");
    p.hidden = false;
  }

  async function open() {
    if (dlg.open) return;
    try {
      if (!form) form = await callJson("feedback_questions");
      ctx = await context();
    } catch (e) {
      ctx = ctx || {};
      if (!form) return;
    }
    render();
    onOpen();
    dlg.showModal();
  }

  return { open, isOpen: () => dlg.open };
}
