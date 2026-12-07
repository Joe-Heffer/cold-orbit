// The prologue: a narrated, skippable introduction to the setting, shown over the title screen's
// Saturn backdrop before a new campaign (and from the title's Prologue button). The text lives in
// audio/narration/script.json; each line plays audio/narration/<clip>.mp3 and the next follows
// when the clip ends. A missing clip, or voices switched off, falls back to a timed caption, so
// the prologue works before any audio exists. Presentation only. See docs/intro-narration.md.

const BASE = "audio/narration/";
const GAP_MS = 700;           // pause after a clip before the next line
const WORDS_PER_S = 2.6;      // timed captions, when there is no clip
const MIN_HOLD_MS = 1500;

let script = null;
async function loadScript() {
  if (script) return script;
  const res = await fetch(`${BASE}script.json`);
  if (!res.ok) throw new Error(`prologue script: HTTP ${res.status}`);
  script = await res.json();
  return script;
}

// Resolves when the prologue ends or is skipped. `music` is the music module (optional);
// `voiceOn` says whether spoken lines should play; `vista` is the Saturn backdrop (optional).
export async function playIntro({ music = null, voiceOn = () => true, vista = null } = {}) {
  let lines;
  try { lines = (await loadScript()).lines; } catch (e) { console.warn(e); return; }
  const root = document.getElementById("intro");
  const caption = root.querySelector(".intro-line");
  const dots = root.querySelector(".intro-dots");
  const skip = root.querySelector(".intro-skip");
  const audio = new Audio();
  const before = music ? music.wanted : null;
  let i = -1;
  let timer = 0;
  let done = false;
  let finish;
  const ended = new Promise((r) => { finish = r; });

  dots.innerHTML = lines.map(() => "<span></span>").join("");
  const marks = [...dots.children];

  function clear() {
    clearTimeout(timer);
    audio.onended = audio.onerror = null;
    audio.pause();
  }
  function hold(text) {
    return Math.max(MIN_HOLD_MS, (text.split(/\s+/).length / WORDS_PER_S) * 1000 + MIN_HOLD_MS);
  }
  function show(k) {
    clear();
    if (k >= lines.length) return stop();
    i = k;
    const line = lines[i];
    marks.forEach((m, j) => m.classList.toggle("on", j <= i));
    caption.classList.remove("in");
    void caption.offsetWidth; // restart the fade
    caption.textContent = line.text;
    caption.classList.add("in");
    const timed = () => { timer = setTimeout(() => show(i + 1), hold(line.text)); };
    if (!voiceOn()) return timed();
    let fellBack = false;
    const fallback = () => { if (!fellBack && !done && lines[i] === line) { fellBack = true; clear(); timed(); } };
    audio.onended = () => { if (!done && lines[i] === line) timer = setTimeout(() => show(i + 1), GAP_MS); };
    audio.onerror = fallback;
    audio.src = `${BASE}${line.clip}.mp3`;
    audio.play().catch(fallback);
  }
  function stop() {
    if (done) return;
    done = true;
    clear();
    audio.removeAttribute("src");
    window.removeEventListener("keydown", onKey, true);
    root.removeEventListener("click", onClick);
    skip.removeEventListener("click", onSkip);
    root.classList.add("leaving");
    setTimeout(() => { root.hidden = true; root.classList.remove("leaving"); caption.textContent = ""; if (vista) vista.setPrologue(false); finish(); }, 450);
    if (music && before) music.setScene(before);
  }
  function onKey(ev) {
    if (ev.key === "Escape" || ev.key === "Enter") { ev.preventDefault(); ev.stopPropagation(); stop(); }
    else if (ev.key === " " || ev.key === "ArrowRight") { ev.preventDefault(); ev.stopPropagation(); show(i + 1); }
    else if (ev.key === "ArrowLeft") { ev.preventDefault(); ev.stopPropagation(); show(Math.max(0, i - 1)); }
  }
  function onClick(ev) { if (ev.target !== skip) show(i + 1); }
  function onSkip(ev) { ev.stopPropagation(); stop(); }

  window.addEventListener("keydown", onKey, true);
  root.addEventListener("click", onClick);
  skip.addEventListener("click", onSkip);
  root.hidden = false;
  skip.focus();
  if (vista) vista.setPrologue(true);
  if (music) music.setScene("intro");
  show(0);
  playIntro.current = { get line() { return i; }, get done() { return done; }, skip: stop, next: () => show(i + 1) };
  return ended;
}
