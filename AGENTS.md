# Working notes for coding agents

Cold Orbit mechanics sandbox: a deterministic rules engine, bots, analysis and Pyodide browser build for tuning a simultaneous-turn tactics game and its Solar System campaign.

Docs: `docs/design-brief.md` (overview), `docs/resolution-rules.md` (tactical rules), `docs/campaign-rules.md` (campaign rules), `docs/cli-and-tooling.md` (CLI, bots, maps), `docs/browser-build.md` (web UI and audio), `docs/scenes-and-lore.md` (parallax scenes, Nano Banana generator, Codex lore), `docs/releases.md` (versioning and releases), `docs/architecture.md` (package layers and architecture checks).

## Conventions

* **British English** in all prose: docs, comments, commit messages, CLI and UI text.
* **No hard-coded rule values:** tactical numbers live in `config/default.toml` and `src/cold_orbit/config.py` (`Rules`); campaign numbers live in `config/campaign/*.toml` and `src/cold_orbit/campaign/config.py` (`CampaignRules`).
* **Pure, deterministic transitions:** `engine.resolve.resolve_turn` and `campaign.apply.apply` clone state and never mutate inputs. Chance uses seeded hashing only (`engine/dice.py`); views redact seeds. Pass bots a `SideView` (or campaign view) and a seeded `random.Random`, never full state.
* **Entity symmetry:** crew, guards and loose objects share `Entity`; physics and sight inspect entity state, never side (`tests/test_properties.py`). Read tiles via `GameState.char` (accounts for `holes`), not `map.char`.
* **Events only:** every effect emits an `Event` (`engine/events.py`) with `caused_by` links. Metrics, chains, replays and UIs read only events; add new environment or ability kinds to `COMBO_KINDS`.
* **Layers and budgets:** packages import only from the layers below them, with no import cycles and no new function-level imports (`docs/architecture.md`). Functions and modules stay within the budgets in `pyproject.toml`; `scripts/architecture_baseline.json` lists older debt and may only shrink. Split code rather than raise a limit or a baseline number.
* **Types and style:** annotate every function in `src` and `scripts` (mypy runs with `disallow_untyped_defs`); prefer precise types to `Any`. Code is laid out by `ruff format` at 140 columns. Pytest treats warnings as errors and CI keeps line coverage at 92% or more (`docs/architecture.md`, Other CI checks).
* **Evidence-led rule changes:** one change per round. Update `docs/resolution-rules.md` or `docs/campaign-rules.md`, add a scenario test, compare on fixed seeds (`playtest --compare`), and log kept or reverted results in `docs/tuning-log.md`. Never inspect the held-out map (`salvage`) when choosing a change.
* **Git & secrets:** make small commits with Conventional Commit messages (`feat:`, `fix:`, `tune:`, `docs:`; release-please reads them, see `docs/releases.md`). Never hand-edit `CHANGELOG.md` or version numbers. Never read, edit, print or inspect `.env` or `.env.*` files (except `.env.example`).

## Commands

Full CLI reference in `docs/cli-and-tooling.md`.

```bash
uv sync
uv run pytest
uv run pre-commit run --all-files             # hygiene, ruff check and format, actionlint, architecture
uv run mypy src scripts                       # every def annotated
uv run mypy tests --allow-untyped-defs --allow-incomplete-defs
uv run python scripts/check_architecture.py   # --update after shrinking listed debt
uv run cold-orbit playtest --quick 0.25 --no-heldout --no-replays --out runs/scratch
uv run python scripts/build_web.py
```

## Layout

* `src/cold_orbit/engine/`: tactical state, actions, phase pipeline (`resolve.py`), systems and `SideView`.
* `src/cold_orbit/campaign/`: travel, stations, contracts, exploration and chrome (`apply.py` entry point).
* `src/cold_orbit/ai/` & `analysis/`: guard/crew policies, batch metrics, causal chains, checks and round panels.
* `src/cold_orbit/feedback.py`: stdlib-only player feedback schema shared with the browser (`docs/feedback-loop.md`).
* `src/cold_orbit/web_api.py` & `web/`: JSON-only Pyodide bridge (no terminal I/O) and ES-module canvas UI (`window.__cold_orbit` for Playwright).
* `art/`: Forma models rendered to `web/sprites/atlas.{png,json}` (`render.js` keeps procedural fallbacks); `art/scenes/scenes.toml` is the scene catalogue painted into `web/scenes/` by `scripts/generate_scenes.py`.
* `tests/helpers.py`: ASCII scenario builder (`E G S L` crew, digits guards, `_` low wall).
