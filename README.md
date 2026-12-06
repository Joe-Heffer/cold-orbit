![Cold Orbit: Survive the Void. Title lettering over a blue ringed planet, ice-covered space stations and ships](docs/images/cover.jpg)

[![CI](https://github.com/Joe-Heffer/perihelion/actions/workflows/ci.yml/badge.svg)](https://github.com/Joe-Heffer/perihelion/actions/workflows/ci.yml)

A sandbox for designing, testing and tuning the core loop of Cold Orbit, a simultaneous-turn tactics game set in a colonised Solar System. It is not the game: there is no final engine, and the only art is placeholder sprites for the browser build. It exists to find out whether the core loop is fun, and to find broken strategies before players do. A first campaign layer flies the crew's ship between missions around the Solar System, so that missions can be tested with results that carry over.

* Rules: [`docs/design-brief.md`](docs/design-brief.md)
* How simultaneous actions resolve: [`docs/resolution-rules.md`](docs/resolution-rules.md) (provisional)
* The campaign (travel, encounters, trade, contracts, crew carry-over): [`docs/campaign-rules.md`](docs/campaign-rules.md)
* Every tuning change and why: [`docs/tuning-log.md`](docs/tuning-log.md)
* Human playtests: [`docs/playtest-template.md`](docs/playtest-template.md); player feedback from the browser build and how it becomes a change: [`docs/feedback-loop.md`](docs/feedback-loop.md)

## Contributing

Playtesters, rules arguers, map makers and coders are all welcome. The quickest way to help is to play the browser build and press **Feedback** at the end. See [`CONTRIBUTING.md`](CONTRIBUTING.md) for ways to help, first steps and how rule changes are judged. Open issues labelled `good first issue` are a good place to start.

## What the sketch has to prove

Each analysis tool serves at least one of these.

| Claim | How the sandbox tests it |
|---|---|
| Players invent combinations we did not plan | Causal combination chains in every batch report; chains missing from `designed_combos` in the config are listed as candidate unplanned combinations |
| A success feels earned and a failure can be explained | Every outcome links back through the event log to the actions that caused it; replays step through it beat by beat; diversity of winning approaches; predictability of hidden guards from the clues |
| Planning a turn takes under two minutes | Branching factor per turn in every report; human planning time is recorded in each replay |
| Players want another go | Hot-seat play plus the playtest template; reports show mission length, near misses and win rate as proxies |
| No single trick wins every time | Trick dominance table: share of wins and win rate with and without each environment change or ability; `search` runs the strongest bot to hunt for dominant tricks |

## Quick start

Needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

```bash
uv run pytest
```

Play the test mission (Repossession) against the guard AI:

```bash
uv run cold-orbit play
```

Type `help` at the prompt. Each unit has two actions to place on three beats, for example `eng 1 move 3,8`, `gun 2 shoot 9,4`, `gun 2 watch 9,4` (overwatch), `eng 3 set D2 closed`, `sco 1 listen`. `auto` asks the greedy bot for a suggestion; `done` commits. Two people can share the keyboard with `--guards human`.

## Commands

| Command | What it does |
|---|---|
| `cold-orbit play [--guards ai\|human] [--crew human\|greedy] [--seed N]` | Hot-seat game in the terminal. Each side sees only what its units can see. Resolution plays back beat by beat. Saves a replay to `replays/`. |
| `cold-orbit simulate [--games 1000] [--crew greedy] [--jobs N] [--config F] [--compare RUN]` | Headless batch. Writes a run directory under `runs/` with CSVs, `summary.json`, `report.md` and a replay per game. |
| `cold-orbit search [--games 100]` | Same as `simulate`, with the beam-search crew bot, to look for strategies that win too easily. |
| `cold-orbit report RUN_DIR` | Rebuild a run's report from its CSVs. |
| `cold-orbit report replays/` | Build a report from replay files, for example a folder of human playtests. |
| `cold-orbit feedback pull [--report]` / `cold-orbit feedback report [PATHS] [--since DATE] [--build SHA]` | Collect feedback players sent from the browser build (GitHub issues, with replays attached) into `playtests/inbox/`, and write `feedback.md`: ratings, human planning time, answers grouped by claim, replays to watch. See [`docs/feedback-loop.md`](docs/feedback-loop.md). |
| `cold-orbit compare RUN_A RUN_B` | Side-by-side metrics, config differences and trick shares. |
| `cold-orbit replay view FILE [--side crew\|guard\|all] [--turn N]` | Step through a replay beat by beat. |
| `cold-orbit replay verify FILE` | Re-run a replay and check every event matches. |
| `cold-orbit check-map [MAP]` | Validate and draw a map. |
| `cold-orbit campaign [--seed N] [--crew human\|greedy] [--load FILE]` | The campaign in the terminal: fly between stations, trade, take jobs; each mission opens in the hot-seat interface. Type `help` at the prompt. |
| `cold-orbit campaign-sim [--campaigns 40] [--bot mercenary\|trader\|cautious] [--crew greedy]` | Run many campaigns with a campaign bot, missions played by a crew bot. Writes `campaigns.csv`, `missions.csv`, `encounters.csv`, `summary.json` and `report.md` under `runs/`. About 1.5 minutes for 60 campaigns on 4 cores. |
| `cold-orbit playtest [--config F] [--quick 0.25] [--compare ROUND] [--target ID]` | One improvement round: the bot panel (`config/panel.toml`) plays every tuning map and the held-out map, the checks (`config/checks.toml`) rank problems, and `round.md` lists the evidence and replays to watch. With `--compare`, `verdict.md` judges this round against a previous one game by game. |

Crew policies: `random`, `advance` (walk to the goal), `novice` (greedy with few candidates), `greedy` (one-turn lookahead against sampled guard positions), `lookahead` (greedy that also plays one follow-up turn, to see delayed payoffs), `beam` (beam search over the crew's joint plan), `hunter:<event kind>` (greedy that tries to use one trick as often as it can). Any planner takes a style after a colon: `cautious`, `aggressive`, `saboteur` (likes environment changes), `rusher` (ignores kills). Guard policies: `ai` (scripted), `ai:alert` (longer memory, faster follow-up shot), `random`. Every player sees only its side's view.

## Play in the browser

The engine runs in the browser through Pyodide, so a playtester needs only a link. You command the crew and the guard AI plays the guards. The page shows only what the crew can see or hear.

```bash
uv run python scripts/build_web.py        # copies the Python sources and data into web/
python3 -m http.server -d web 8000        # then open http://localhost:8000
```

The station is drawn in isometric view (rotate with Q and E, zoom with the wheel, pan with the right mouse button). Click a crew member, then click a lit square to move, a guard to shoot, or Shift-click to set overwatch; the action buttons on the right cover everything else. Hovering shows what an action would do: the path, where a shot stops (counting where your other crew will be on that beat), a grenade's blast, or where a guard could walk. The timeline at the bottom shows every crew member's action on each beat, and flags shots that would hit an ally and moves that will bump into one. After End turn, each beat is animated with tracers, blasts and captions, then the game goes straight back to planning. Replay last turn (or R) plays the previous turn again without touching the plan in progress. A first game shows five short tips.

The page loads Pyodide (0.27.7) and its pydantic package from cdn.jsdelivr.net, so it needs network access to that host. The Python side is `src/cold_orbit/web_api.py`. It wraps the engine and changes no rules. The front end is plain ES modules in `web/js/` with no build step: `iso.js` (projection and picking), `render.js` (canvas drawing), `anim.js` (playback), `main.js` (planning, input and panels), `sprites.js` (the sprite atlas). Walls, doors, windows, pipes, consoles, loose objects and figures are sprites in `web/sprites/atlas.png`, modelled in [Forma](https://github.com/wrong-nebula/forma) and rendered to match the projection; see [`art/README.md`](art/README.md). `A` or the ◆ button switches to the plain procedural shapes, which are also drawn if the atlas fails to load. The held-out map (`salvage`) is left out of the map list. Generated files in `web/py`, `web/data` and `web/manifest.json` are not committed. `.github/workflows/pages.yml` publishes `web/` to GitHub Pages on every push to `main`. Enable it once under Settings, Pages, Source: GitHub Actions. Music (three tracks by jheffer, 48 kbps Opus with an AAC fallback, about 5 MB) lives in `web/audio/` and plays as a shuffled loop after the first click; `P` or the ♪ button mutes it. The campaign has its own sound (`docs/campaign-audio.md`): music scenes per faction's stations that cross-fade (`web/js/music.js`, pieces in `web/audio/campaign/`, falling back to the map piece and then the mission tracks), a ship ambience generated with Web Audio (`web/js/ambience.js`), and synthesised interface, travel, trade and encounter cues in `sfx.js`; `P` and `M` work on the campaign screen too. Re-encode with `uv run python scripts/encode_music.py DIR_OF_SOURCE_MP3S`. Sound effects (generated with ElevenLabs by `scripts/generate_sfx.py`, about 300 KB in `web/audio/sfx/`) play during turn playback; `M` or the speaker button mutes them. Voice barks for the crew and guards (ElevenLabs text-to-speech, generated by `scripts/generate_voices.py` from `ELEVENLABS_TEXT_TO_SPEECH_TOKEN`, about 1 MB in `web/audio/voice/`) play when units spot, wound, kill, die or use abilities, one at a time; `V` or the 🗣 button mutes them. `feel.js` holds the game-feel helpers. The screen shake grows with the size of the impact. A hit flashes the target, knocks it back and freezes playback for a moment. Killed units topple over, and shots and blasts throw sparks and debris. In planning, the cursor glides between squares and placing an action ripples. Interface ticks are synthesised in `sfx.js`. All of this is presentation only, and the browser's reduced-motion setting turns off the shake, the hit-stop and the CSS motion. A finished game can be downloaded as a replay and opened with `cold-orbit replay view`; the replay records how long the player planned each turn. **Feedback** (top bar, campaign map and end-of-mission banner) opens a short form that downloads the answers with the replay and opens a prefilled GitHub issue to attach them to (`web/js/feedback.js`, questions in `src/cold_orbit/feedback.py`, workflow in [`docs/feedback-loop.md`](docs/feedback-loop.md)).

## The campaign

The browser build opens on a title screen over a view of Saturn, its moons and the Kittiwake passing (drawn in the browser by `web/js/vista.js`; still under reduced motion): Continue campaign (when a save exists) or New campaign goes to the campaign layer, Skirmish plays a single mission, and `Campaign ✦` in a skirmish's top bar switches back. `cold-orbit campaign` runs the campaign in a terminal. The crew own a ship, the Kittiwake, and fly it between twelve stations on the planets, moons and asteroids, all moving on their orbits. Click a station to plot a course: the line runs to where the station will be when you arrive and is coloured by region (open space, the belt, a faction's space), and the panel shows days, fuel and risk at cruise or hard burn. In flight, encounters (raiders, inspections, distress beacons, derelicts, debris, storms) offer choices with their chances shown; some board a ship and start a mission on the new `derelict` map. Docked, the station panel has jobs, a market, the ship (fuel, repairs, upgrades) and the crew (medbay, hiring, kit). Missions use the usual tactical screen with the roster as it stands: wounds, deaths and used kit carry over, and Withdraw in the top bar ends a mission early (crew in the dock get away, anyone outside is left behind). Four story jobs make up the arc. The campaign saves itself in the browser. Rules: [`docs/campaign-rules.md`](docs/campaign-rules.md); numbers: `config/campaign/`.

The campaign engine (`src/cold_orbit/campaign/`) follows the same rules as the tactical one: `apply` is pure, all chance is a hash of a hidden seed, every effect is an event, and bots see only the player's view.

## Automated playtesting

`cold-orbit playtest` runs a panel of players on several missions and checks for symptoms that make tactics games boring or annoying: one trick that wins, missions too easy or too hard for a skill level, a small gap between planners and walkers, timing that rarely matters, unused or pointless abilities, dead turns, endings that drag, few swings in estimated win chance, harm from guards the crew had no clue about, self-inflicted harm, hopeless early setbacks and surprising no-op outcomes. Each finding has a severity, evidence and replays to watch. These are symptoms, not a measure of fun. Thresholds are first guesses and are revised in `docs/tuning-log.md` when wrong. Round reports live in `docs/rounds/`.

Maps: `repossession`, `cold-storage` and `relay` are used for diagnosis; `salvage` is held out and only used to check that a kept change does not make other missions worse. `derelict` is a campaign map (boarding actions and one story job) and is not in the panel.

## Tuning loop

1. Copy a config and override what you want to test (`config/short-shots.toml` shows how: `extends = "default.toml"` and only the changed values).
2. Run a batch and compare with the last one:

```bash
uv run cold-orbit simulate --config config/short-shots.toml --games 500 --compare runs/<previous run>
```

3. Record the change, the reason and the numbers in `docs/tuning-log.md`.

## Maps

Maps are TOML files with an ASCII layout; see `maps/repossession.toml`. Key: `#` wall, `.` floor, `+` sealable door, `W` window, `~` coolant pipe, `V` gravity switch, `P` power panel, `K` door control, `C` drill console, `o` crate, `*` ice-dust canister. Rooms are flood-filled from one seed square each. In play, `^` marks a wall blown open by a breach charge and `X` a breach to space. `cold-orbit check-map` validates a map and draws it.

## How it fits together

* `src/cold_orbit/engine/`: the rules. `resolve_turn(state, plans, config) -> (new_state, events)` is pure and deterministic. Every beat runs the phases in `docs/resolution-rules.md` and emits typed events with causal links (`caused_by`).
* `src/cold_orbit/ai/`: guard AI, crew bots, the belief model for hidden guards, path finding.
* `src/cold_orbit/analysis/`: batch runs, per-game metrics, combination chains, reports and comparisons.
* `src/cold_orbit/ui/`: plain-text renderer, hot-seat play and the replay viewer. No dependencies beyond the standard library.
* `src/cold_orbit/game.py` and `replay.py`: running a game and saving or re-running it.

Dependencies are kept light: `pydantic` for validating config and maps, standard library for everything else; `pyarrow` is optional (`uv sync --extra parquet`, then `--parquet`).

## Out of scope for now

Final art, sound and polish; the strategic layer; story and the traitor mechanic (the transmitter job is a stub event); bond abilities (the registry in `engine/abilities.py` has an extension point); multiple decks and destructible stations.
