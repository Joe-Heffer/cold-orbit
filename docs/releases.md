# Releases

The browser build deploys from `main` on every push (`.github/workflows/pages.yml`), so a release is a labelled snapshot of what is already live. Nothing is gated on it.

## How it works

* Pull requests are squash-merged and the **PR title** becomes the commit message. `pr-title.yml` requires a Conventional Commits title: `type: summary`, with `!` or a `BREAKING CHANGE:` footer for breaking changes.
* `release-please.yml` runs daily (and on demand from the Actions tab). It opens or updates a single release PR that bumps the version and prepends to `CHANGELOG.md`, then enables auto-merge on it.
* When CI passes the PR merges, release-please tags `vX.Y.Z` and publishes a GitHub release. Batching daily avoids one release per push.
* The same run publishes a container image of the command line to GitHub Packages (`container.yml`), tagged `X.Y.Z`, `X.Y` and `latest`. Running **Container image** from the Actions tab publishes the current branch as `edge`.
* Versions are bumped in `pyproject.toml` and `src/cold_orbit/__init__.py` (`__version__`, also reported as `engine_version` in games). release-please cannot edit the `cold-orbit` entry in `uv.lock` (its TOML updater has no filter expressions), so the `lockfile` job in `release-please.yml` runs `uv lock` on the release branch and pushes the result. Auto-merge is enabled by a separate `automerge` job that needs `lockfile`, so a release PR never merges before its lockfile is refreshed (enabling it earlier let it merge within seconds and leave `main` with a stale `uv.lock`, which broke CI and the container build). If the `lockfile` job fails, the PR is left for a manual merge. Run `uv lock` by hand if CI reports a stale lockfile. The `lockfile` job skips itself when the release PR is already merged (its branch is gone), and `automerge` then does nothing. `container.yml` also runs `uv lock` before building a release tag, so a tag cut with a stale lockfile (`v0.2.0`, `v0.3.0`) still builds.

## itch.io

`.github/workflows/itch.yml` builds `web/` and pushes it to the `html5` channel of `ITCH_TARGET` with butler each time a GitHub release is published, so itch.io follows tagged releases rather than every push. Run it by hand from the Actions tab to push the current `main`. Releases only start the workflow if release-please uses `RELEASE_PLEASE_TOKEN`, as releases created with `GITHUB_TOKEN` trigger nothing.

## Container image (GitHub Packages)

GitHub Packages is GitHub's registry for software packages, tied to a repository. It hosts npm, Maven, Gradle, NuGet and RubyGems packages, and container images at `ghcr.io`. It has no Python (PyPI) registry, so Cold Orbit is published as a container image built from the `Dockerfile`: Python 3.12, the locked runtime dependencies, `src/`, `config/` and `maps/`, with `cold-orbit` as the entry point.

```bash
docker run --rm -it ghcr.io/joe-heffer/cold-orbit:latest play
```

A new package is private until made public: after the first publish, open the package from the repository's **Packages** sidebar, then **Package settings**, **Change visibility**. The image's `org.opencontainers.image.source` label links it to this repository, so it inherits the repository's access settings.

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

4. For itch.io, add a `BUTLER_API_KEY` repository secret (itch.io, Settings, API keys) and an `ITCH_TARGET` repository variable (`user/game`). On itch.io, create the game with kind of project **HTML**, then tick **This file will be played in the browser** on the `html5` channel after the first push.

Without the secret the workflow still opens the release PR; merge it by hand after running CI via a manual push to its branch.

## Releasing early or holding a release

* Early: run the **Release** workflow from the Actions tab, then merge the PR when CI is green.
* Hold: close auto-merge on the open release PR. It keeps updating until merged.
* Force a version: add `Release-As: 0.2.0` to the footer of a commit on `main`.
