![Cold Orbit: glowing blue title lettering and tagline beside a ringed planet in deep space](docs/images/cover.jpg)

[![CI](https://github.com/Joe-Heffer/cold-orbit/actions/workflows/ci.yml/badge.svg)](https://github.com/Joe-Heffer/cold-orbit/actions/workflows/ci.yml)

> [!NOTE]
> [**Play the game**](https://joe-heffer.github.io/cold-orbit/) in your web browser.

A sandbox for designing, testing and tuning the core loop of Cold Orbit, a simultaneous-turn tactics game set in a colonised Solar System. It is not the final game: there is no final engine, and the art is placeholder sprites for the browser build. It exists to find out whether the core loop is fun, and to find broken strategies before players do. A first campaign layer flies the crew's ship, the Kittiwake, between stations around the Solar System so missions can be tested with carry-over.

## Documentation

* **Design & rules:** [`docs/design-brief.md`](docs/design-brief.md) · [`docs/resolution-rules.md`](docs/resolution-rules.md) (provisional) · [`docs/campaign-rules.md`](docs/campaign-rules.md)
* **Tuning & playtests:** [`docs/tuning-log.md`](docs/tuning-log.md) · [`docs/playtest-template.md`](docs/playtest-template.md) · [`docs/feedback-loop.md`](docs/feedback-loop.md)
* **Tooling & browser build:** [`docs/cli-and-tooling.md`](docs/cli-and-tooling.md) · [`docs/browser-build.md`](docs/browser-build.md)

## Quick start

Needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest
```

Play in the terminal (hot-seat skirmish against the guard AI, or the campaign):

```bash
uv run cold-orbit play
uv run cold-orbit campaign
```

Or build and serve the browser client locally:

```bash
uv run python scripts/build_web.py
python3 -m http.server -d web 8000   # then open http://localhost:8000
```

See [`docs/cli-and-tooling.md`](docs/cli-and-tooling.md) for simulation, playtest and replay commands, bot policies, map format and package layout, and [`docs/browser-build.md`](docs/browser-build.md) for browser controls, audio and deployment.

## Contributing

Playtesters, rules arguers, map makers and coders are all welcome. The quickest way to help is to play the browser build and press **Feedback** at the end. See [`CONTRIBUTING.md`](CONTRIBUTING.md) for ways to help, conventions and how rule changes are judged. Open issues labelled `good first issue` are a good place to start.
