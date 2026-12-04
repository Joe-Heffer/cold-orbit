# Tuning log

Each entry records a config or rule change, why it was made, and what the numbers did. Rules that look unfun or exploitable are logged here with evidence before anything is changed.

Template:

```
## YYYY-MM-DD: short title

* Change: file and parameter, old → new (or “observation only”)
* Why:
* Runs compared: runs/<before> vs runs/<after> (games, crew policy, guard policy, seed)
* Result: win rate, mean turns, usage and chain shifts
* Decision:
```

## 2026-12-04: whole-station decompression made every broken window lethal

* Change: venting rules V2 and V3 in `docs/resolution-rules.md`; config `air_drain = 0.5` (flat pressure loss per beat for any breached zone) replaced by `vent_rate = 12.0` (air squares lost per beat per breach, so pressure falls by `vent_rate / zone size`) and new `vent_reach = 5` (venting only pulls entities within 5 path squares of a breach). Guard AI now seals the doors of a venting room and leaves it.
* Why: every door on Repossession starts open, so the whole station (about 180 air squares) was one zone. With the flat drain, one broken window emptied the entire station in two beats and the vacuum then wounded every unit each beat. The pull also dragged units across the whole station.
* Runs compared: 40 games each, random crew against guard AI, seeds 0 to 39, map `repossession`, before and after (ad hoc script before the `simulate` command existed).
* Result before: a window was broken in 30 of 40 games. Of 349 deaths, the largest share traced back to venting or vacuum; both sides were wiped out by decompression, and the crew never won.
* Result after (volume-based drain and pull reach only): guards still died mostly from vacuum (131 of 300 guard deaths), because nobody closed doors and the station slowly emptied.
* Result after adding guard containment: random crew 0 of 40 wins, 3.6 guards killed a game; greedy crew 7 of 10 wins, deaths now spread across shots, grenades, ejection and ignition.
* Decision: keep volume-based venting and guard containment. Watch `window_broken` usage and its win-rate share in batches; venting should be strong when set up, not automatic.
