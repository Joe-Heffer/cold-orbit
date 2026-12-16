# Architecture checks

How the Python package is layered, and the CI checks that keep it that way. Two tools run them, in CI and as pre-commit hooks:

```bash
uv run lint-imports                          # import contracts (import-linter, pyproject.toml)
uv run python scripts/check_architecture.py  # cycles, determinism, size budgets
```

`tests/test_architecture.py` also runs the second check, so `uv run pytest` catches a failure before CI does.

## Layers

Each package may import only from the layers below it. Packages on one line separated by `|` are independent of each other.

```text
cli | web_api          entry points: terminal commands, the Pyodide bridge
ui | analysis          presentation; batch metrics and reports
campaign               the travel layer
replay                 saving and re-running games
game                   running one tactical game
ai                     guard AI, crew bots, belief, paths
engine                 the tactical rules
config | feedback      tactical rule values; the stdlib-only feedback schema
```

In practice:

* The engine never reaches up to bots, games or the UI. A helper that reads only events (such as `dodged_shot_ids`) belongs in `engine/events.py`, where both `analysis` and `web_api` can use it.
* `analysis` and `ui` do not import each other. If both need something, move it down a layer.

## Import contracts

`[tool.importlinter]` in `pyproject.toml` declares four contracts:

| Contract | Why |
|---|---|
| Packages depend only on the layers below them | Keeps the dependency graph a stack, so a change low down never needs a change above it to compile. |
| The browser bundle never reaches modules that `build_web.py` leaves out | `web_api` must not import `cli`, `analysis`, `ui.hotseat` or `ui.replay_viewer`, which are not shipped to the browser. Keep it in step with `SKIP` in `scripts/build_web.py`. |
| The feedback schema is standard library only | `feedback.py` is shared with the browser and must load without pydantic or the rest of the package (`docs/feedback-loop.md`). |
| Rules engines take chance from seeds, never from the clock or global randomness | `engine` and `campaign` may not import `random`, `time`, `datetime`, `uuid` or `secrets`. Two imports are allowed by name: `campaign.bots` takes a seeded `random.Random`, and `campaign.sim` times batch runs. |

## Checks in `scripts/check_architecture.py`

These are the rules import-linter cannot express. The first two never go in the baseline.

* **No import cycles** between modules at module level (imports under `if TYPE_CHECKING:` do not count). Break a cycle by moving the shared piece into a module both can import; see `campaign/names.py` for an example.
* **No clock, global randomness or salted hashing** outside `cli`, `ui` and `analysis`: no `random.<function>()` or `from random import <function>` (only `random.Random(seed)`), no `time.time()`, `time.strftime()`, `datetime.now()`, `uuid.uuid4()` or `os.urandom()`. In `engine` and `campaign`, no builtin `hash()` either, because Python salts it per process; use `engine/dice.py` or `campaign/rng.py`. This rule is static, so `tests/test_hash_seed_determinism.py` also runs a fixed-seed `simulate` and `campaign-sim` batch under two `PYTHONHASHSEED` values and requires the same results: it catches output that follows set or dict iteration order, which no single-process test can see.
* **No new function-level imports** of `cold_orbit` modules outside the entry points (`cli`, `web_api`, which defer heavy subsystems on purpose). An import inside a function usually hides a cycle. Move it to the top of the module; if that creates a cycle, fix the cycle.
* **Budgets** for each function and module, set in `[tool.cold_orbit.architecture]` in `pyproject.toml`:

| Budget | Limit | Notes |
|---|---|---|
| `complexity` | 10 | Cyclomatic complexity, counted as ruff's C901 counts it, so `ruff check --select C901` shows the same numbers. |
| `function_lines` | 80 | From the `def` line to the last line, docstring included. |
| `parameters` | 8 | Named parameters, not counting `self`, `cls`, `*args` or `**kwargs`. |
| `module_lines` | 800 | |

## The baseline is a ratchet

Code that broke a budget or held a function-level import before the checks existed is listed in `scripts/architecture_baseline.json`, keyed by `module:qualified.name`. The check fails when:

* a listed value grows, or a new function, module or lazy import breaks a budget: bring it back within the limit;
* a listed value shrinks or the entry is no longer over the limit: run `uv run python scripts/check_architecture.py --update` and commit the new baseline, so the gain is locked in.

So the baseline only ever gets shorter and its numbers only ever fall. Never edit it by hand to raise a number, and never raise a limit in `pyproject.toml` to get a change through: split the function instead. When a refactor touches a listed function, leaving it below its baseline number is enough; it does not need to reach the limit in one go.

The one exception so far: adopting `ruff format` (140 columns) changed how physical lines are counted, because the formatter wraps some long expressions. The baseline was re-measured once in that commit, which moved a few `function_lines` and `module_lines` entries by a handful of lines and added three functions that the wrapping took just past 80. No limit was raised. A formatter change is the only reason to re-measure; it goes in its own commit with nothing else.

## Splitting a function

The refactors that brought `describe`, `parse_map` and the campaign config's link checks within budget show the usual moves:

* A long `match` or `if` chain that maps a kind to a result becomes a table (`_DESCRIBE` in `engine/events.py`), with small named functions for the cases that branch.
* A long validator becomes one function per concern, called in a fixed order so the first error reported stays the same (`campaign/links.py`).
* A long parser becomes named stages that pass plain data along (`engine/maploader.py`).

Behaviour must not change in a refactor. Compare outputs on fixed seeds before and after (`playtest --compare`, or replays with `cold-orbit replay verify`).

## Other CI checks

CI (`.github/workflows/ci.yml`) also enforces these. All are deterministic: the same code gives the same verdict on any machine.

| Check | Command | What it enforces |
|---|---|---|
| Pre-commit hooks | `uv run pre-commit run --all-files` | File hygiene (final newline, trailing whitespace, TOML and YAML syntax, merge markers, files over 1 MB), `ruff check`, `ruff format --check`, `actionlint` on the workflows, and the two architecture checks above. |
| Formatter | `uv run ruff format src tests scripts` | One layout, at 140 columns. The bulk reformat is listed in `.git-blame-ignore-revs`; run `git config blame.ignoreRevsFile .git-blame-ignore-revs` to skip it in `git blame`. |
| Lint rules | `uv run ruff check src tests scripts` | The rule families in `[tool.ruff.lint]`, including `RUF`, `FURB`, `PTH`, `A` and `ISC`. The ignore list says why each exception exists. |
| Types | `uv run mypy src scripts` | Every function in `src` and `scripts` is fully annotated, untyped bodies are checked, and returning `Any` from a typed function is an error. |
| Test types | `uv run mypy tests --allow-untyped-defs --allow-incomplete-defs` | Test bodies are type-checked; test functions need not be annotated. |
| Tests | `uv run pytest --cov=cold_orbit --cov-fail-under=92` | Strict markers and config, strict `xfail`, every warning an error, and line coverage of at least 92%. Raise the floor when coverage rises; do not lower it. |

Prefer a precise type over `Any`: the pydantic models, `Pos`, `Event`, `SideView`, `Rules` and `CampaignRules` cover most of the engine. Code that reads the JSON-shaped views (the campaign bot, `web_api`) uses `dict[str, Any]`, named `JSON` in `campaign/bots.py`.
