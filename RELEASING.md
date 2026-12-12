# Releasing

Cold Orbit uses [release-please](https://github.com/googleapis/release-please) to version, tag and publish releases. The browser build deploys from `main` on every push, so a release is a labelled snapshot of what is already live. Nothing is gated on it. Background and commit types are in `docs/releases.md`.

## How a release happens

1. Pull requests are squash-merged. The PR title becomes the commit message, so it must be a Conventional Commit (`feat:`, `fix:`, `tune:`, and so on). `pr-title.yml` enforces this.
2. The **Release** workflow (`.github/workflows/release-please.yml`) runs daily at 05:17 UTC, or on demand from the Actions tab.
3. If there are releasable commits since the last tag, it opens or updates one PR titled `chore(main): release X.Y.Z`. The PR bumps the version in `pyproject.toml`, `src/cold_orbit/__init__.py` and `uv.lock`, and prepends to `CHANGELOG.md`.
4. The workflow enables auto-merge on that PR. Once CI passes, it merges.
5. The merge creates the `vX.Y.Z` tag and a GitHub release. That in turn publishes the container image (`container.yml`) and pushes the web build to itch.io (`itch.yml`).

Only `feat`, `fix`, `tune`, `perf`, `deps` and `revert` commits trigger a release. `docs`, `test`, `ci`, `build`, `refactor` and `chore` are hidden and do not.

## Setting up RELEASE_PLEASE_TOKEN

Pull requests and releases created with the default `GITHUB_TOKEN` do not start other workflows. Without a separate token, the release PR never gets a CI run, the required `check` status never reports, auto-merge waits for ever, and the itch.io and container workflows never fire on release.

### Option A: fine-grained personal access token

1. On GitHub, open **Settings**, **Developer settings**, **Personal access tokens**, **Fine-grained tokens**, then **Generate new token**.
2. Name it `cold-orbit-release-please`. Set an expiry (90 days to 1 year) and put a reminder in your calendar to renew it.
3. Set **Resource owner** to the account that owns the repository, and under **Repository access** choose **Only select repositories**, then `Joe-Heffer/cold-orbit`.
4. Under **Repository permissions** grant:
   * **Contents**: Read and write
   * **Pull requests**: Read and write
   * **Metadata**: Read-only (added automatically)
5. Generate the token and copy it. It is shown once.
6. In the repository, open **Settings**, **Secrets and variables**, **Actions**, **New repository secret**. Name it exactly `RELEASE_PLEASE_TOKEN` and paste the token.

Or from a terminal, which avoids the token appearing on screen or in shell history:

```bash
gh secret set RELEASE_PLEASE_TOKEN --repo Joe-Heffer/cold-orbit
```

`gh` prompts for the value.

### Option B: GitHub App (no expiry, not tied to a person)

1. Create a GitHub App (**Settings**, **Developer settings**, **GitHub Apps**, **New GitHub App**) with Contents and Pull requests set to read and write, and webhooks off.
2. Install it on `Joe-Heffer/cold-orbit` only.
3. Store its ID as the variable `RELEASE_APP_ID` and its private key as the secret `RELEASE_APP_PRIVATE_KEY`.
4. Add an `actions/create-github-app-token` step to `release-please.yml` and use its output in place of `secrets.RELEASE_PLEASE_TOKEN`.

Option A is simpler and enough for a single repository.

## Other one-off settings

1. **Settings**, **General**, **Pull Requests**: tick **Allow auto-merge**.
2. **Settings**, **Branches** (or **Rules**): protect `main` and make the CI `check` job a required status check. Auto-merge only waits for required checks, so without this it merges immediately.
3. For itch.io: add the `BUTLER_API_KEY` secret and the `ITCH_TARGET` variable (`user/game`). See `docs/releases.md`.

## Checking that it works

1. Run **Release** from the Actions tab (**Run workflow**, branch `main`).
2. Open the release PR. CI checks should appear on it within a minute. If none do, the token is missing or lacks permissions.
3. When CI is green the PR merges by itself. Check that the tag, the GitHub release, the container image and the itch.io upload follow.

## Troubleshooting

* **The run succeeds but no PR appears.** There are no releasable commits since the last tag. Look for `No user facing commits found` in the run log. Commits without a Conventional Commit prefix are ignored.
* **The release PR has no CI checks.** `RELEASE_PLEASE_TOKEN` is not set, has expired, or lacks Contents or Pull requests write access.
* **The PR is green but does not merge.** Auto-merge is not enabled in the repository settings, or a required check is missing.
* **The tag exists but the container or itch.io workflow did not run.** The release was created with `GITHUB_TOKEN`. Set the token and re-run those workflows from the Actions tab.
* **A bad version number.** Add `Release-As: X.Y.Z` to the footer of a commit on `main`.

## Releasing early or holding a release

* **Early:** run **Release** from the Actions tab, then let the PR merge when CI is green.
* **Hold:** disable auto-merge on the open release PR. It keeps updating until merged.
