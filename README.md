![Cold Orbit: glowing blue title lettering and tagline beside a ringed planet in deep space](docs/images/cover.jpg)

[![CI](https://github.com/Joe-Heffer/cold-orbit/actions/workflows/ci.yml/badge.svg)](https://github.com/Joe-Heffer/cold-orbit/actions/workflows/ci.yml)

> [!NOTE]
> [**Play the game**](https://joe-heffer.github.io/cold-orbit/) in your web browser.

**Cold Orbit** is a mechanics sandbox for a simultaneous-turn tactics game and Solar System campaign. It exists to test the core loop and uncover broken strategies before building the final game.

## Quick start

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run cold-orbit play      # terminal skirmish (or `campaign`)
```

Or run a released version from GitHub Packages without installing Python:

```bash
docker run --rm -it ghcr.io/joe-heffer/cold-orbit play
```

## Documentation & contributing

* **Rules & design:** [`docs/design-brief.md`](docs/design-brief.md) · [`docs/resolution-rules.md`](docs/resolution-rules.md) · [`docs/campaign-rules.md`](docs/campaign-rules.md)
* **CLI, bots & browser build:** [`docs/cli-and-tooling.md`](docs/cli-and-tooling.md) · [`docs/browser-build.md`](docs/browser-build.md)
* **Contributing & playtesting:** [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`docs/tuning-log.md`](docs/tuning-log.md) · [`docs/feedback-loop.md`](docs/feedback-loop.md)
