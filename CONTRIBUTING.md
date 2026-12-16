# Contributing to Cold Orbit

Thank you for taking an interest. This is a small sandbox for tuning a simultaneous-turn tactics game, and it improves fastest when more people play it, break it and argue with it. You do not need to write code to help.

## Ways to help

* **Play it.** Open the browser build, play a mission or a short campaign, and press **Feedback** when you finish. The form takes about two minutes and attaches your replay. Nothing else tells us as much about whether the game is fun.
* **Break it.** Look for a trick that wins every time, a rule that contradicts the docs, or a turn that resolves in a way you cannot explain. Open an issue with the replay file.
* **Argue with the rules.** Every rule in `docs/` is provisional (see `docs/tuning-log.md`). If you have an opinion on cover, stance, overwatch or campaign carry-over, say so in an issue.
* **Add a map.** Maps are ASCII files in `maps/`. A new map with a different shape of problem is one of the most useful contributions.
* **Add a bot or a check.** Bots live in `src/cold_orbit/ai/`, analysis checks in `src/cold_orbit/analysis/checks.py`.
* **Improve the docs.** Typos, unclear rules and missing examples are all welcome.
* **Art and sound.** Sprites are modelled in `art/`. Audio notes are in `docs/campaign-audio.md`. Please say where assets come from and under what licence.

## First steps for code

You need Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest
uv run pre-commit run --all-files
uv run mypy src scripts
uv run mypy tests --allow-untyped-defs --allow-incomplete-defs
```

The pre-commit hooks cover file hygiene, `ruff check`, `ruff format`, `actionlint` and the architecture checks, which keep the package layered and functions and modules to a size budget. [`docs/architecture.md`](docs/architecture.md) explains every CI check and what to do when one fails. Run `uv run pre-commit install` to have the hooks run on each commit. CI runs the same checks.

The tests take about ten seconds. `uv run cold-orbit play` starts a hot-seat skirmish in the terminal, and `uv run cold-orbit campaign` starts the campaign. See [`docs/browser-build.md`](docs/browser-build.md) to build and serve the browser client locally, and [`docs/cli-and-tooling.md`](docs/cli-and-tooling.md) for simulation and playtest commands.

## Conventions

The full list is in `AGENTS.md`. The ones that matter most for a first pull request:

* British English in prose, comments and commit messages.
* Pull request titles use Conventional Commits (`feat:`, `fix:`, `tune:`, `docs:` and so on). Releases are automated from them; see [`docs/releases.md`](docs/releases.md).
* Every tactical rule number lives in `config/default.toml` and `src/cold_orbit/config.py`, and every campaign rule number lives in `config/campaign/*.toml` and `src/cold_orbit/campaign/config.py`. Do not hard-code a rule value in the engine.
* The engine is pure: `resolve_turn` never mutates its input.
* Every effect emits an event, and metrics, replays and the UI read only events.
* Bots see only a `SideView`, never the full state.

## Changing a rule

Rule changes are judged on evidence, one at a time.

1. Open an issue first, describing the problem and any replays or numbers that show it.
2. Make one change.
3. Update `docs/resolution-rules.md` or `docs/campaign-rules.md` and add a scenario test (`tests/helpers.py` builds scenarios from ASCII).
4. Run `uv run cold-orbit playtest --compare` against a baseline on the same seeds, and log the reason and numbers in `docs/tuning-log.md`, whether the change is kept or reverted.

Do not read the held-out map (`salvage`) when choosing a change.

## Pull requests

* Keep them small and focused. One idea per pull request is easier to review and easier to revert.
* Say what changed and why, and link the issue or feedback it came from.
* Make sure `pytest`, the pre-commit hooks and `mypy` pass.
* If you are unsure whether something fits, open an issue or a draft pull request and ask. Early questions are welcome.

Contributions are released under the [MIT licence](LICENSE).

## Automated maintenance

* Dependabot (`.github/dependabot.yml`) opens weekly grouped PRs for Python dependencies and GitHub Actions.
* `dependabot-automerge.yml` enables auto-merge on those PRs unless the update is a major version.
* Auto-merge waits for CI. It needs *Allow auto-merge* in the repository settings and the `check` job as a required status check on `main`.
* The Pyodide version in `web/worker.js` is not tracked by Dependabot; bump it by hand.
