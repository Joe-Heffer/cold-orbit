# The *Kittiwake*: ship concepts and art prompts

Concept directions for the crew’s ship, with prompts for generating concept art in Nano Banana (Gemini image generation). Presentation and writing reference only: no tactical or campaign rule reads this file.

Lore marked *(new)* is proposed here and is not yet in [`design-brief.md`](design-brief.md) or [`characters.md`](characters.md). Adopt or drop it as the art settles.

---

## What we already know

From the existing docs, config and code:

* **A small freighter**, named in `config/campaign/rules.toml` (`ship_name = "Kittiwake"`). The player can rename her on the crew manifest.
* **Bought cheap and in debt.** Oriel Kane bought her “half-stripped, hull-scarred, and two payments behind” at a Tycho bankruptcy auction on a Compact credit line ([`characters.md`](characters.md)).
* **Built in Mars yards, probably.** The Ares Directorate “builds the ships everyone flies”, with yards at Phobos.
* **Crewed by four**, who man four stations in a ship engagement: Helm (leader), Guns (gunner), Engines (engineer) and Sensors (scout) (rule B5).
* **She runs hot.** Engagements turn on reactor heat: firing and burning build it, venting sheds it, and a venting ship cannot burn (B7). Radiators should be a visible, readable part of her.
* **She grows as the campaign goes on.** Shipyard upgrades bolt on: ablative plating, drop tanks (three marks), cargo pods, a tuned drive (two marks), a jammer suite, a volatile scoop, a deep-space array, Whipple shield, sunshade, rad shielding (two marks) and fission reactors. The base ship should look bare enough that these read as additions.
* **She boards other ships.** Range at Grapple starts a boarding action, so she needs a docking collar or grapple gear and an airlock the crew leave through.
* **Current placeholder art:** `web/js/vista.js` draws a dark, wedge-shaped freighter with a blue drive plume and a blinking red beacon. `web/js/prologue_ship.js` draws a larger hero ship with glowing thermal radiator fins and a rotating centrifuge ring, lit cool from the Sun and warm from Saturn below.
* **Tone:** cyberpunk in cold, dark places. Chrome and old money, worn-out ships, people a long way from help.

## Design pillars

1. **Second-hand and patched.** Nothing on her matches. Panels from three different refits, an old registry scraped off and painted over, a Compact repossession stencil half-ground away.
2. **Hard-ish science fiction.** Mass, heat and reaction mass matter. Big radiators, a long spine to keep the reactor away from the crew, no wings that do nothing. Thrust lines run through the centre of mass.
3. **Readable at small sizes.** The campaign map shows her as a few pixels. Her silhouette should survive being 24 pixels long: one strong shape, one strong accent colour.
4. **A seabird first, a gunboat second.** A kittiwake is a small ocean gull that lives on sheer cliffs far from land: white body, grey back, wingtips that look dipped in black ink. Borrow the palette and the posture (lean, wide-spanned, at home in hostile places). She is armed, but the guns look added later.
5. **Room to grow.** Hardpoints and empty cradles along the spine, so every upgrade has somewhere to go.

## Shared style block

Paste this after any of the concept prompts below so the set looks like one game. Nano Banana follows plain descriptive sentences better than lists of keywords.

> Style: cinematic hard science fiction concept art, painterly but precise, in the manner of a professional game art department’s ship sheet. Cold, high-contrast space lighting: hard white sunlight from the upper left, deep black shadows, a faint warm golden bounce light on the underside from a gas giant below. Worn, used-future surfaces with scratches, scorch marks, mismatched replacement panels and faded stencilled markings. Muted palette of off-white, gunmetal grey and soot black with a single accent colour of pale cyan from the drive and status lights. No text, no logos, no watermark.

Variants of the style line, depending on what the image is for:

* **Turnaround sheet:** “Clean orthographic views on a flat dark grey background, even studio lighting, no perspective distortion.”
* **Mood piece:** “Wide establishing shot, the ship small in the frame against Saturn and its rings, a sense of distance and cold.”
* **Interior:** “Cramped, practical interior lit by screens and red emergency strips, condensation on metal, cables taped to bulkheads.”

---

## Concept A: “Spine and Wings” (recommended starting point)

**The idea.** An Ares Directorate light hauler of a common, cheap class, built in the thousands for inner-system freight runs. A long truss spine with the crew module at the front and the reactor and drive at the back. Two big radiator panels fold out from the middle like a gull’s wings; their tips are scorched black from years of running hot. Cargo containers clamp to the spine between them.

* **Class** *(new)*: Ares Directorate *Petrel*-pattern light hauler, about 70 metres long. Common enough that parts are cheap, old enough that nobody makes new ones.
* **Silhouette:** a long horizontal line (spine) crossed by a wide, slightly swept-back V (radiators). Reads as a bird in flight at any size.
* **Crew module:** a blunt, armoured cylinder at the nose with a narrow wraparound viewport strip. A docking collar on the ventral side with a scarred grapple ring.
* **Cargo:** four standard container slots on the spine, usually only two filled. Empty clamps show where cargo pods will go.
* **Drive:** a single fusion torch in a bell nozzle, with a shadow shield between reactor and crew. Pale cyan exhaust.
* **Weapons:** one point-defence turret on a stalk, clearly a later bolt-on with exposed cabling.
* **Wear:** the radiators’ black tips are heat scorch. Panels near the nose are a newer, brighter white. A Compact bank’s stencil on the hull has been ground off, leaving a pale ghost.
* **Upgrade fit:** drop tanks clip to the spine, ablative plating layers over the crew module, the sunshade unfolds forward of the nose, the Whipple shield is a stack of thin plates on the bow.

**Why it works.** The radiator “wings” tie directly to the heat rules, the name and the palette at once, and the modular spine makes every upgrade a visible addition.

**Prompt:**

> A concept art painting of a small, worn-out space freighter called the Kittiwake, seen from a three-quarter front view. She has a long, thin truss spine about seventy metres long. At the front is a blunt armoured crew cylinder with a narrow wraparound viewport glowing faint cyan. At the back is a reactor behind a shadow shield and a single bell-shaped fusion drive nozzle with a pale cyan exhaust. Two large flat radiator panels fold out from the middle of the spine like the wings of a gull in flight, swept slightly back; they are off-white, and their tips are scorched soot black from heat. Two cargo containers are clamped to the spine and two clamp slots are empty. A single small gun turret on a stalk has been bolted on with exposed cables. Mismatched hull panels, a faded ground-off bank stencil, scratches and scorch marks. Floating above the rings of Saturn.

---

## Concept B: “Tug”

**The idea.** She began life as a salvage tug: short, heavy and overpowered for her size, built to drag wrecks and wrestle cargo into orbit. A brick of a hull wrapped around an oversized drive, with folded manipulator arms and a grapple cradle at the front. Ugly, strong and good at getting close.

* **Class** *(new)*: Phobos-built deep-salvage tug, about 45 metres long, re-registered as a freighter to dodge salvage licensing.
* **Silhouette:** a short, stocky wedge with two hunched arms at the front. Reads like a bulldog or a crab.
* **Crew module:** a raised flight deck with a heavy armoured canopy over the forward arms, like a crane cab.
* **Cargo:** a single enclosed hold behind the cab, plus a towing cradle underneath.
* **Drive:** two big engine bells side by side, far too large for the hull. Heavy radiator fins in a ring around the stern.
* **Weapons:** a cutting laser on one arm doubles as a weapon.
* **Wear:** yellow-and-black hazard striping, faded nearly to grey. Dents along the front from shoving wrecks.

**Why it works.** It sells boarding (the arms grab, the cab looks down on the target) and makes Grapple range feel like her home ground. The over-large drive explains a crew who can always run.

**Prompt:**

> A concept art painting of a small, ugly, powerful space tug converted into a freighter, called the Kittiwake. A short, heavy, wedge-shaped hull about forty-five metres long. At the front, two large folded mechanical manipulator arms like a crab’s claws, one fitted with a cutting laser, beneath a raised armoured crane-cab flight deck with a narrow cyan-lit canopy. Behind the cab, a boxy enclosed cargo hold. At the stern, two oversized fusion engine bells side by side, far too big for the hull, ringed by short heavy radiator fins glowing dull orange. Faded yellow and black hazard stripes worn nearly grey, dents and scrapes along the bow, mismatched replacement plates. Three-quarter front view, drifting in shadow above a gas giant.

---

## Concept C: “Fallen Courier”

**The idea.** She was a fast Inner Compact courier, sleek and expensive, owned by a bank. When the bank wrote her off, the luxury fittings were stripped and sold, and a cargo frame was welded onto her belly. A thoroughbred pulling a cart. The elegance shows through the damage.

* **Class** *(new)*: Compact-registered executive courier, about 55 metres long, two decades past her prime.
* **Silhouette:** a long, smooth, tapering teardrop with an ungainly cargo frame hanging underneath. The contrast between the two shapes is the point.
* **Crew module:** the original lounge, with a broad curved viewport, now stripped bare inside, with seats bolted where the bar used to be.
* **Cargo:** an exposed lattice frame slung under the hull, carrying mismatched containers.
* **Drive:** three slim, refined engine nozzles; one has been replaced with a cruder, larger unit that does not match.
* **Weapons:** a turret welded into the hull where an observation blister used to be.
* **Wear:** pearl-white lacquer, crazed and chipped, with grey primer showing through. Thin gold trim lines, mostly scraped away. A Compact registry mark painted over with black.

**Why it works.** Tells the debt story in one picture: old money fallen into hard hands. Oriel’s Compact past fits a Compact ship.

**Prompt:**

> A concept art painting of a once-elegant, now battered space courier converted into a cargo hauler, called the Kittiwake. Her upper hull is a long, smooth, tapering teardrop shape about fifty-five metres long, finished in crazed and chipped pearl-white lacquer with thin gold trim lines mostly scraped away and grey primer showing through. A broad curved viewport at the front glows faint cyan. Underneath, an ungainly exposed lattice cargo frame has been welded on, carrying three mismatched shipping containers. At the stern, three slim refined engine nozzles, one replaced with a cruder, larger non-matching unit. A crude gun turret welded into the hull. A registry mark painted over in black. Three-quarter side view in hard sunlight against black space.

---

## Concept D: “Ring Runner”

**The idea.** A long-haul freighter built for the outer system, with a small spin-gravity ring so a crew can survive months of travel. It fits the existing prologue hero ship (radiator fins, centrifuge ring) and the game’s gravity-switch theme.

* **Class** *(new)*: Directorate long-endurance hauler, about 90 metres long, sold off when the outer-system routes went to the Union.
* **Silhouette:** a spine through a ring. A wheel on an axle.
* **Crew module:** two habitat pods on the ring, linked by spokes; the flight deck sits at the hub in zero-g.
* **Cargo:** a cluster of containers behind the ring.
* **Drive:** a heavy drive at the stern with long, glowing radiator fins arranged like the fletching of an arrow.
* **Weapons:** a turret on the hub, ahead of the ring.
* **Wear:** one ring pod is visibly patched, and a cut-off stub shows where a third pod used to be.

**Why it works.** Spin gravity is part of the setting; the crew live with it and know how to switch it off. The ring also gives the campaign map an icon that turns.

**Prompt:**

> A concept art painting of a long-haul space freighter called the Kittiwake, about ninety metres long. A central spine runs through a small rotating spin-gravity ring near the front; the ring carries two habitat pods linked to the hub by thin spokes, and a cut-off stub where a third pod used to be. One pod has a visible patch of mismatched plating. A cluster of battered cargo containers sits behind the ring. At the stern, a heavy fusion drive with a pale cyan exhaust and long thermal radiator fins glowing dull red, arranged like the fletching of an arrow. A small gun turret on the hub. Off-white and gunmetal hull with soot-black scorch marks. Wide shot, the ship small in the frame passing in front of Saturn and its rings.

---

## Concept E: “Ice Cutter”

**The idea.** A Ring Miners’ Union ice hauler, built to scoop volatiles and haul ice blocks from Saturn’s rings. Ines Varga’s kind of ship. Squat and practical, covered in frost, with a huge scoop at the front.

* **Class** *(new)*: Union-built ring tender, about 60 metres long, sold at auction after a Union co-op went bankrupt.
* **Silhouette:** a broad, flat hull with a large open scoop mouth at the bow. Reads like a whale or a dredger.
* **Crew module:** a small cab perched on top near the back.
* **Cargo:** an open ice cradle behind the scoop, with chunks of ring ice held in netting.
* **Drive:** four modest drives in a square, plus rows of radiators along the flanks.
* **Weapons:** a mining charge launcher pressed into service.
* **Wear:** frost on every shaded surface, Union co-op colours (rust red and cream) half-painted over in grey.

**Why it works.** Ties the ship to Saturn, the campaign’s endpoint, and to the Union. The volatile scoop upgrade becomes something she already half-has. Probably too specialised for the starting ship, but strong for a rival or a late refit.

**Prompt:**

> A concept art painting of a squat, practical space ice hauler called the Kittiwake, about sixty metres long. A broad, flat hull with a huge open scoop mouth at the front for harvesting ice from planetary rings. Behind the scoop, an open cradle holding chunks of blue-white ice in heavy netting. A small cab with a cyan-lit window perched on top near the stern. Four modest fusion drives in a square at the back and rows of radiator panels along the flanks. Frost on every shaded surface. Old rust-red and cream co-operative paint half covered over in flat grey. Scrapes and dents. Three-quarter view, flying through the ice particles of Saturn’s rings.

---

## Follow-up images

Once a concept is chosen, use the chosen image as a reference and ask for edits. Nano Banana keeps a subject consistent better when you attach an image and describe the change than when you describe the whole ship again.

### Turnaround sheet

> Using the attached spaceship as the reference, produce a concept art turnaround sheet of the same ship: side view, top view, front view and rear view, arranged in a grid on a flat dark grey background, clean orthographic projection, even studio lighting. Keep every detail, marking and colour the same.

### Silhouette test

> Using the attached spaceship, show the same ship as a solid black silhouette on a white background from five angles: side, top, front, three-quarter front and three-quarter rear.

Check the silhouettes at 24 and 48 pixels wide for the campaign map icon.

### Upgrade sheet

One image per upgrade, or a grid. Ask for the base ship first and then layer one change at a time, so each upgrade stays an addition to the same ship.

> Using the attached spaceship, show the same ship with [UPGRADE] fitted. Keep the rest of the ship unchanged.

| Upgrade (`rules.toml`) | Text for [UPGRADE] |
|---|---|
| Ablative plating | thick, dull grey ablative armour plates layered over the crew module and the spine, newer and cleaner than the rest of the hull |
| Drop tanks (Mk I to III) | one, two or three pairs of long cylindrical external fuel tanks strapped to the spine with clamps and orange release bands |
| Cargo pods | every container clamp on the spine filled with mismatched shipping containers |
| Tuned drive (Mk I, II) | a larger, newer drive nozzle with extra cooling rings and a brighter, longer cyan exhaust |
| Jammer suite | a cluster of small dish and blade antennas on a mast, with faint violet emitter glow |
| Volatile scoop | a funnel-shaped intake scoop on the bow with frost around its mouth |
| Deep-space array | a large folding mesh dish antenna on a boom, deployed above the hull |
| Whipple shield | a stack of thin, spaced bumper plates mounted ahead of the bow, pocked with tiny impact craters |
| Sunshade | a huge, thin, folded reflective gold-foil screen deployed on struts between the ship and the Sun |
| Rad shielding (Mk I, II) | dense dark grey shielding blocks and water-tank jackets wrapped around the crew module |
| Fission reactor (Mk I, II) | a cylindrical reactor module with its own small radiator fins, slung on a long boom away from the crew |

A fully upgraded ship should look cluttered and lived-in. The contrast with the bare starting ship is the reward.

### Damage states

Useful for the ship panel and engagement screen (hull share):

> Using the attached spaceship, show the same ship badly damaged: hull plates torn open, venting gas and ice crystals from a breach, one radiator panel buckled, scorch marks spreading from impacts, the cyan lights flickering to red emergency lighting.

### Heat states

For engagements (cool, warm, hot, venting):

> Using the attached spaceship, show the same ship with its reactor running dangerously hot: the radiator panels glowing bright orange-red from the roots outwards, heat haze around the stern, faint warning lights.

> Using the attached spaceship, show the same ship venting heat: jets of white vapour and glittering ice crystals blasting from vents along the radiators, the drive dark and cold.

### Interiors

These double as reference for a future “aboard the *Kittiwake*” tactical map, if one is made.

> Interior of the small, worn-out space freighter Kittiwake: a cramped flight deck for four crew. A pilot’s seat at the front facing a narrow wraparound viewport onto black space. Behind it, three more stations: a gunnery console with a targeting screen, an engineering panel showing a reactor heat gauge, and a sensor station with headphones hanging from a hook. Cables taped to the bulkheads, condensation on cold metal, a hand-written debt ledger clipped to a console, screens and red emergency strips as the only light.

> Interior of the cargo hold of the small freighter Kittiwake: a long, narrow hold in zero gravity, crates strapped to the walls with webbing, an airlock door at the far end with a red-lit warning panel, four mismatched spacesuits on racks, a heavy gun locker, scratched floor grating. Cold blue-white work lights.

### Mood pieces

> The small freighter Kittiwake, tiny in the frame, docked at a cramped asteroid-belt station of patched modules and neon signs, with other battered ships berthed around her.

> The small freighter Kittiwake fleeing a larger, sleek black gunship across the rings of Saturn, both ships trailing cyan drive plumes, her radiators glowing hot.

---

## Tips for Nano Banana

* **Write sentences.** Full sentences describing the scene work better than comma-separated tags.
* **Describe what you want to see.** There are no negative prompts. Instead of “no wings”, describe the radiators as flat panels.
* **Set the shape.** Ask for a wide aspect ratio (16:9) for mood pieces and square (1:1) for icons and turnarounds.
* **Iterate on one image.** Generate a few candidates, pick one, then edit it in the same conversation (“make the spine longer”, “move the turret to the top”). Change one thing per request.
* **Keep a reference set.** Save the chosen base image and attach it to every later prompt, with “Keep every detail the same” in the request.
* **Avoid named franchises.** Do not describe her as “like” a ship from an existing film, series or game. The aim is a ship that belongs to Cold Orbit.
* **Mind the scale.** Include a size (“about seventy metres long”) and, for close shots, a small figure in a spacesuit on the hull for scale.

## Suggested order

1. Generate Concepts A to D (and E if wanted) with the shared style block, two or three images each.
2. Pick a direction, or combine two (A’s radiator wings on D’s ring is a natural hybrid that also matches the prologue art).
3. Make a turnaround and a silhouette test of the chosen ship.
4. Make the bare ship and the upgrade sheet.
5. Make heat and damage states.
6. Update `web/js/vista.js`, `web/js/prologue_ship.js` and any sprites to match, and record the adopted lore in [`characters.md`](characters.md) or [`design-brief.md`](design-brief.md).
