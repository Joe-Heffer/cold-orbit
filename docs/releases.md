# Releases

The browser build deploys from `main` on every push (`.github/workflows/pages.yml`), so a release is a labelled snapshot of what is already live. Nothing is gated on it.

## How it works

* Pull requests are squash-merged and the **PR title** becomes the commit message. `pr-title.yml` requires a Conventional Commits title: `type: summary`, with `!` or a `BREAKING CHANGE:` footer for breaking changes.
* `release-please.yml` runs daily (and on demand from the Actions tab). It opens or updates a single release PR that bumps the version and prepends to `CHANGELOG.md`, then enables auto-merge on it.
* When CI passes the PR merges, release-please tags `vX.Y.Z` and publishes a GitHub release. Batching daily avoids one release per push.
* Versions are bumped in `pyproject.toml`, `src/cold_orbit/__init__.py` (`__version__`, also reported as `engine_version` in games) and the `cold-orbit` entry in `uv.lock`.

## itch.io

`.github/workflows/itch.yml` builds `web/` and pushes it to the `html5` channel of `ITCH_TARGET` with butler each time a GitHub release is published, so itch.io follows tagged releases rather than every push. Run it by hand from the Actions tab to push the current `main`. Releases only start the workflow if release-please uses `RELEASE_PLEASE_TOKEN`, as releases created with `GITHUB_TOKEN` trigger nothing.

## Commit types

| Type | Changelog | Version bump (pre-1.0) |
| --- | --- | --- |
| `feat` | Features | minor |
| `fix` | Bug fixes | patch |
| `tune` | Rules and balance | patch |
| `perf`, `deps`, `revert` | listed | patch |
| `docs`, `test`, `ci`, `build`, `refactor`, `chore` | hidden | none |

Use `tune:` for kept rule or balance changes (see `docs/tuning-log.md`). Use `feat!:` or `tune!:` when a change alters replay or save compatibility. Before 1.0 a breaking change bumps the minor version.

## One-off setup

1. Add a `RELEASE_PLEASE_TOKEN` repository secret: a fine-grained personal access token (or GitHub App token) with Contents and Pull requests read and write. Pull requests opened with the default `GITHUB_TOKEN` do not trigger CI, so a required check would never report and auto-merge would wait for ever.
2. Settings, General: enable **Allow auto-merge**.
3. Make CI (`check`) a required status check on `main`.

4. For itch.io, in the `itch.io` environment (Settings, Environments), add a `BUTLER_API_KEY` secret (itch.io, Settings, API keys) and an `ITCH_TARGET` variable (`user/game`). On itch.io, create the game with kind of project **HTML**, then tick **This file will be played in the browser** on the `html5` channel after the first push.

Without the secret the workflow still opens the release PR; merge it by hand after running CI via a manual push to its branch.

## Releasing early or holding a release

* Early: run the **Release** workflow from the Actions tab, then merge the PR when CI is green.
* Hold: close auto-merge on the open release PR. It keeps updating until merged.
* Force a version: add `Release-As: 0.2.0` to the footer of a commit on `main`.
