// Campaign onboarding: a short, skippable walkthrough shown once per browser when a new campaign
// opens on the map, and on demand from the campaign guide. Presentation only; the full detail is
// in the campaign guide (#space-help), which each step links to.

import { $, storage } from "./util.js";
import { guideLink } from "./guide.js";

const SEEN_KEY = "cold-orbit.onboarding.v1";

const STEPS = [
  { title: "Your goal", guide: "guide-campaign", text: "You own a tired freighter and a pile of debt. Take jobs, fly between stations and keep your crew alive. Finish the <b>story job</b> chain to win. The story job card on the right always says where to go next." },
  { title: "Flying", guide: "guide-flying", text: "<b>Click a station</b> on the map to plot a course, then press <b>Engage</b>. Cruise is cheap on fuel and a hard burn is faster but thirstier. Time passes as you fly, and something may happen on the way." },
  { title: "Docking and jobs", guide: "guide-jobs", text: "At a station, the tabs along the top of its card are your toolkit: <b>Jobs</b> to take contracts, <b>Market</b> to trade, <b>Ship</b> for repairs and fuel, and <b>Crew</b> for hiring and kit. A job is launched from its site, before its deadline." },
  { title: "Missions", guide: "guide-goal", text: "Launching a job opens the tactical screen. You plan for four crew at once, the guards plan in secret, and then everything plays out together. Start the <b>drill</b> to win. You can withdraw at any time." },
  { title: "Money and risk", guide: "guide-money", text: "<b>Wages are due every 10 days</b>, whether you are flying or not. Keep cash and fuel in hand, and watch your standing: it makes ports cheaper or closes them. Wounds and deaths carry over between missions." },
];

export function onboardingSeen() {
  return storage.get(SEEN_KEY) === "1";
}

// Run the walkthrough in `#space-onboard`. Resolves when it is finished or skipped.
export function runOnboarding() {
  const d = $("space-onboard");
  return new Promise((resolve) => {
    let i = 0;
    const finish = () => {
      storage.set(SEEN_KEY, "1");
      d.removeEventListener("close", finish);
      if (d.open) d.close();
      resolve();
    };
    d.addEventListener("close", finish);
    const show = () => {
      const s = STEPS[i];
      const last = i === STEPS.length - 1;
      d.innerHTML = `<div class="k">How to play · ${i + 1} of ${STEPS.length}</div><h2>${s.title}</h2><p>${s.text} ${guideLink(s.guide)}</p>
        <div class="row end"><button id="ob-skip" type="button">Skip</button>${i ? `<button id="ob-back" type="button">Back</button>` : ""}<button id="ob-next" type="button" class="primary">${last ? "Start playing" : "Next"}</button></div>`;
      $("ob-skip").onclick = finish;
      if (i) $("ob-back").onclick = () => { i--; show(); };
      $("ob-next").onclick = () => { if (last) finish(); else { i++; show(); } };
    };
    show();
    if (!d.open) d.showModal();
  });
}
