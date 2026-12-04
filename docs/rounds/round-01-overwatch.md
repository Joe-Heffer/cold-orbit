# Rounds 01 and 02: Overwatch (W1 to W5)

* Date: 2026-12-04
* Panel: `config/panel.toml` (first seed 1000), all cells, held-out map included. Each round about 7 minutes on 4 cores.
* Compared with: `runs/round-00-baseline` (code before the rule; same seeds, so every comparison is paired by game).
* Runs are not committed; rerun with `uv run perihelion playtest --out runs/<name> --compare runs/round-00-baseline`.

## Why

The first human playtest of the browser build: the player could not hit guards and could not tell why. Under S2 a guard that moves on the beat dodges a shot aimed at its square, and guards patrol. Overwatch covers a line for one beat and fires at the first enemy that walks into it, so a moving guard can be stopped; still units do not trigger it, so plain shots keep their place.

## Round 01: rule plus naive bot candidates

Bots were offered up to four overwatch lanes per unit (next to known guards, across doorways).

| Measure (tuning maps, mean of cells) | Baseline | Round 01 |
|---|---|---|
| Crew win rate | 42.4% | 34.6% |
| Crew dead a game | 2.94 | 3.23 |
| Timeouts | 13.8% | 9.9% |

Significant paired drops (interval excludes zero): Relay `greedy` −20, `greedy:cautious` −20, `greedy:saboteur` −25, `lookahead` −22.

Cause, from the replays: bots planned overwatch often and it rarely fired.

| Cell | Overwatch planned | Fired | Plain shots planned | Hit |
|---|---|---|---|---|
| relay-greedy | 105 | 8 (8%) | 378 | 78% |
| repossession-greedy | 99 | 9 (9%) | 491 | 68% |
| cold-storage-greedy | 131 | 16 (12%) | 382 | 73% |

The greedy evaluator samples hidden guards with no memory (`belief.determinise` gives them empty knowledge), so in its sampled worlds guards keep patrolling into covered lanes. Real guards that have spotted the crew stop and shoot. The bots overrated overwatch and spent actions on it that used to be shots. This is a bot limitation, not evidence about the rule for people.

## Round 02: bots offer overwatch only when no guard in sight can be shot directly

One change from round 01: `ai/options.py` drops overwatch candidates for a unit that has a clear shot at a visible guard.

| Measure (tuning maps) | Baseline | Round 02 |
|---|---|---|
| Crew win rate | 42.4% | 42.0% |
| Turns | 12.1 | 12.0 |
| Timeouts | 13.8% | 12.4% |
| Confusion a game | 4.30 | 4.22 |
| Crew dead a game | 2.94 | 2.97 |

Held-out map (Salvage): 24.3% → 25.7%.

Only significant cell change: `repossession-novice` 25% → 10% (−15, interval −30 to −2). Novice planners see few candidates, and overwatch lanes take some of those places. Overwatch fired on 8 to 17% of planned uses by greedy bots, 0% for `lookahead` on Relay. No trick-dominance finding names overwatch in either round.

## Verdict

Keep the rule (`overwatch = true`). It does not change the bots' win rates once they stop overrating it, it is never a dominant trick, and its purpose is human legibility, which bots cannot measure. Open: guards do not use overwatch yet; novice play on Repossession dropped; whether humans find crossing sight lines too punishing needs human playtests.
