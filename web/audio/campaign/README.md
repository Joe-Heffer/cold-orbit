# Campaign music

The encoded pieces are here as `<piece>.ogg` and `<piece>.m4a`:

* `map`: the Solar System map and time in flight
* `inner`: Inner Compact stations (Tycho Freeport, Gateway Ring, Aphrodite Aerostat)
* `ares`: Ares Directorate stations (Caloris Foundry, Phobos Yard)
* `belt`: Belt Free Ports (Ceres Hollow, Vesta Drift Market, Ganymede Relay)
* `ring`: Ring Miners' Union (Callisto Ice Works, Titan, Drill 9)
* `hulk`: the derelict *Long Patience*
* `intro`: the prologue narration
* `title`: the opening title screen (loops)

Encode from source files with `uv run python scripts/encode_music.py --campaign DIR`. A missing piece falls back to `map`, then to the mission tracks, so the page works with none of them. The brief for each piece is in `docs/campaign-audio.md`.
