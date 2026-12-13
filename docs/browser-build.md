# Browser build

The engine runs in the browser through Pyodide, so a playtester needs only a link. You command the crew and the guard AI plays the guards; the page shows only what the crew can see or hear.

## Running locally and publishing

```bash
uv run python scripts/build_web.py        # copies the Python sources and data into web/
python3 -m http.server -d web 8000        # then open http://localhost:8000
```

* Generated files in `web/py`, `web/data` and `web/manifest.json` are not committed.
* The held-out map (`salvage`) is left out of the map list.
* The page loads Pyodide (`0.27.7`) and its `pydantic` package from `cdn.jsdelivr.net`, so it needs network access to that host.
* `.github/workflows/pages.yml` publishes `web/` to GitHub Pages on every push to `main` (enable it once under Settings → Pages → Source: GitHub Actions).
* `.github/workflows/itch.yml` pushes the same build to itch.io on each release; see [`releases.md`](releases.md).

## Controls and interface

### Tactical view

* **Camera:** isometric view — rotate with `Q` and `E`, zoom with the mouse wheel, pan with the right mouse button.
* **Touch:** on a phone or tablet, a tap acts as a click, one finger drags to pan, two fingers pinch to zoom, and a long press cancels as a right-click does (`web/js/touch.js`, used by the tactical map, the Solar System map and colony bases, where a long press shows a world's tooltip instead).
* **Planning:** click a crew member, then click a lit square to move, a guard to shoot, or Shift-click to set overwatch; the action buttons on the right cover everything else.
* **Previews:** hovering shows what an action would do — the path, where a shot stops (counting where your other crew will be on that beat), a grenade's blast, or where a guard could walk.
* **Flashbangs:** the leader’s **Flashbang** tool (`J`) previews in white which squares the flash reaches and counts the guards and allies it would stun (rules F1 to F7). A stunned unit has stars circling its badge and a **Stunned N** tag in the crew list (the beats of this turn it will lose); playback shows a white flash and a STUNNED caption.
* **Breach charges:** the engineer’s **Breach** tool (`N`) marks every plain wall it could charge: bright ✸ walls are straight next to it, dim ✸ walls are one run move away. Clicking a dim wall plans the walk on the current beat and the plant on the next, as one undo step, and the hover says when it blows and warns if anyone, the engineer included, will still be in the blast with no action left to step away (rules X1 to X4).
* **Side jobs:** the objective chip lists optional side jobs under the objective (rules O3 to O5): a gold SALVAGE cache any crew member can take with **Use**, and a purple TRANSMITTER point only the named crew member can plant. Both pay only if whoever did them gets out alive.
* **Timeline:** the bar at the bottom shows every crew member's action on each beat, and flags shots that would hit an ally and moves that will bump into one.
* **Playback:** after **End turn**, each beat is animated with tracers, blasts and captions, then the game goes straight back to planning. **Replay last turn** (or `R`) plays the previous turn again without touching the plan in progress. A crew shot aimed at a square a guard walked off on the same beat is captioned **Dodged: the guard moved** (rule S2); the page bridge flags it only when the crew could see that square at the start of the beat.
* **Learning the game:** a first game shows six short tips. After that, one-off tips (`web/js/coach.js`) explain a situation the first time it comes up: a dodged shot, the first guard in sight, a wounded crew member, a visible window or coolant pipe, and the drill starting on a job that ends at the dock. Ending a turn with unused actions asks once whether to carry on. Each tip has **More…** to its section of How to play and **Turn tips off**; **Show tips again** in How to play brings both sets back. A first skirmish starts on Hollow Vault (three guards) until a mission has been finished, then on Repossession.
* **Help buttons:** How to play keeps the basics open and folds the rest (stance, station hazards, role abilities, the ghost scrubber, playback, all controls) into sections. Small **?** buttons beside the objective, the selected crew member's actions, the gaits, the ghost scrubber, the timeline, station alerts and the playback bar open it at the matching section, and the prompt for an action links there too. On the campaign screen the same buttons sit on the story job card, the course card and the dock tabs, and open the campaign guide (`web/js/guide.js`: any element with `data-guide="<section id>"`).
* **Replays & feedback:** a finished game can be downloaded as a replay and opened with `cold-orbit replay view`; the replay records how long the player planned each turn. **Feedback** (top bar, campaign map and end-of-mission banner) opens a short form that downloads the answers with the replay and opens a prefilled GitHub issue (`web/js/feedback.js`, questions in `src/cold_orbit/feedback.py`, workflow in [`feedback-loop.md`](feedback-loop.md)).

### Campaign screen

* The page opens on a title screen over a view of Saturn, its moons and the Kittiwake passing (drawn in the browser by `web/js/vista.js`; still under reduced motion).
* **Continue campaign** (when a save exists) or **New campaign** enters the campaign layer (`Campaign ✦` in a skirmish's top bar switches back). A new campaign first plays the skippable narrated prologue ([`intro-narration.md`](intro-narration.md)) and opens the crew manifest.
* **Map scale:** the system map uses a log scale of distance from the Sun. `MAP_SCALE` in `web/js/system.js` sets how far apart it draws the planets, moons and stations at every zoom level (2.5 times the original spacing); drawn sizes, label thresholds and the view presets are unchanged. At this scale the inner system is wider than the screen, so the camera follows the ship: the map opens centred on it, keeps it centred while docked (on its station’s body) and in flight, and returns to it whenever a journey starts. Panning or clicking a body stops following; **Ship** or `F` resumes it.
* Click a station to plot an intercept course: the line runs to where the station will be on arrival and is coloured by region (open space, the belt, a faction's space), and the panel shows days, fuel and risk at cruise or hard burn.
* **Jobs on the map:** a station where a held job waits gets a pulsing green ring, a flag with the number of jobs and a green label (the job's title, or the count, and the total pay). Hovering it or plotting a course there lists the jobs with their deadlines; **Plot course** beside each held contract in the Jobs tab plots a course to its site, and the Jobs tab shows a count when a job can be launched where you are docked.
* **Colony bases:** docking at a station shows the dock menus, and **Walk the base** opens its base, an isometric map the crew walk round (`web/js/colony.js`, layouts in `config/campaign/bases.toml`). Click the floor to walk, a lit place (berth, market, job board, medbay, outfitter, chrome clinic, shipyard, bar) to use it, or someone to talk to them; `Q`/`E` rotate, the wheel zooms, right-drag pans and `Esc` or **Systems map** returns to the map. Each place opens the matching dock panel, so walking is presentation only. Residents stroll round their rooms (bar staff stay behind the counter), and the crews of craft in port (W4) come off the berth and wander the base; anyone stops to talk when you walk up to them. Places for services a station lacks are hidden, and a faction that refuses you leaves only the berth and the bar open. A tick box on the dock panel walks the base automatically on docking; it is off by default.
* **Strains (R1 to R6):** the system map draws each strain’s region as a dashed ring in its colour (round the Sun, or round Jupiter), faint once the ship is protected. The course card and the station tooltip show the strains on the way and their hull and fuel cost, in red when the hull would not survive. The ship tab lists what the ship is protected from, and the shipyard shows a later-tier upgrade as “Needs …” until the earlier one is fitted.
* **World traffic (W1 to W6):** named craft fly between the stations on the system map as small faction-coloured shapes with fading trails and a plume as they leave or brake, and tugs and shuttles circle each port once zoomed in (`web/js/traffic.js`). Hover a craft for its name, class, route, arrival day and cargo; click it to follow it with the camera (drag the map to let go). A station's tooltip names its next arrival. The dock panel's **Traffic** tab is the station board (arrivals and departures either side of today) and the news; the flight, orbit and manual-helm panels and the bar show the news too, and a ticker under the map toolbar cycles the latest items. Traffic is presentation only and comes with each campaign view (`world`). With reduced motion, trails, plumes and the ticker's cycling are off.
* **Parking orbit:** while docked, the ship circles its station’s body on the system map (anticlockwise, one lap every 24 seconds, clear of any rings) with its nose along its path; burns start from that point. With reduced motion it holds still.
* **Scenes and the Codex:** the dock panel, base panel, in-flight panel, encounter, engagement and mission dialogs, and the mission and campaign end screens open with a painted scene whose layers move with the pointer or the device’s tilt (still under reduced motion), plus a line of lore. **Codex** on the title screen and the toolbar opens illustrated entries on the worlds, factions, stations, encounters and missions, each found the first time you meet it. Until the art is painted, procedural stand-ins are drawn. See [`scenes-and-lore.md`](scenes-and-lore.md).
* Docked, the station panel has jobs, a market, the ship and the crew. **Withdraw** in the top bar ends a mission early (crew in the dock get away, anyone outside is left behind). The campaign saves itself in the browser.

## Phones, full screen and installing

* **Layout:** below 600 pixels wide the dock becomes a scrolling sheet over the lower half of the screen with compact crew cards; on short landscape screens (560 pixels high or less) the crew list becomes one column, the timeline is hidden and the title menu has two columns. With no hover, key hints are hidden; with a coarse pointer, buttons get larger. The tactical camera frames the map between the top bar and the dock as laid out.
* **Full screen:** the ⛶ button in the tactical top bar, the Solar System toolbar and the title menu (`data-fullscreen`, `web/js/device.js`) toggles full screen and, on a touch device, asks for landscape. It is hidden where the browser has no full-screen API (Safari on iPhone).
* **Install:** `web/app.webmanifest` and the service worker `web/sw.js` make the page installable. **Install game** on the title screen and in the menu (`data-install`) appears when the browser offers an install prompt; on an iPhone or iPad it explains Add to Home Screen. An installed game opens full screen. The service worker is network first, so a new build is always used when online, and falls back to its cache offline (Pyodide still comes from its CDN). Neither button appears inside the itch.io frame.
* **Icons:** `web/icons/icon.svg` is the source; re-render the PNGs with `node scripts/make_icons.mjs` after changing it.

## Architecture

* **Python bridge:** `src/cold_orbit/web_api.py` (`Session` and `CampaignSession`) wraps the engine for the page (JSON in and out, crew view only) and changes no rules.
* **Front end:** plain ES modules in `web/js/` with no build step — `iso.js` (projection and picking), `render.js` (canvas drawing), `anim.js` (playback), `main.js` (planning, input and panels), `sprites.js` (the sprite atlas), `system.js` (Solar System map and station screens), `colony.js` (walkable colony bases), `scene.js` (layered parallax scenes), `codex.js` (the Codex), `traffic.js` (other craft, the station board and the news), `feel.js` (game-feel helpers), `coach.js` (tips) and `guide.js` (help buttons).
* **Sprites:** walls, doors, windows, pipes, consoles, loose objects and figures are sprites in `web/sprites/atlas.png`, modelled in [Forma](https://github.com/wrong-nebula/forma) and rendered to match the projection; see [`art/README.md`](../art/README.md). `A` or the `◆` button switches to the plain procedural shapes, which are also drawn if the atlas fails to load.

## Audio and game feel

All audio and visual feedback is presentation only, and the browser's `prefers-reduced-motion` setting turns off screen shake, hit-stop and CSS motion.

* **Mission music:** three tracks by jheffer (48 kbps Opus with an AAC fallback, about 5 MB) in `web/audio/` play as a shuffled loop after the first click; `P` or the `♪` button mutes it. Re-encode with `uv run python scripts/encode_music.py DIR_OF_SOURCE_MP3S`.
* **Campaign audio:** faction music scenes that cross-fade (`web/js/music.js`, `web/audio/campaign/`), generated ship ambience (`web/js/ambience.js`) and synthesised cues (`web/js/sfx.js`); see [`campaign-audio.md`](campaign-audio.md). `P` and `M` work on the campaign screen too.
* **Sound effects:** generated with ElevenLabs by `scripts/generate_sfx.py` (about 300 KB in `web/audio/sfx/`) and played during turn playback; `M` or the speaker button mutes them.
* **Voice barks:** ElevenLabs text-to-speech, generated by `scripts/generate_voices.py` from `ELEVENLABS_TEXT_TO_SPEECH_TOKEN` (about 1 MB in `web/audio/voice/`), played one at a time when units spot, wound, kill, die or use abilities; `V` or the `🗣` button mutes them.
* **Game feel (`web/js/feel.js`):** screen shake scaled to impact, hit flashes, knockback, brief hit-stop, toppling on death, sparks/debris, gliding planning cursor and synthesised interface ticks.
