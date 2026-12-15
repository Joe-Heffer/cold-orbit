# CLI, bots and tooling

Reference for running Cold Orbit from the terminal, running bot batches, automated playtesting, tuning configs, authoring maps and navigating the Python package.

## Commands

Run via `uv run cold-orbit ...`, or from the container image published to GitHub Packages (`docs/releases.md`). The image's working directory is `/work`, so mount a folder there to keep output:

```bash
docker run --rm -it -v "$PWD:/work" ghcr.io/joe-heffer/cold-orbit playtest --quick 0.25 --no-replays --out runs/scratch
```

| Command | What it does |
|---|---|
| `cold-orbit play [--guards ai\|human] [--crew human\|greedy] [--seed N]` | Hot-seat game in the terminal (`throw x,y flash` throws the leader’s flashbang). Each side sees only what its units can see. Resolution plays back beat by beat. Saves a replay to `replays/`. |
| `cold-orbit simulate [--games 1000] [--crew greedy] [--jobs N] [--config F] [--compare RUN]` | Headless batch. Writes a run directory under `runs/` with CSVs, `summary.json`, `report.md` and a replay per game. |
| `cold-orbit search [--games 100]` | Same as `simulate`, with the beam-search crew bot, to look for strategies that win too easily. |
| `cold-orbit report RUN_DIR` | Rebuild a run's report from its CSVs. |
| `cold-orbit report replays/` | Build a report from replay files, for example a folder of human playtests. |
| `cold-orbit feedback pull [--report]` / `cold-orbit feedback report [PATHS] [--since DATE] [--build SHA]` | Collect feedback players sent from the browser build (GitHub issues, with replays attached) into `playtests/inbox/`, and write `feedback.md`: ratings, human planning time, answers grouped by claim, replays to watch. See [`feedback-loop.md`](feedback-loop.md). |
| `cold-orbit compare RUN_A RUN_B` | Side-by-side metrics, config differences and trick shares. |
| `cold-orbit replay info FILE` | Print a replay's map, policies, seed, config, turn count and outcome. |
| `cold-orbit replay view FILE [--side crew\|guard\|all] [--turn N]` | Step through a replay beat by beat. A campaign replay lists its crew by name. |
| `cold-orbit replay verify FILE` | Re-run a replay and check every event matches. |
| `cold-orbit check-map [MAP]` | Validate and draw a map. |
| `cold-orbit campaign [--seed N] [--crew human\|greedy] [--load FILE]` | The campaign in the terminal: fly between stations, trade, take jobs; each mission opens in the hot-seat interface. Type `help` at the prompt. |
| `cold-orbit campaign-sim [--campaigns 40] [--bot mercenary\|trader\|cautious\|prospector] [--crew greedy]` | Run many campaigns with a campaign bot, missions played by a crew bot. Writes `campaigns.csv`, `missions.csv`, `encounters.csv`, `summary.json` and `report.md` under `runs/`. About 1.5 minutes for 60 campaigns on 4 cores. At an encounter, bots score each choice from the view: a choice that starts a ship engagement carries the enemy's hull, helm, guns and preferred range, which a bot weighs against its own hull share, fuel and station ratings plus a per-style appetite (`ENGAGE_*` in `campaign/bots.py`, bot policy rather than rules). `campaigns.csv` also records the first day the ship docked in the belt, at Jupiter and at Saturn (`dock_belt`, `dock_jupiter`, `dock_saturn`) and whether an upgrade easing that region's strain was fitted by then (`covered_*`); the report shows how many campaigns got there, the median day, how many were covered, and how many docked in that order. |
| `cold-orbit playtest [--config F] [--quick 0.25] [--compare ROUND] [--target ID]` | One improvement round: the bot panel (`config/panel.toml`) plays every tuning map and the held-out map, the checks (`config/checks.toml`) rank problems, and `round.md` lists the evidence and replays to watch. With `--compare`, `verdict.md` judges this round against a previous one game by game. |

`uv run python scripts/bench_engine.py [--seeds 3] [--profile]` times the calls the browser build makes (`web_api`: view, auto plan, projection, options, resolve) on every tuning map with fixed seeds, to check performance work. Sight (`engine/vision.py`) caches each square's static field of view by door and hole state (`_fov_static`); callers making many sight checks on one state pass `sight_keys(state)` so the keys are built once.

### Terminal hot-seat prompt

Type `help` at the prompt. Each unit has two actions to place on three beats, for example:

* `eng 1 move 3,8`
* `gun 2 shoot 9,4`
* `gun 2 watch 9,4` (overwatch)
* `eng 3 set D2 closed`
* `sco 1 listen`

`auto` asks the greedy bot for a suggestion; `done` commits. Two people can share the keyboard with `--guards human`.

## Bot policies

Every player and bot sees only its side's `SideView`.

* **Crew policies:** `random`, `advance` (walk to the goal), `novice` (greedy with few candidates), `greedy` (one-turn lookahead against sampled guard positions), `lookahead` (greedy that also plays one follow-up turn, to see delayed payoffs), `planner` (greedy with two follow-up turns, errands that walk the engineer to a console or a shortcut wall over several turns, and distance to the goal scored once at the end of the rollout; `ai/errands.py`, about four times the cost of `greedy`), `beam` (beam search over the crew's joint plan), `hunter:<event kind>` (greedy that tries to use one trick as often as it can).
* **Crew planner styles** (append after a colon, e.g. `greedy:cautious`): `balanced`, `cautious`, `aggressive`, `saboteur` (likes environment changes), `rusher` (ignores kills), `looter` (prioritises side jobs).
* **Guard policies:** `ai` (scripted), `ai:alert` (longer memory, faster follow-up shot), `random`.

## Automated playtesting and analysis

Each analysis tool tests one of the claims in [`design-brief.md`](design-brief.md):

| Claim | How the sandbox tests it |
|---|---|
| Players invent combinations we did not plan | Causal combination chains in every batch report; chains missing from `designed_combos` in the config are listed as candidate unplanned combinations |
| A success feels earned and a failure can be explained | Every outcome links back through the event log to the actions that caused it; replays step through it beat by beat; diversity of winning approaches; predictability of hidden guards from the clues |
| Planning a turn takes under two minutes | Branching factor per turn in every report; human planning time is recorded in each replay |
| Players want another go | Hot-seat play plus [`playtest-template.md`](playtest-template.md); reports show mission length, near misses and win rate as proxies |
| No single trick wins every time | Trick dominance table: share of wins and win rate with and without each environment change or ability; `search` runs the strongest bot to hunt for dominant tricks |

`cold-orbit playtest` runs a panel of players on several missions and checks for symptoms that make tactics games boring or annoying: one trick that wins, missions too easy or too hard for a skill level, a small gap between planners and walkers, timing that rarely matters, unused or pointless abilities, dead turns, endings that drag, few swings in estimated win chance, harm from guards the crew had no clue about, self-inflicted harm, hopeless early setbacks, surprising no-op outcomes, units that bounce between squares or stand idle, long quiet stretches, deaths from guards the crew never saw, a first wound that decides the game, play that collapses onto one action, and crew members whose actions rarely lead to anything. Each finding has a severity, a confidence (from the number of games), evidence and replays to watch. Rate-based findings need the Wilson 90% bound, not the point estimate, to pass the threshold, so a handful of games cannot trigger one. These are symptoms, not a measure of fun; thresholds are first guesses and are revised in [`tuning-log.md`](tuning-log.md) when wrong. Round reports live in `docs/rounds/`.

The round's panel-wide measures include a doorway line (Y4): the share of shots at a unit taken from or at a unit standing next to a door frame, the hit rate on those shots against all others, and how often door-frame heavy cover applied. It reads only events: shot events carry `first` (the first unit reached), `from_doorway`, `at_doorway` and `heavy`, and the per-game columns are `shots`, `shot_hits`, `door_shots`, `door_hits`, `door_from`, `door_at`, `heavy_shots` and `heavy_hits`.

Each round also writes `next.md`: the worst finding, its replays and the levers that can move it, with the one-change and held-out rules. With `--compare ROUND --target FINDING_ID`, `verdict.md` ends in a decision, using the `[verdict]` gates in `config/checks.toml`: **KEEP** (the target's rank fell and nothing regressed), **REVERT** (a new finding above the rank limit, a paired win-rate drop on a tuning map (the walking floor, `advance`, is reported but not gated, since a skill-gap fix may need it to lose), a worse held-out map or a worse headline measure) or **INCONCLUSIVE** (no regression, but the target did not move). Every `COMBO_KINDS` entry must be either in `CREW_CHOICES` or `KIT_EXEMPT` in `analysis/checks.py`, so new abilities are judged by the unused and pointless-ability checks (a test enforces this).

**Maps:** `repossession`, `cold-storage` and `relay` are used for diagnosis; `salvage` is held out and only used to check that a kept change does not make other missions worse. `derelict` is a campaign map (boarding actions and one story job) and is not in the panel. `kittiwake` is the crew's own ship, used only for defence missions (O8) when the enemy boards, and is not in the panel either. `hollow-vault` is the first story job, built to be forgiving, and is not in the panel either. Use `--crew greedy:looter` to play a crew that goes for every side job (O3, O4).

## Tuning loop

1. Copy a config and override what you want to test (`config/short-shots.toml` shows how: `extends = "default.toml"` and only the changed values). A `[[crew]]` entry may set a loadout (`weapon`, `grenades`, `slow_grenades`, `decoys`, `charges`, `flashbangs`; rules E1 to E3); `config/loadouts-mixed.toml` is an example. A variant’s `[[crew]]` list replaces the whole default list.
2. Run a batch and compare with the last one:

```bash
uv run cold-orbit simulate --config config/short-shots.toml --games 500 --compare runs/<previous run>
```

3. Record the change, the reason and the numbers in [`tuning-log.md`](tuning-log.md).

## Maps

Maps are TOML files with an ASCII layout; see `maps/repossession.toml`.

* `#` wall, `.` floor, `_` low wall
* `+` sealable door, `W` window
* `~` coolant pipe, `V` gravity switch, `P` power panel, `K` door control, `C` drill console
* `$` salvage cache, `T` transmitter point
* `o` crate, `*` ice-dust canister

Rooms are flood-filled from one seed square each. In play, `^` marks a wall blown open by a breach charge and `X` a breach to space. `cold-orbit check-map` validates a map and draws it.

## Package layout

* `src/cold_orbit/engine/`: the tactical rules. `resolve_turn(state, plans, config) -> (new_state, events)` is pure and deterministic. Every beat runs the phases in [`resolution-rules.md`](resolution-rules.md) and emits typed events with causal links (`caused_by`).
* `src/cold_orbit/campaign/`: the travel layer ([`campaign-rules.md`](campaign-rules.md)). Follows the same purity, seeded-hash and event rules as the tactical engine.
* `src/cold_orbit/ai/`: guard AI, crew bots, the belief model for hidden guards, path finding.
* `src/cold_orbit/analysis/`: batch runs, per-game metrics, combination chains, reports and comparisons.
* `src/cold_orbit/ui/`: plain-text renderer, hot-seat play and the replay viewer. No dependencies beyond the standard library.
* `src/cold_orbit/game.py` and `replay.py`: running a game and saving or re-running it.

Packages import only from the layers below them; [`architecture.md`](architecture.md) gives the order and the checks that enforce it.

Dependencies are kept light: `pydantic` for validating config and maps, standard library for everything else; `pyarrow` is optional (`uv sync --extra parquet`, then `--parquet`).
