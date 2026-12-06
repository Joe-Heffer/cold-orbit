## What changed

<!-- Brief summary of the change. Keep pull requests focused on one idea. -->

## Why

<!-- Link the issue, playtest feedback or finding this addresses. -->

## Rule or balance changes (if any)

<!-- Rule changes are judged on evidence (see CONTRIBUTING.md). Leave blank for non-rule changes. -->

- [ ] Updated `docs/resolution-rules.md` or `docs/campaign-rules.md`
- [ ] Added a scenario test
- [ ] Logged the reason and `cold-orbit playtest --compare` numbers in `docs/tuning-log.md`
- [ ] Did not read the held-out map (`salvage`) when choosing the change

## Checks

- [ ] `uv run pytest` passes
- [ ] `uv run ruff check src tests scripts` passes
- [ ] Browser changes verified (`uv run python scripts/build_web.py` and checked in a browser, if applicable)
