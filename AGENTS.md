# Working notes for coding agents

Cold Orbit mechanics sandbox: a deterministic rules engine, bots and analysis for tuning a simultaneous-turn tactics game. See README.md for purpose and commands, `docs/design-brief.md` for rules, `docs/resolution-rules.md` for resolution order.

## Conventions

* British English in all prose: docs, comments, commit messages, CLI text.
* Every rule number lives in `config/default.toml` and `src/cold_orbit/config.py` (`Rules`). Never hard-code a rule value in the engine. Campaign numbers live in `config/campaign/*.toml` and `src/cold_orbit/campaign/config.py` (`CampaignRules`).
* The engine is pure: `resolve_turn` clones the state and never mutates its input. Tests check this. Engine state uses plain mutable dataclasses internally for speed, and only a clone is ever modified.
* One random rule: a shot that reaches a unit rolls to hit (A1 to A8). The roll hashes the hidden `GameState.seed` with the moment and squares (`engine/dice.py`), so `resolve_turn` stays pure. Views redact the seed. No other rule uses chance. Bots take a seed and use their own `random.Random`.
* Crew, guards and loose objects share one `Entity` type, and physics never branches on side. If a rule needs to differ by side, question it first (crew/guard/object symmetry is tested in `tests/test_properties.py`).
* Every effect emits an `Event` (`engine/events.py`) with `caused_by` links to the events that caused it. Metrics, chains, replays and UI read only events. New mechanics need new event kinds; add them to `COMBO_KINDS` if they are environment changes or abilities.
* Policies see only a `SideView` (`engine/view.py`). Never pass the full state to a bot.
* Rule changes: update `docs/resolution-rules.md`, add a scenario test, and log the reason and numbers in `docs/tuning-log.md`. Do not quietly change a rule that looks unfun or exploitable; log the evidence first.
* Commit small, with clear messages.
* Never read, edit, print or inspect `.env` or `.env.*` files (other than `.env.example`). Pass API tokens via environment variables instead.

## Commands

```bash
uv sync                                   # install
uv run pytest                             # all tests (about 10 s)
uv run ruff check src tests               # lint
uv run cold-orbit play                    # hot-seat game against guard AI
uv run cold-orbit simulate --games 1000   # batch (about 9 min on 4 cores with the greedy bot)
uv run cold-orbit simulate --games 200 --crew advance --no-measure   # fast smoke batch
uv run cold-orbit compare runs/A runs/B
uv run cold-orbit playtest --out runs/round-NN-x --compare runs/round-MM-y --target <finding id>   # about 15 min
uv run cold-orbit playtest --quick 0.25 --no-heldout --no-replays --out runs/scratch                   # about 3 min
uv run cold-orbit replay view FILE --side crew
uv run cold-orbit feedback pull --report  # player feedback from GitHub issues → runs/<time>-feedback/feedback.md
uv run cold-orbit campaign                # the campaign in the terminal
uv run cold-orbit campaign-sim --campaigns 60 --bot cautious   # about 1.5 min on 4 cores
uv run python scripts/build_web.py        # then serve web/ for the browser build (Pyodide)
```

## Layout

* `engine/`: `state.py` (data), `actions.py` (actions, plans, validation), `resolve.py` (phase pipeline), one module per system (`movement`, `combat`, `cover`, `physics`, `environment`, `vision`, `sound`, `mission`), `maploader.py`, `view.py`.
* `campaign/`: the travel layer (docs/campaign-rules.md). `apply.py` is the pure public entry point (`apply(state, action, cc)`), delegating to `context.py`, `contracts.py`, `travel.py` and `station.py`; alongside `orbits.py` (T rules), `economy.py` (prices, ship numbers), `chrome.py` (clinics, augment loans, instalments, U5 to U9), `view.py` (what the player and bots see; no seed), `bots.py` and `sim.py` (batches), `missions.py` (play or withdraw a pending mission). Missions start through `engine.mission.new_game(..., crew=[CrewStart...])` and come back through `debrief`.
* `ai/`: `guards.py`, `crew_random.py`, `crew_greedy.py`, `crew_beam.py`, `belief.py`, `options.py`, `evaluate.py`, `paths.py`.
* `analysis/`: `batch.py`, `metrics.py`, `chains.py`, `report.py`, `experience.py` (dead time, foreseeable harm, setbacks, confusion), `checks.py` (findings), `panel.py` (rounds and verdicts).
* Player feedback: `feedback.py` (questions, bundle format, issue text; runs in the browser too, so standard library only), `analysis/feedback.py` (pull issues with `gh api`, report), `web/js/feedback.js` (the form). Workflow from feedback to a round in `docs/feedback-loop.md`; cite issue numbers in `docs/tuning-log.md`. Pulled feedback lives in `playtests/inbox/` (not committed).
* Improvement loop: one change per round, judged with `playtest --compare` on the same seeds; round reports in `docs/rounds/`, every experiment (kept or reverted) in `docs/tuning-log.md`. Never read the held-out map (`salvage`) when choosing a change.
* `web_api.py` and `web/`: the browser build. `web_api.Session` wraps the engine for the page (JSON in and out, crew view only) and changes no rules. `web_api.CampaignSession` does the same for the campaign; `web/js/system.js` draws the Solar System map and station screens. Keep the Python side free of terminal I/O. Shared browser helpers live in `web/js/util.js`, the Pyodide worker bridge in `web/js/worker_client.js`, tactical plan projections in `web/js/plan.js` and first-game tips in `web/js/coach.js`. Campaign audio (`music.js` scenes, `ambience.js`, the `CAMPAIGN` cues in `sfx.js`, brief in `docs/campaign-audio.md`) is presentation only and is wired in from `system.js`. The page opens on a title screen (`#title`, wired in `main.js`, with a Saturn backdrop ray-cast in the browser by `web/js/vista.js`) that leads to the campaign; a new campaign (or the title’s Prologue button) first plays the skippable narrated prologue (`web/js/intro.js`, text in `web/audio/narration/script.json`, brief in `docs/intro-narration.md`); a new campaign then opens the crew manifest (`#muster`, `web/js/manifest.js`), and `web/js/portrait.js` draws crew portraits from a small integer `look`; skirmish is the secondary mode. The page is ES modules in `web/js/` (isometric canvas, no build step); `window.__cold_orbit` exposes state and camera for Playwright checks.
* `art/`: Forma models (`models/*.forma`) and `build.mjs`, which renders them into `web/sprites/atlas.png` and `atlas.json` (`cd art && npm install && npm run build`; Node only, nothing in Python). The atlas is committed. Art is presentation only: `render.js` keeps a procedural fallback for every sprite.
* `tests/helpers.py` builds scenarios from inline ASCII: `E G S L` are crew (ids `e g s l`), digits are guards (`g1`…), `_` is a low wall.

## Open questions

* Leader command: implemented as a plan-time conditional trigger (rules L1 to L4). Is it fun, or too fiddly to plan?
* Moving dodges shots (S2). Overwatch (W1 to W5) was added so movers can be stopped. Does it make crossing sight lines too punishing, and do guards need it too (they do not use it yet)?
* Breach seal before a break does nothing (V5). Too harsh?
* The dock pipe at (6, 6) is in sight of the crew spawn, and the greedy bot shoots it on turn 1 in nearly every game; it adds roughly 15 to 25 points of crew win rate (see `docs/tuning-log.md`). Is that opening too obvious for human players?
* Vacuum harm wounds every beat (V3). Probably too lethal; watch vacuum in the usage table.
* Accuracy (A1 to A8) is new: are misses fair or just bad luck, is Aim worth its AP, and should cover lower the hit chance? Scenario tests switch accuracy off unless they test it.
* Cover (K1 to K5): a covered hit pins (−1 AP next turn) instead of wounding. Lean (Y1 to Y3) lets a unit beside a wall shoot round a corner, but sight is unchanged and bots do not use it yet; seeing round corners is the next step. Do pins stall firefights?
* Noise cells are 3 × 3. The predictability lift in reports says how readable clues are.
* Stance (B1 to B7): run, sneak (crouch) or crawl (prone). Is prone too strong at range? No map has a low wall yet, so screening (B5) is untested in play.
* Torches (brief: combine with power cuts) are not implemented.
* Side jobs (O3 to O5, campaign J7): salvage caches (`$`) and the transmitter job (`T`, only the `transmitter_job` crew member) are optional and pay only if whoever did them gets out alive. Does that create the stay-or-go dilemma for people, or do players ignore them? `greedy:looter` is the bot that chases them. Read cache owners and the transmitter through `GameState.loot`, `transmitter_job` and `transmitter`.
* The first story job is on `hollow-vault` (three guards, a coolant pipe in sight of the spawn), not `cold-storage`. Is the pipe opener the "aha" it is meant to be for first-time players?
* Greedy crew still lose some games on time with the drill started: units stuck sliding on ice, or stopping while guards they cannot see are thought to be alive.
* Chains count causes within one turn only; an environment change made on an earlier turn is not part of the chain.
* Doors are open or closed; any unit next to a door can work it, and the engineer can work any door from the door control (K).
* Breach charges (X1 to X7): the engineer blows a hole in a wall a beat after planting. Holes live in `GameState.holes`; read tiles through `GameState.char`, not `map.char`, wherever state matters. A hull hole cannot be sealed: too strong? Crew bots never plant one yet.
* Campaign (C, E, F, J, M, Q, T rules): bots lose most campaigns because about 40% of greedy-bot missions end with the whole team dead, and one such loss ends the campaign. Is carry-over too punishing for people, or only for bots? See `docs/tuning-log.md`.
* Campaign: are encounters too frequent (0.6 to 1.0 a leg for the bots), and is trade worth the hold space (a quarter of the trader bot's income)?
* Setting: post-Singularity and cyberpunk (`docs/design-brief.md`, Setting). Neural upgrades are still lore only.
* Augments (U1 to U4) and faction loans (U5 to U9): an augment is a name on `Entity.augments`, so physics and sight check the entity, never the side. Guards have none yet. Does financing make chrome a trap or a lever, and is repossession (U9) readable? Crew bots never plan the extra reflex square (U4).
* Campaign: crew posts are tied to roles (one engineer, gunner, scout, leader). Hiring a second of a role is not possible yet.
