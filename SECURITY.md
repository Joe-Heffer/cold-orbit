# Security policy

## Supported versions

Only the latest commit on `main` is supported. There are no maintained release branches.

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub’s private reporting instead: open the **Security** tab of this repository and choose **Report a vulnerability**.

Include:

* a description of the problem and its impact
* steps to reproduce, or a proof of concept
* the affected commit, and the browser if it concerns the web build

You can expect an acknowledgement within seven days. Fixes are made on a best-effort basis, as this is a hobby project, and reporters are credited unless they ask otherwise.

## Scope

In scope:

* the browser build in `web/` (script injection, unsafe handling of imported replays or feedback files)
* the Pyodide bridge in `src/cold_orbit/web_api.py`
* the build and CI scripts in `scripts/` and `.github/`
* leaked secrets in the repository history

Out of scope:

* game balance, rules exploits and bot behaviour
* denial of service through deliberately huge local inputs
* vulnerabilities in third-party dependencies that are already reported upstream (Dependabot tracks these)
