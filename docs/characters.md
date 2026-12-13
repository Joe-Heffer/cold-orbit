# Characters & voice design

Character bible and voice direction for the *Kittiwake*’s starting crew. Presentation and writing reference only: no tactical or campaign rule reads this file.

The starting four represent each corner of the Solar System’s debt economy—Compact, Directorate, Belt, and Ring—thrown together on a small freighter berthed at Tycho Freeport. If a player renames or randomises the crew on the manifest, or hires replacements after a loss, each post keeps a clear **role archetype** so the voice barks and portraits still fit.

---

## The crew at a glance

| Post | Default name | Faction roots | Augmentation (lore) | Debt / hook |
|---|---|---|---|---|
| Leader | **Oriel Kane** | Inner Compact (Luna) | Sub-vocal comm & tactical timing lattice | Holds the *Kittiwake*’s note; owes a Compact broker |
| Engineer | **Ines Varga** | Ring Miners’ Union (Saturn) | Haptic rig-gloves & salvaged ocular overlay | Blacklisted from Union rigs; owes for her eyes |
| Gunner | **Dag Morrow** | Ares Directorate (Mars) | Wired-reflex shoulder & recoil dampers | Discharged from Phobos yards with an unpaid chrome lien |
| Scout | **Mika Sorel** | Belt Free Ports (Ceres) | Acoustic-tuned cochlear implant | Born in transit; owes a Ceres factor for a clean slate |

### Shared history

None of them signed on for glory. Oriel Kane bought the *Kittiwake*—half-stripped, hull-scarred, and two payments behind—at a Tycho bankruptcy auction, taking on a Compact credit line that only pays off if the ship stays moving. Ines kept the drive from cooking itself on the first run; Dag came aboard at Phobos when the ship needed someone who knew which end of a rail-carbine to point; Mika drifted in at Ceres with no papers and an ear for bulkheads.

They are not a family and they are not soldiers. They are four indebted specialists who know how to read a deck plan, cut a room’s air, and get back to the airlock before the alarms cycle.

---

## 1. Oriel Kane — Leader

* **Role archetype:** *The brokered captain.* Measured, unsentimental, always counting beats and margins.
* **Age / bearing:** Mid-40s. Neat even in a patched vac-suit; keeps their boots clean and their ledger closer.

### Backstory

Oriel spent twelve years as a mid-tier compliance officer for a Compact-chartered orbital insurer out of Tycho. Their job was auditing salvage claims—deciding which wrecked ships were worth towing and which crews were cheaper to write off. When an audit pointed too close to a Compact mind’s subsidiary, Oriel was offered a quiet choice: take a severance loan, buy a decommissioned freighter, and stay out of Inner-system courts.

They know how Compact brokers phrase a “no-questions” contract, which is why they took the *Cold Ledger* job anyway: you do not turn down the people who own your berth.

### Crew dynamics

* **With Ines:** Mutual respect with dry friction. Oriel watches the credits; Ines watches the hull and tells Oriel when a job isn’t worth the sealants.
* **With Dag:** Oriel is the only person Dag takes orders from without arguing, mostly because Oriel’s timing actually keeps Dag alive.
* **With Mika:** Oriel trusts Mika’s read of a room implicitly and rarely asks how Mika knows what’s behind a closed door.

### Voice design

* **Register & cadence:** Low-mid, unhurried, clipped when the clock is running. Sounds like someone used to giving instructions over a bad comm channel—never shouting when a sharp word will do.
* **Speech habits:** Short imperatives, plan-focused (*“Stick to the plan.”*, *“That’s your signal.”*). Avoids swearing; shows stress through pace rather than volume.
* **ElevenLabs direction:** Currently mapped to premade voice **George** (`JBFqnCBsd6RMkjVDRZzb`, stability `0.55`, style `0.30`).
  * *Design note:* The prologue narrator (`docs/intro-narration.md`) uses a separate voice (`t1DDiyW5br0D19cWlj3R` in `web/audio/narration/script.json`), keeping Oriel distinct from the framing narration; deliver Oriel slightly sharper and drier (higher stability, tighter pacing, subtle radio-comm filter).
* **Sample barks (1–2 s):**
  * *Spotted:* “Eyes up, we’ve got company.” / “Hostile ahead. Hold your beat.”
  * *Ability (command):* “Now! Go, go!” / “That’s your signal. Move.”
  * *Wounded:* “Argh—keep going, keep going!” / “Hit. Doesn’t matter. Stick to the plan.”
  * *Killed:* “Finish… the job…”

---

## 2. Ines Varga — Engineer

* **Role archetype:** *The rig-mechanic.* Practical, sardonic, fiercely protective of hardware and crew.
* **Age / bearing:** Late 30s. Ink-stained knuckles, tool-looped harness, an eye that clicks softly when it refocuses on schematics.

### Backstory

Ines grew up on the ice-cutting platforms around Enceladus and Titan—Ring Miners’ Union territory, where a blown seal kills a shift before anyone at Saturn Control notices. She spent a decade keeping ancient drill-heads and atmospheric scrubbers running on spit and copper wire, until an industrial dispute turned into a lockout and an orbital mind flagged her union local as “non-compliant”.

She bought a second-hand ocular overlay on Belt credit to read junction boards in the dark, and took berth on the *Kittiwake* when the Union couldn’t pay her anymore. When the campaign reaches *Drill 9*, it isn’t just a contract to her—it’s home turf.

### Crew dynamics

* **With Oriel:** Calls Oriel out when a plan cuts corners on safety, then executes it anyway.
* **With Dag:** Constant low-grade banter. Ines hates fixing bulkheads Dag shoots through; Dag reminds her that dead guards don’t shoot back.
* **With Mika:** Quietly protective. Ines checks Mika’s vac-seals before every drop without making a fuss about it.

### Voice design

* **Register & cadence:** Grounded, warm-but-weary, British/European working-class edge. Talks like she’s got a spanner between her teeth—conversational even when venting a deck.
* **Speech habits:** Technical shorthand, wry understatement (*“Rerouting. Hold on to something.”*, *“Bloody hell, I’m hit.”*).
* **ElevenLabs direction:** Currently mapped to premade voice **Charlotte** (`XB0fDUnXU5powFXDhCwa`, stability `0.45`, style `0.35`). Good fit for dry competence; keep stability around `0.45` so stress comes through in wounded/killed cues without losing clarity.
* **Sample barks (1–2 s):**
  * *Spotted:* “Guard, dead ahead.” / “Security, in the open.”
  * *Ability (console / breach):* “Console’s mine.” / “Rerouting. Hold on to something.” / “Charge is hot. Clear the wall.”
  * *Wounded:* “Ow! Bloody hell, I’m hit.” / “Hit! Still working, still working.”
  * *Killed:* “Ah… sorry, lads…”

---

## 3. Dag Morrow — Gunner

* **Role archetype:** *The wired breacher.* Kinetic, blunt, darkly funny under fire.
* **Age / bearing:** Early 30s. Broad-shouldered, faint scar-line along the jaw from a neural-reflex rig; moves a fraction faster than looks natural.

### Backstory

Dag enlisted in an Ares Directorate orbital-security battalion out of Phobos because the Directorate offered full-body reflex wiring on a ten-year service bond. At year seven, his squad was ordered to clear a striking dockers’ habitat with live rounds. Dag refused to breach, took a court-martial instead, and walked out with a dishonourable discharge—and the remaining three years of chrome debt transferred to a private Mars-based lender.

He doesn’t talk about Phobos, and he hates Directorate officers more than Compact brokers. Still, he knows every bulkhead thickness in an Ares-built hull, which is how he learned to bank shots down corridors without looking.

### Crew dynamics

* **With Oriel:** Respects Oriel for never asking about the discharge papers.
* **With Ines:** Trusts her with his life and his suit seals; teases her relentlessly about babying the ship.
* **With Mika:** Likes working the hammer to Mika’s anvil—Mika tags the angle, Dag puts a round or a slow grenade through it.

### Voice design

* **Register & cadence:** Rougher, punchier, higher energy than the rest of the crew. Quick on the draw, a grin in the voice when a trick shot lands, sharp grunt when clipped.
* **Speech habits:** Direct, kinetic, short bursts (*“Scratch one.”*, *“Fire in the hole!”*, *“Let’s get gone.”*).
* **ElevenLabs direction:** Currently mapped to premade voice **Clyde** (`2EiwWnXFnvU5JabPnv8n`, stability `0.35`, style `0.50`). Lower stability (`0.35`) and higher style (`0.50`) give him the grit and immediacy that contrast well against Oriel and Mika.
* **Sample barks (1–2 s):**
  * *Spotted:* “Target. I see him.” / “Hostile, right there!”
  * *Ability (bank shot / grenade):* “Bouncing one off the wall.” / “Slow fuse—wait for it.” / “Fire in the hole!”
  * *Wounded:* “Gah! That stung.” / “I’m hit, I’m hit!”
  * *Killed:* “Not… like this…”

---

## 4. Mika Sorel — Scout

* **Role archetype:** *The listener.* Quiet, hyper-observant, most comfortable in zero-g and dark corridors.
* **Age / bearing:** Mid-20s. Lean, hooded vac-jacket, rarely blinks; tilts their head slightly when listening to hull vibrations.

### Backstory

Mika was born aboard a water-hauler in the Trojan clusters that was scrapped before Mika turned ten. Raised in the Free Ports of Ceres Hollow, Mika learned early that sound travels further through steel than air—and that if you can hear a boot step two rooms over, you live longer than the person wearing it.

After a salvage job in the belt went sour and a Free Ports factor put a quiet price on their name, Mika traded an old acoustic rig for passage off Ceres. On the *Kittiwake*, Mika is the first through every airlock and the last to speak in a briefing.

### Crew dynamics

* **With Oriel:** Brief, wordless handoffs. Oriel points to a corridor; Mika is already gone.
* **With Ines:** Shares a language of hull creaks and pressure drops; Mika brings Ines salvageable parts from every wreck.
* **With Dag:** Keeps Dag from walking into crossfire. Occasionally drops a decoy just to watch Dag’s reflex rig twitch.

### Voice design

* **Register & cadence:** Soft, close-mic, measured—almost whispered on stealth/spotted cues, crisp and detached on kills. Never theatrical.
* **Speech habits:** Minimalist, single-word or two-beat observations (*“Clean.”*, *“Listening.”*, *“Contact. Quiet now.”*).
* **ElevenLabs direction:** Currently mapped to premade voice **Callum** (`N2lVS1w4EtoT3dr4eOWO`, stability `0.40`, style `0.40`). Works well for calm precision; keep delivery intimate and unhurried so Mika sounds different from Dag’s urgency.
* **Sample barks (1–2 s):**
  * *Spotted:* “Contact. Quiet now.” / “There. One guard.”
  * *Ability (listen / tag / decoy):* “Listening.” / “Tagged him.” / “Decoy’s out. Let them chase it.”
  * *Wounded:* “Ugh! Took one.” / “Hit. I can still move.”
  * *Killed:* “Cold… it’s so cold…”

---

## How this connects to the manifest & replacements

1. **Canonical defaults:** On the crew manifest (`web/js/manifest.js`), the default names (**Oriel Kane**, **Ines Varga**, **Dag Morrow**, **Mika Sorel**) show their canonical one-line bio from this bible (`CANON_BIOS` in `web/js/portrait.js`).
2. **Renamed / randomised crew:** If the player renames or randomises a slot, or hires a replacement after a death (`config/campaign/rules.toml` `[crew_names]`), the bio is drawn from **role-matched** backgrounds (`ROLE_BIOS`) and the shared spacer pool (`BIOS`), so a hired gunner still feels like a gunner. The player may also write their own line (up to 120 characters).
3. **Voices:** Voice barks are keyed by **role** (`engineer`, `gunner`, `scout`, `leader`) in `web/audio/voice/manifest.json`, so the voice design stays consistent whether the player keeps the default names or invents their own.
