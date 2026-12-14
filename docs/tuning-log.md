# Tuning log

Each entry records a config or rule change, why it was made, and what the numbers did. Rules that look unfun or exploitable are logged here with evidence before anything is changed.

Template:

```
## YYYY-MM-DD: short title

* Change: file and parameter, old → new (or “observation only”)
* Why:
* Runs compared: runs/<before> vs runs/<after> (games, crew policy, guard policy, seed)
* Result: win rate, mean turns, usage and chain shifts
* Feedback: issue numbers that prompted it, if any (docs/feedback-loop.md)
* Decision:
```

## 2026-12-14: defence missions when the enemy boards the player's ship (O8, O9, E7)

* Change: new rules O8 (defence: the crew hold the helm, boarders win by working it) and O9 (boarders run for the helm and open doors on the way); `config/default.toml` `defend_turns = 12` (new); new campaign map `maps/kittiwake.toml`; `board_defend = true` on four boarding outcomes in `config/campaign/battle.toml` and `encounters.toml`. Scenario tests in `tests/test_defence.py`.
* Why: being boarded played exactly like boarding someone else (an attack on the derelict map), which did not match the encounter text and gave the player no defensive missions.
* Runs compared: no panel comparison. Defence only applies on `kittiwake`, which is not in the tuning panel, and every change is behind the `defend` flag, so panel maps play as before. Spot check on `kittiwake` with `env = {"defend": true}`, seeds 0 to 9 (greedy crew) and 0 to 19 (random crew).
* Result: greedy crew v `ai`: 10/10 crew wins (9 boarders repelled, 1 held to the clock), mean 4.6 turns. Random crew v `ai`: 11/20 crew wins, 6 helm taken, 3 crew eliminated, mean 10.5 turns. Boarders do reach and take the helm when the crew do not stop them. `campaign-sim --campaigns 12 --seed 1` (greedy): campaign win rate 8% before and after; 8 defence missions came up, all won (4 to 13 turns, 2 crew deaths in all).
* Decision: kept as a first version. The greedy crew finds defence easy (four crew on a short front against four boarders); next round, measure in `campaign-sim` and with human play before touching `defend_turns`, the boarders' numbers or the map.

## 2026-12-13: measuring dodged shots under simultaneous resolution (S2, W1 to W5)

* Change: observation and tooling only, no rule changed. `analysis/metrics.py` `dodged_shots` counts plain and banked shots aimed at a square that an enemy of the shooter walked off in the same beat, split by shooter side, with overwatch shots fired and hit alongside. `round.md` gives a dodge line in the panel-wide measures. Scenario test in `tests/test_tactical_combat.py`.
* Why: design question whether simultaneous plans make shooting unfair, since a unit can aim at an enemy that then moves away. S2 makes this deliberate (prediction is the skill) and overwatch (W1 to W5) and telegraphs (I8) are the answer to movers, but nothing measured how often shots were wasted this way.
* Runs compared: `runs/scratch` only (`playtest --quick 0.25 --no-heldout --no-replays`, default rules, default seeds). No baseline, since nothing changed.
* Result: 15% of 7,503 shots and banked shots were dodged. Almost all were by guard shooters (1,116) rather than crew (35). Overwatch fired 642 times and hit 58% of the time.
* Decision: no rule change. Dodges fall almost entirely on the guard bots, which fire at squares crew are about to leave; the crew bots rarely waste shots this way, so simultaneous resolution is not costing the crew side. Next: check the same line in a full panel and in human playtests (players may dodge less than bots, or more), and consider whether guard AI should prefer overwatch against crew it expects to move.

## 2026-12-12: upgrade prices for the belt, Jupiter and Saturn (follow-up 3 to R1 to R6)

* Change: `config/campaign/rules.toml`: Whipple shield 500 → 400, Rad shielding Mk I 850 → 600, Fission reactor Mk I 1,300 → 1,000, Drop tanks Mk I 700 → 600. Strain rates unchanged. `campaign-sim` now records the first dock in each region (measurement only, previous commit).
* Why: follow-up 3. The target is that the bots work outward in order, first docking in the belt, then at Jupiter, then at Saturn, each time with the upgrade that region asks for fitted. Regions: belt Ceres Hollow, Vesta Drift Market and Long Patience; Jupiter Ganymede Relay and Callisto Ice Works; Saturn Titan Port and Drill 9. “Covered” means an upgrade that eases that region's strain (debris, radiation, cold) was fitted at the first dock.
* Baseline (`campaign-sim --campaigns 60 --seed 1 --crew greedy`, the 60-fuel tank from the previous entry): order is already right, 94 to 100% of campaigns that docked in two regions did so belt, then Jupiter, then Saturn, because the arc sends the ship to Ceres by day 33. What is missing is cover: at the first Jupiter dock 0 to 48% of campaigns had radiation shielding, at the first Saturn dock 0 to 27% a reactor.
* Runs compared (first dock reached / median day / covered at first dock, in 60 campaigns; strandings, bankruptcies and whole-crew wipes in the same 60):

  | Variant | Bot | Jupiter | Saturn | Upgrades fitted | Stranded / bankrupt / dead |
  | --- | --- | --- | --- | --- | --- |
  | Baseline | mercenary | 75% / 110 / 22% | 25% / 193 / 27% | 0.73 | 18 / 7 / 34 |
  | Prices (kept) | mercenary | 73% / 109 / 30% | 27% / 189 / 38% | 0.92 | 18 / 8 / 32 |
  | Baseline | trader | 67% / 108 / 13% | 27% / 199 / 13% | 0.55 | 18 / 3 / 35 |
  | Prices (kept) | trader | 67% / 108 / 28% | 27% / 234 / 25% | 0.77 | 18 / 3 / 36 |
  | Baseline | prospector | 55% / 107 / 49% | 30% / 108 / 0% | 1.07 | 13 / 3 / 40 |
  | Prices (kept) | prospector | 53% / 109 / 47% | 35% / 114 / 5% | 1.18 | 13 / 4 / 39 |
  | Baseline | cautious | 98% / 123 / 0% | 42% / 243 / 0% | 0.02 | 35 / 19 / 6 |
  | Prices (kept) | cautious | 98% / 123 / 0% | 42% / 242 / 0% | 0.23 | 37 / 17 / 6 |

  Order stays at 94 to 100% (prospector 86% either way). The cautious bot never buys cover (`reserve` 600 and it only fits what it needs for a goal), so it goes everywhere bare and the prices do not reach it.
* Damage rates tried and not kept (mercenary and prospector only, strain rates changed on top of the 60 tank):

  | Variant | Mercenary Jupiter covered | Mercenary Saturn reached / covered | Stranded / bankrupt (mercenary) |
  | --- | --- | --- | --- |
  | Baseline | 22% | 25% / 27% | 18 / 7 |
  | Radiation 4 → 8 a day | 24% | 18% / 9% | 14 / 8 |
  | Plus outer cold from 6 AU instead of 4, with 1 hull a day | 27% | 18% / 9% | 9 / 10 |
  | Radiation 16, outer cold from 6 AU with 2 hull a day | 32% | 15% / 0% | 13 / 13 |
  | The same plus the four price cuts | 42% | 18% / 9% | 12 / 15 |
  | The same with outer cold at 3 or 4 hull a day | 40% | 2% / 100% | 5 / 15 |

  * Damage rates alone barely move coverage: a bot flies any leg whose strain leaves 20 hull (`_safe`), repairs afterwards, and so does not fit cover before it must.
  * At 3 hull a day or more, outer cold fails `_safe` for every uncovered leg, so Saturn is gated: 2% of mercenaries get there, all covered, and prospectors none. Strandings fall (18 → 5), but a bot with no leg it will fly waits and pays wages, and bankruptcies double (7 → 15), the same loop as the first entry today.
  * At 2 hull a day (and under) it does not gate at all.
  * So the rates cannot make the bots plan the order; a bot that buys the cover for its next region before it leaves (round 1's arrival check, plus a tank and reactor plan) would. Kept values for strains unchanged.
* Decision: keep the four price cuts, numbers provisional. The gains in cover (mercenary +8 and +11 points, trader +15 and +12) are within the noise of 60 campaigns (about ±11 points) taken singly, but the direction is the same for every bot that buys upgrades and nothing got worse. The target of cover at the first dock in each region is not met (best 38% against the hoped 50% or more), so the round is not closed. Next, one change at a time: a bot that fits the cover for the region it is heading to before it departs; a cheaper reactor or an earlier shipyard that sells one (Vesta already does); then revisit the strain rates, with the bots able to plan for them.

## 2026-12-12: the starting tank is 60, so range limits reach (follow-up 2 to R1 to R6)

* Change: `config/campaign/rules.toml`: `fuel_max` 120 → 60 (T4) and `start_fuel` 80 → 60 (it was capped by the tank, so the ship starts full as it would have at 80 with a 60 tank). Tests that refuelled at the start now drain the tank first (`tests/test_campaign.py`, `tests/test_battle.py`). `docs/campaign-rules.md`, “Reach”, says what the tank means.
* Why: follow-up 2 of the R1 to R6 entry. The strains made damage the limit on how far a ship can go, but a full tank of 120 reached every station at the start, so fuel did not limit reach.
* Runs compared: `campaign-sim --campaigns 60 --seed 1 --crew greedy --jobs 4`, main before (`runs/r1-base`, `runs/r2-base-cautious`, `runs/r2-base-prospector`) against this change (`runs/r2-after-*`), bots `mercenary`, `cautious` and `prospector`.
* Result (60 campaigns each; reach is the furthest distance from the Sun in AU, counts are campaigns reaching it):

  | Bot | Stranded | Bankrupt | Whole crew dead | Median reach | Reached 5 AU | Reached 9 AU | Arc stage mean | Median days |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | Mercenary | 8 → 18 | 4 → 7 | 44 → 34 | 5.3 → 5.3 | 51 → 50 | 22 → 15 | 1.62 → 1.45 | 218 → 219 |
  | Cautious | 32 → 35 | 19 → 19 | 7 → 6 | 9.0 → 5.3 | 60 → 59 | 34 → 21 | 1.87 → 1.88 | 252 → 258 |
  | Prospector | 4 → 13 | 5 → 3 | 47 → 40 | 5.2 → 5.3 | 41 → 43 | 19 → 20 | 1.20 → 1.23 | 180 → 174 |

  * Range now limits reach: reaching 9 AU falls by about a third for the mercenary (22 → 15) and the cautious bot (34 → 21), and the cautious bot's median reach drops from 9.0 to 5.3 AU. The prospector is unchanged, because its orbit visits are near the belt anyway.
  * Strandings rise for every bot except the cautious one, which was already stranded in over half of its campaigns (Titan Port 26 → 18, more spread out now). The mercenary doubles (8 → 18, Long Patience 1 → 7) and the prospector more than triples (4 → 13). The bots do not plan fuel stops beyond hopping to the nearest station that sells it, so this is partly the bot, and partly that legs now fit the tank with little to spare. The mercenary's wipes fall 44 → 34 because it dies earlier of a different cause.
  * Arc stage and campaign length are within the noise of 60 campaigns (about ±11 points on a rate).
* Decision: keep, numbers provisional. It does what the round was for, and the strandings are the cost the next round (strain rates and upgrade prices) and a bot that buys tanks have to bring down. Round 3 should measure the bots again with this tank; the mercenary and prospector do not buy Drop tanks at all (`_cover` fits only strain upgrades), which is the next bot change to try.

## 2026-12-12: why the mercenary bot is stranded (follow-up 1 to R1 to R6)

* Change: observation, then a bot-only patch that was reverted. No rule changed. The patch made `_safe` in `campaign/bots.py` also require that a leg leaves the bot able to move on: credits of at least 150 after the wages due on the way, or at least 30 fuel after the leg and its strain, and 30 fuel at a station that sells none. It needed a `wage_days` field in the static info.
* Why: the R1 to R6 entry showed mercenary strandings rising from 1 to 12, mostly at Drill 9 and the Long Patience, which sell no repairs. The suspicion was that the bot overspends on repairs and upgrades.
* Runs compared: `campaign-sim --campaigns 60 --seed 1 --bot mercenary --crew greedy --jobs 4` on the same seeds, current main (`runs/r1-base`) against three variants.
* What the traces show (seeds 2, 12, 16, 38, 42, 45, 52, 59, the stranded ones in `runs/r1-base`):
  * Seven of the eight strandings are at Drill 9, which sells fuel only. The bot leaves Ganymede, Callisto or Tycho with a full tank and 0 to 1,300 cr, and the leg to Saturn takes 40 to 120 days. Wages are 25 cr per crew member every 10 days (100 cr for four), so a 100-day leg costs about 1,000 cr, and the outer cold (1 fuel a day beyond 4 AU) takes 20 to 60 of the 120 fuel on top of the leg's own cost. The bot arrives with 0 fuel and credits between −75 and −535, and cannot buy fuel.
  * The eighth (seed 12) arrived at Long Patience, which sells no fuel at all, with 8 fuel and 1,265 cr.
  * Repairs and upgrades are a minor part of it: seven of the eight bought one upgrade or none, and the repairs are full refits just before leaving a station that can do them, which is sensible for a stop that cannot. Seeds 16 and 59 did leave Tycho with 44 and 0 cr after a repair and a refill. The bot's departure test (`affordable`) counts the leg's own fuel only, not wages or strain.
* Result (60 campaigns, seed 1):

  | Variant | Stranded | Bankrupt | Whole crew dead | Out of time | Wins | Mean arc stage |
  | --- | --- | --- | --- | --- | --- | --- |
  | Main | 8 (7 Drill 9) | 4 | 44 | 2 | 2 | 1.62 |
  | Reserve 300 → 1,200 cr for every purchase | 6 (2 Drill 9) | 1 | 51 | 1 | 0 | 1.50 |
  | Arrival check only | 0 | 9 | 49 | 2 | 0 | 1.52 |
  | Arrival check, flying the best leg when none passes | 6 (2 Drill 9) | 3 | 49 | 2 | 0 | 1.53 |

  Every variant moves Drill 9 strandings from 7 to 0 to 2, but the bot ends up stranded or bankrupt somewhere else instead (Gateway Ring, Caloris, Phobos, Ceres Hollow, or waiting in debt at a station while wages ran). The strict arrival check turned 8 strandings into 5 more bankruptcies, because a bot with no leg it will fly waits and pays wages. Wins and wipes move by amounts inside the noise of 60 campaigns (about ±11 points).
* Decision: revert the bot patch, keep the finding. The mercenary is not overspending; it is broke because a leg to Saturn costs about 1,000 cr in wages and half the tank in cold, which is a property of the rules and the distances. A bot that spends less does not reach Saturn; one that never goes is not playing the game. Rounds 2 (starting fuel) and 3 (strain rates and upgrade prices) change the cost of that leg, and the mercenary should be measured against them again. Open question for round 3: whether wages of 25 cr every 10 days should pause or halve in flight (a rule, not tried).

## 2026-12-11: Reach, strains and the upgrade ladder (campaign R1 to R6)

* Change: new rules R1 to R6 (`[strains.*]` in `config/campaign/rules.toml`; upgrades gain `traits` and `requires`; new upgrades `tanks2`, `tanks3`, `drive2`, `whipple`, `sunshade`, `shielding2`, `reactor`, `reactor2`; `shielding` also halves radiation; Callisto and Titan get shipyards). Starting strains: solar heat inside 0.45 AU (3 hull a day), belt debris 2.1 to 3.3 AU (1 hull), Jovian radiation within 0.6 AU of Jupiter (4 hull), outer cold beyond 4 AU (1 fuel), deep cold and cosmic rays beyond 15 AU (2 fuel, 2 hull). Campaign bots avoid legs the strain would not let them survive and fit upgrades that cover strains on the way to their next goal; the prospector skips leads in uncovered hull strain and leaves such an orbit when the hull is low. `campaign-sim` records `strain_hull`, `strain_fuel`, `spent_upgrade` and `reach_au` (furthest distance from the Sun) per campaign.
* Why: the whole system was open from day 0 at no extra cost, so there was no sense of working outward from Earth and Luna. The design (soft limits, upgrades as the key) is in `docs/campaign-rules.md`, “Reach (R)”.
* Runs compared: `campaign-sim --campaigns 60` on fixed seeds, `main` (`8055451`, with the `reach_au` counter added for measurement only) vs this branch, for the mercenary and prospector bots.
* Result: mercenary: arc stage mean `1.77 → 1.50`, median days `293 → 227`, final credits median `1330 → 460`, strain `123` hull and `29` fuel a campaign, `0.65` upgrades fitted (was `0`), stranded losses `1 → 12`, one hull worn out by belt debris, median furthest reach `5.4 → 5.3` AU. Prospector: arc stage mean `1.05 → 1.27`, median furthest reach `9.1 → 5.2` AU, strain `93` hull and `47` fuel, no campaign lost to strain (before the bot fix, 12 of 60 were, 10 of them beyond 15 AU). Crew deaths still end most campaigns either way. Before the zone was cut from 0.6 to 0.45 AU, the day-0 course from Luna to the first story job at Ceres cost 37 hull to solar heat; at 0.45 AU it costs 28 (solar heat and debris).
* Decision: keep as the starting point. Follow-up rounds, one change each: (1) the mercenary’s extra strandings, mostly at Drill 9 and the Long Patience, which sell no repairs: probably the bot spending on repairs and upgrades it cannot afford, so check the bot before the rule; (2) cut the base `fuel_max` (120 → 60) so that range limits the reach as well as strain; (3) strain rates and upgrade prices against the target that first docks in the belt, at Jupiter and at Saturn come in that order.

## 2026-12-11: campaign bots choose ship engagements (issue 93)

* Change: bot policy and view only, no rule changed. `CampaignBot.choose()` scores a choice that starts an engagement from the visible enemy profile and its own ship (`ENGAGE_*` constants in `campaign/bots.py`). The encounter view gained `engagement` (enemy hull, helm, guns, start range, preferred bands) on such choices, and the ship view gained `ratings` (B5 station ratings). The web UI ignores both. Test in `tests/test_battle.py`.
* Why: `mercenary` always took the boarding choice, so it fought almost no ship engagements and the B5 veteran station bonus was barely exercised (previous entry, C9).
* Runs compared: `runs/before-<bot>` (origin/main code) vs `runs/after-<bot>`, `campaign-sim --campaigns 60 --seed 1 --crew greedy --jobs 2`, all four bots.
* Result (win rate, campaigns lost with the whole crew dead, median final credits, engagements per campaign, engagement endings win/escape/board/standoff):

| Bot | Wins before → after | Wipes before → after | Credits before → after | Engagements before → after | Endings after (w/e/b/s) |
| --- | --- | --- | --- | --- | --- |
| mercenary | 0% → 5% | 49 → 45 | 1500 → 1160 | 0.02 → 1.92 | 2/4/90/5% |
| trader | 5% → 1.7% | 43 → 46 | 608 → 720 | 1.15 → 1.63 | 28/2/27/44% |
| cautious | 28% → 27% | 13 → 12 | 108 → -24 | 1.13 → 0.93 | 9/14/25/50% |
| prospector | 1.7% → 1.7% | 50 → 46 | 371 → 313 | 0.73 → 0.97 | 14/2/43/41% |

  Every bot now fights and sees all four endings. Differences in wins are within the noise of 60 campaigns (3 wins is 5%). Mercenaries close to board (`fight()` unchanged), so 90% of their engagements end in boarding and few in a win or standoff.
* Feedback: issue 93.
* Decision: keep. Next: the mercenary ending spread is thin (`fight()` always closes); a less eager close could give it more standoffs and wins if B5 veteran bonuses need more exercise.

## 2026-12-11: heavy engagement hits wound crew at the station they strike (B13 trial, issue #89)

* Change: `[battle]` gained `wound_damage = 11` and `wound_chance = 0.5` (`config/campaign/rules.toml`, `Battle` in `src/cold_orbit/campaign/config.py`). In `battle.py`, an enemy hit of at least 11 hull (close or medium range, unbraced) rolled a seeded chance, then a seeded station, and wounded the fit crew member manning it (event `crew_wounded` with `station`, caused by the shot). Reverted, see Decision.
* Why: engagements wounded nobody, and a wound at a station would make the B5 veteran station bonus matter.
* Runs compared: `campaign-sim --campaigns 60 --seed 1 --jobs 2`, main (`runs/B`, `runs/F`) vs the change (`runs/G`), bots `cautious` and `mercenary`.
* Result:
  * Cautious: wins 17 → 18, whole-crew wipes 13 → 15, wounds 1.65 → 2.00 and deaths 1.70 → 1.90 a campaign, median credits 108 → 197. The win change is inside the noise of 60 campaigns (about ±11 points).
  * Mercenary: 0 wins either way, wounds 3.00 → 2.93, deaths 6.42 → 6.38; it fights 0.02 engagements a campaign, so it cannot exercise the rule.
  * Only the cautious bot fights, so the rule is measured on 68 engagements.
* Decision: revert. No gain in wins, slightly more deaths and wipes, and no batch bot that fights enough to show the veteran station bonus mattering. The code commit is reverted and this entry kept. Revisit once `CampaignBot.choose()` picks engagements deliberately (issue #93), so the rule can be measured on more fights.

## 2026-12-11: what lifted the cautious bot after ship engagements (issue #89)

* Change: observation only, no rule changed. Temporary local patches (not committed): `CampaignBot.choose()` scored the raiders' “Open fire” and the gunship's “Fight” either by their old check chance (0.5 / 0.3, plus 0.2 / 0.15 with a fit gunner) or as unchecked choices, and `config/campaign/encounters.toml` either kept the battles or had the two old checks put back.
* Why: the ship engagements entry (2026-12-07) credited the cautious bot's 7 → 20 wins to two tangled causes: the bot now picks the fight, and engagements wound no crew. `git show efc190e` shows `choose()` itself was not edited; the scoring changed because the choices lost their `check`. With no chance, `choose()` gives an unchecked choice 0.5, where the old check scored `chance - 0.3` (0.2 and 0.0 for the cautious bot, against 0.5 for the other choices), so the old bot almost never fought.
* Runs compared: `campaign-sim --campaigns 60 --seed 1 --bot cautious --jobs 2`, a 2 x 2 on current main (`runs/B`, `C`, `D`, `E`), plus fb684c0 itself as a control. “Old checks” puts the two old checks back in place of the battles; “new scoring” treats those choices as unchecked.

| Cell | Wins | Whole-crew wipes | Bankrupt | Stranded | Wounds / campaign | Deaths / campaign | Median credits |
|---|---|---|---|---|---|---|---|
| fb684c0 (control) | 7 | 3 | 18 | 32 | 1.63 | 1.00 | -581 |
| old scoring, old checks (main code) | 8 | 14 | 9 | 29 | 1.48 | 1.57 | -121 |
| old scoring, battles | 10 | 14 | 11 | 25 | 1.45 | 1.72 | -101 |
| new scoring, old checks | 19 | 14 | 7 | 20 | 1.87 | 1.70 | 126 |
| new scoring, battles (main) | 17 | 13 | 9 | 21 | 1.65 | 1.70 | 108 |

* Result:
  * The control reproduces the 7 wins. Main now gives 17, not the 20 logged on 2026-12-07, because later commits (veterans, C9, and others) moved the baseline: the same checks on main code give 8.
  * Choice scoring: +11 wins with the old checks (8 → 19) and +7 with battles (10 → 17), about +9 on average. It is nearly the whole gain.
  * Battle rules instead of checks (and so no crew wounds): +2 wins with the old scoring (8 → 10) and -2 with the new (19 → 17), about 0 on average. Engagements are not an easier fight than the old checks. Wounds per campaign did not drop (1.65 against 1.87 with the checks and the same scoring, 1.45 against 1.48 with the old scoring), so “engagements wound nobody” is not what lifts the bot: it fought 1.13 engagements per campaign, and the wound counts are dominated by tactical missions.
  * The two causes interact weakly: the scoring gain is the same size with or without battles to within the noise of 60 campaigns (the interval on a 60-campaign win rate is about ±11 points, so the ±2 differences are not distinguishable from zero).
  * Whole-crew wipes rose from 3 to 13 or 14 in every cell on main code, with or without battles, so that change comes from commits between fb684c0 and main, not from this feature. Not investigated here.
* Decision: the gain is a scoring artefact of the bot, not a battle-rule effect, so no rule changes. `choose()` is left alone (issue #93 owns it). Next: station wounds from heavy hits (next entry), and look at what moved the wipes between fb684c0 and main.

## 2026-12-11: guards notice an emptied cache (I9)

* Change: new rule I9 in `docs/resolution-rules.md` (O6 reworded). A side that sees a salvage cache emptied by a unit of the other side gets a suspicion marker on the cache's aligned `cache_alert_cell` block, as for a heard noise, laid again until it has been in `cache_alert_turns` plannings, and a `cache_noticed` event with `caused_by` the `loot_taken` event. New `Rules` / `config/default.toml` keys: `cache_alert = true`, `cache_alert_cell = 3`, `cache_alert_turns = 2`. Read from the loot state and sight only (side-swap test in `tests/test_properties.py`); scenario tests in `tests/test_side_jobs.py`. `cache_noticed` is private to the noticing side in playback, like `heard`, and is not in `COMBO_KINDS`: it is a guard-side consequence, not something the crew chooses, and `loot_taken` (also outside `COMBO_KINDS`) is what starts it. Batch metrics gain `caches_noticed`.
* Why: issue #91, from the side-jobs entry (“make guards react to an empty cache”): guards never reacted to a cache being gone.
* Runs compared, all `--quick 0.5` where it applies, `--jobs 2`, baseline from `origin/main` (ce7d631) and after from this branch, same seeds:
  * `playtest --quick 0.5 --no-heldout --no-replays`: `runs/pt-before` vs `runs/pt-after --compare runs/pt-before` (28 cells, 20 to 30 games each, first seed 1000).
  * `simulate --crew greedy:looter --games 60 --seed 1000 --no-replays --no-measure` on Repossession, Cold Storage and Relay, before and after.
  * `campaign-sim --campaigns 20 --bot mercenary --crew greedy:looter --seed 0`, before and after.
  * Probe, not kept: Cold Storage looter run again with `cache_alert_turns = 4`.
* Result:
  * Panel: every cell identical, game by game (mean win rate 0.745 → 0.745, turns 11.90 → 11.90, 97 findings at total rank 20.41 in both). No panel player takes a cache, so I9 cannot fire there. `verdict.md`: INCONCLUSIVE (no target, nothing moved, no regression).
  * Looter crew, win rate before → after: Repossession 68.3% → 68.3%, Cold Storage 51.7% → 51.7%, Relay 58.3% → 58.3%. Caches taken / carried out per game unchanged (0.67 / 0.55, 0.50 / 0.35, 0.30 / 0.23). Not one of the 180 games changed its outcome or length.
  * Caches noticed per game: Cold Storage 0.27, Repossession and Relay 0. On Cold Storage, all 16 notices came in the same beat as the take, by the store-room guard (15 by `g5`), who also heard the take's `cache` noise (O3, radius 6). The suspicion marker lands in the same block as the heard-noise marker, so it adds no new clue. With `cache_alert_turns = 4` the 60 games were still identical.
  * Campaign (20 campaigns, 116 missions): side-job income 1,042.5 → 1,042.5 credits a campaign, final credits 1,340 → 1,340, mission win rate 54.3% in both, 0.34 caches a mission in both.
* Feedback: issue #91.
* Decision: keep, as a rule with no measured effect at default strength. It changes nothing on the panel maps, and it only matters when the take goes unheard: behind a closed door (as in the scenario test), through vacuum, or a guard who comes by later. It also puts the guards' reaction into the event log for chains and replays. The premise “taking a cache is silent” was wrong for guards in earshot: O3's `cache` noise already draws them, and on Cold Storage the guard who sees the take also hears it. To make greed costlier, change the noise or where the guards stand, not I9's strength: a 4-turn suspicion still changed nothing.
* Watch: a map whose caches can be reached out of earshot but in sight of a patrol (for example behind a door that the patrol opens) would test I9. Human players may take caches out of earshot more often than `greedy:looter` does.

## 2026-12-11: crew bots flash a room before storming it (#87)

* Change: `ai/options.py` adds `flash_options` (using `aimed_throw` / `throw_origin`, Y5, and `flash_area`, aiming at a known or recently seen enemy or an adjacent square when a direct throw stops on a corner, and skipping throws that would stun an ally or the thrower's own lean square). `ai/crew_greedy.py` adds `storm_candidates` (flash on beat 1, then move in or continue the unit's plan on later beats). `ai/evaluate.py` scores `STUNNED` events (`guard_stunned = 2.0`, `crew_stunned = -3.0`) so beat-1 stuns are valued even when they expire before turn end. `analysis/metrics.py` and `analysis/report.py` record `room_entries`, `room_entries_flashed` and `room_entry_flash_rate`.
* Why: flashbangs shipped on 2026-12-07 with zero bot usage, so `flash_beats = 2` and `flash_radius = 2` could not be measured in batch playtests.
* Runs compared: `playtest --quick 0.25 --no-heldout --no-replays` on `main` (`dadc098`, `runs/scratch-flash-before`) vs this branch (`666ac76`, `runs/scratch-flash-after`), 270 planning games across Cold Storage, Relay and Repossession on fixed seeds.
* Result: `leader: flashbang` uses rose `0.00 → 0.45` per game; `49 / 1698` (`2.9%`) crew room entries were flashed beforehand (across all rooms, including empty ones). Crew deaths per game fell `1.785 → 1.659`, guard deaths were flat (`4.115 → 4.104`), and mean crew win rate across tuning cells rose `0.743 → 0.752` (`repossession-greedy` `87% → 100%`, `cold-storage-greedy` `67% → 73%`, `cold-storage-greedy_saboteur` `40% → 60%`). Verdict was `INCONCLUSIVE` on finding rank (`0.53 → 0.57`, no new finding above `0.20`, all safety gates passed, `self_harm` `0.224 → 0.210`).
* Feedback: #87.
* Decision: keep. Storming is not dominant at `flash_beats = 2` (`2.9%` of room entries flashed, `+0.9` pts mean win rate), so no follow-up `flash_beats = 1` round is needed yet.

## 2026-12-11: observation only, waiting on human evidence for a carry penalty (#92)

* Change: observation only, no rule, config or code changed. The per-game `caches_taken` and `caches_out` metrics (`analysis/metrics.py`) and the “Side jobs per game” line in `report.md` already existed, so nothing was added.
* Why: issue #92. Carrying salvage costs nothing today, so the only risk of a cache is the detour. The tuning log suggested a carry penalty if players take caches too freely, but bots find greed unprofitable (see the earlier side-job entry further down this log), so the question is what human players do. Measure before changing anything.
* Runs compared: `runs/issue-92-repossession`, `runs/issue-92-cold-storage` and `runs/issue-92-relay`, each `simulate --map maps/<map>.toml --crew greedy:looter --games 20 --jobs 1 --no-replays --no-measure`, seeds 0 to 19, current code. The issue asked for four tuning maps, but the panel (`config/panel.toml`) has three: Derelict and Hollow Vault are campaign maps and are not in the panel, so they were not run. Salvage was not run.
* Result (per map, then pooled over 60 games):

  | Map | Crew win rate | Games with a cache taken | Caches taken per game | Carried out (share of taken) | Win rate, cache taken | Win rate, none taken |
  |---|---|---|---|---|---|---|
  | Repossession | 75% | 60% | 0.60 | 0.60 (100%) | 58% (n = 12) | 100% (n = 8) |
  | Cold Storage | 55% | 50% | 0.50 | 0.30 (60%) | 70% (n = 10) | 40% (n = 10) |
  | Relay | 30% | 30% | 0.30 | 0.30 (100%) | 17% (n = 6) | 36% (n = 14) |
  | Pooled | 53% | 47% | 0.47 | 0.40 (86%) | 54% (n = 28) | 53% (n = 32) |

  * Looter bots took a cache in about half the games and carried 86% of them out. Cold Storage lost 40% of the caches taken, which matches the store-room guard noted in the side-job entry.
  * Pooled, taking a cache did not change the win rate (54% vs 53%). Per map the samples are 6 to 14 games, so the 95% intervals are about ±20 points and no map-level difference is established.
  * Bots are the most greedy crew (`greedy:looter`), so this measures what a greedy crew does, not what players do.
* Feedback: the side-job question in the feedback form (PR #95, “Did you go for a salvage cache or transmitter? Was it worth the risk?”, `src/cold_orbit/feedback.py`) is where human evidence will come from. Read it with `cold-orbit feedback report`, alongside human playtests.
* Decision: no carry penalty now, and no config switch added. If the human evidence shows players take caches nearly every time and still win, try one change through the normal round: a unit carrying salvage loses 1 move per beat (or makes noise when it moves), with the numbers in `config/default.toml` and `Rules`. That round needs a `docs/resolution-rules.md` update, a scenario test, `playtest --compare` on fixed seeds, and a new entry here recording the kept or reverted result.

## 2026-12-11: measuring door frames as heavy cover (Y4, Y5)

* Change: observation and tooling only, no rule changed. Shot, bank and overwatch events now carry `first` (the first unit reached), `from_doorway` / `at_doorway` (the shooter or that unit stands next to a door frame) and `heavy` (door-frame heavy cover applied). `analysis/metrics.py` `doorway_shots` adds per-game doorway shot and hit counts, and `round.md` gives a doorway line in the panel-wide measures. New baseline config `config/no-doorway-cover.toml` (`doorway_cover = false`). Scenario test in `tests/test_tactical_combat.py`.
* Why: Y4 and Y5 were kept without a `playtest --compare` run (issue #88). The worry was that leaning plus heavy cover would make sitting in a doorway the one trick worth using every game.
* Runs compared: `runs/y4-baseline` (`--config config/no-doorway-cover.toml`) vs `runs/y4-on` (default rules), `playtest --no-heldout --no-replays`, full panel size, same seeds, current code. Y4 was isolated by its switch, not by checking out the commit before it, because S1a and later changes landed after Y4. Y5 has no switch of its own (it shares `lean` with Y1 to Y3), so this round does not separate it.
* Result:
  * Doorways, pooled over 1,096 planning-player games: 57% of about 17,900 shots at a unit were taken from or at a unit in a doorway, in both rounds (from 37%, at 36%). Heavy cover did not draw more play into doorways.
  * Hit rate on doorway shots 70% → 66% (elsewhere 72% in both). Heavy cover applied to 16% of shots, which hit 32% of the time.
  * Panel mean win rate 0.740 → 0.749; turns 11.85 → 11.72; crew dead 1.79 → 1.74; swings 1.15 → 1.13. Two cells moved outside their interval, both upward (`repossession-novice` +10%, `cold-storage-greedy_aggressive` +15%); no cell lost 10% with its interval below zero.
  * Findings 100 → 103, total rank 28.23 → 28.71, with as many findings better as worse (mostly `dragging` and `flat` moving both ways).
  * `verdict.md` said REVERT on two gates: the total rank rise, and a new `timeouts:cold-storage-greedy-ai_alert` at rank 0.22 against a 0.20 limit. That cell went from 6 to 8 timeouts in 40 games.
* Decision: keep Y4 and Y5 at `heavy_cover_penalty = 0.15`, against the automatic verdict. The two failed gates are within run-to-run noise (2 games in one cell, and a rank sum where findings moved both ways), and the measure the change was suspected of breaking, the share of shots taken in doorways, did not move. No rule change was tried, since doorway camping does not dominate.
* Watch: 57% of shots already involve a doorway with or without heavy cover, so the maps funnel fights through doors. Splitting the doorway share by side (crew or guards) and checking whether human players camp doorways more than bots would settle what this round cannot. Y5 still needs its own switch to be measured.

## 2026-12-11: fun checks: stuck, ambush, snowball, exploit and role checks, confidence gating, verdict decision

* Change: observation and tooling only, no rule changed. `analysis/experience.py` records deaths with no earlier wound, deaths from unseen guards, first blood, idle crew turns, units returning to the square they held two turns earlier, and per-member events and contributions. `analysis/checks.py` adds `stuck`, `ambush`, `snowball`, `exploits` and `roles` checks, requires the Wilson 90% bound (not the point estimate) to pass a rate threshold, scales rank by a confidence from the game count, and requires every `COMBO_KINDS` entry to be judged or exempt. `playtest` writes `next.md`, and `verdict.md` ends in KEEP, REVERT or INCONCLUSIVE (`[verdict]` in `config/checks.toml`).
* Why: the checks were noisy at 10 to 20 games (a loop could chase noise), missed stuck units and unseen deaths, never judged a crew member's usefulness, and `verdict.md` gave no decision.
* Runs compared: `playtest --no-heldout --no-replays` (full panel size, tuning maps) with the new code, `runs/fun-after`; the quick baseline `runs/fun-before` re-checked with `--check-only` to confirm rounds from before the new columns still load.
* Result: 103 findings. The new checks fired 3 times: oscillation for `greedy:rusher` on Cold Storage (2.5 a game) and `greedy:saboteur` on Repossession (1.7), and long quiet runs for `novice` on Cold Storage (37% of games). On `greedy` cells oscillation is 0.1 to 0.5 a game, blindsided deaths are 1 to 2 of 68 to 125, contribution is spread over all four roles and first blood does not decide the game, so the first-guess thresholds were kept. Comparing a round against itself gives INCONCLUSIVE.
* Finding to act on: `advance` (walk to the goal) wins 100% on Relay and Repossession and `novice` wins 87 to 93%, so planning adds nothing there (`skill-gap:Relay:ai`, `too-easy:*`). Not acted on in this round.
* Dropped: a comeback check. Win-chance traces are estimated from the same games, so trailing games rarely winning is true by construction.
* Decision: keep. Next: use `next.md` for the skill-gap finding on Relay and Repossession, one rule or map change per round.

## 2026-12-11: veteran crew standing (rule C9)

* Change: new campaign rule C9 in `docs/campaign-rules.md` and `config/campaign/rules.toml`: `veteran_missions = 2`, `veteran_check_bonus = 0.10`, `veteran_station_bonus = 1`. Surviving `veteran_missions` missions promotes a crew member once (`crew_veteran` event); while fit, a veteran adds `veteran_check_bonus` to encounter/delve role checks (E4) and `veteran_station_bonus` to their ship-engagement station rating (B5). Wounding suppresses both bonuses until healed, and a replacement hire (C6) starts at zero missions. Browser UI (`web/js/system.js`, `web/style.css`) displays veteran badges, mission progress and veteran-manned battle stations.
* Why: `CrewMember.missions` was previously tracked and displayed with no mechanical effect, so losing a long-serving crew member only cost replaceable kit or chrome. Rewarding survived missions ties tactical survival directly into ship engagements and in-flight encounters.
* Runs compared: `runs/scratch-camp-base` vs `runs/scratch-camp-vet` (40 campaigns each, `mercenary` bot, `advance` crew policy, seeds 0 to 39, `cold-orbit campaign-sim --campaigns 40 --crew advance --jobs 4`).
* Result: 0.85 veterans promoted per campaign across short (mean 2.48 missions) bot runs. Engineer role checks improved on `beacon` (60% → 100%, n = 5) and `leak` (71% → 100%, n = 7); wounds per campaign fell 0.62 → 0.55, median final credits rose 998.0 → 1052.5, and mission win rate edged up 0.566 → 0.586 (fewer crew arriving wounded from failed flight checks). Campaign win rate stayed 0% because the `advance` tactical bot still wipes on `cold-storage` and `derelict`, and the `mercenary` bot currently prefers boarding over ship engagements (`battles = 0.0`).
* Feedback: none (proactive campaign-layer improvement).
* Decision: keep `veteran_missions = 2`, `veteran_check_bonus = 0.10` and `veteran_station_bonus = 1`. Next: human playtests to check whether two missions feels earned across the four-job arc, and consider teaching `CampaignBot.choose()` to pick ship engagements so B5 veteran station bonuses are exercised in batch runs.

## 2026-12-07: combat fixes from two Hollow Vault human playtests (S1a, Y1, Y5, M8, K4, O7)

* Why: two human games on Hollow Vault (seeds 2137131732 and 1003800793, both guard wins on time) felt awkward. Turn by turn, six causes repeated:
  * A guard could shoot a crew member who could not shoot back: shot lines were one-way Bresenham while sight is symmetric. The leader fired four shots at the suppressor and every one stopped on a wall.
  * In both games the engineer's first shot at the hall broke the dock-wall coolant pipe instead: lean only worked round `#`, not round pipes or windows.
  * A flashbang thrown from round the door jamb, as the hint says, could not cut the wall corner, landed at the leader's feet and stunned all four crew.
  * Permanent ice on the only square leading to the dock door made the crew bounce between (4, 5) and (4, 7) for three turns (every gait slid).
  * A 1-HP guard behind the door-frame wall took nine covered hits over thirteen turns and was only ever pinned, while shooting back every turn.
  * The first story job had 15 turns, the shortest clock of any map. One game lost one turn after the last guard fell.
* Change, one commit and one round each:
  * S1a: a shot takes whichever of the two lines is clear, as sight does (`GameState.fire_line`, used by shots, banks, lanes and the AI).
  * Y1, Y2: shots lean round pipes and windows. A pipe or window beside a unit counts for leaning; aiming at one still breaks it. The plan screen marks blocked shots and shots that break something.
  * Y5, G1: throws lean like shots (built alongside #76, which added the same lean as Y5; merged onto its `throw_origin`, adding decoys and smoke). A lobbed throw lands at the feet of a unit on its aim square. Throws are judged after the same beat's doors. A throw that cannot leave the thrower is kept (`blocked`, `no throw line`).
  * M8: only running slides on ice. Sneaking and crawling cross it. The move preview warns when a run crosses ice.
  * K4: a pin keeps a unit pinned down for the rest of that turn and all of the next, and a covered hit on a pinned-down unit wounds (`Entity.exposed`). The shot preview says "WOUNDS (pinned)".
  * O7: `min_turns` 8 → 18 (Hollow Vault 15 → 18; other maps unchanged at 19 to 20). An environment that sets its own clock is no longer raised to `min_turns`.
* Runs compared: `playtest --quick 0.25 --no-heldout --no-replays`, rounds `runs/r0-baseline` to `runs/r6-min-turns`, each judged against the one before. Plus `simulate --map maps/hollow-vault.toml --crew greedy --games 80` after each change (`runs/hv0` to `runs/hv6`). The held-out map was not run.
* Result (panel mean win rate, then Hollow Vault crew win rate):

  | Round | Panel win rate | Timeouts | Crew dead | Swings | Hollow Vault |
  |---|---|---|---|---|---|
  | r0 baseline | 0.735 | 0.118 | 1.72 | 0.86 | 86% |
  | r1 S1a symmetric fire | 0.754 | 0.131 | 1.82 | 1.09 | 89% |
  | r2 Y1 lean round pipes | 0.763 | 0.115 | 1.82 | 1.06 | 83% |
  | r3 Y5 throws lean | 0.771 | 0.130 | 1.70 | 1.06 | 84% |
  | r4 M8 only runs slide | 0.756 | 0.135 | 1.73 | 1.06 | 100% |
  | r5 K4 pinned-down wounds | 0.733 | 0.124 | 1.87 | 1.37 | 100% |
  | r6 O7 `min_turns` 18 | 0.733 | 0.124 | 1.87 | 1.37 | 100% |

  * No panel cell moved outside its 95% interval in any round.
  * Self-harm fell from 0.268 to 0.206, most of it at the throw change (0.256 → 0.215).
  * K4 made firefights swing more (1.06 → 1.37 lead changes a game). It also kills slightly more crew, because pinned crew can now be wounded too.
  * Hollow Vault: before M8, all 13 bot losses (of 80) were "out of time: not every survivor got back to the dock", the same way the second human game ended. After M8 there were none.
  * O7 changed nothing for bots: they finish Hollow Vault in about 7 turns, and the panel maps already had 19 to 20.
* Feedback: two uploaded replay dumps from the designer's own human playtests.
* Decision: keep all six. The engine changes fix the replayed games:
  * Game 1: the leader's return fire wounds the suppressor on turn 5 and kills it on turn 6, against turn 14 in the real game.
  * Game 2: the pipe survives the engineer's shot, and the guard in cover is wounded through cover while pinned and dies on turn 5, against turn 17.
* Watch:
  * Whether Hollow Vault is now too easy for people. Greedy bots win every game, but they were at 86% before.
  * Whether K4 makes cover feel weak. The open question in `resolution-rules.md` is updated.

## 2026-12-07: per-mission turn limit (O7) and a clearer clock in the browser

* Change: `max_turns` 20 stays as the cap; new `rules.min_turns` 8, `turn_pace` 3.0 and `turn_slack` 10 in `config/default.toml`. The limit is now `ceil(route / turn_pace) + turn_slack` (route: nearest crew to the drill, then to the dock), clamped to `min_turns`..`max_turns`, and `env["turn_limit"]` can override it. The browser shows `Turn n/limit · Dock in/alive · guards` and, from 6 turns left, a warning naming the missing half of O2.
* Why: players ran out of time without seeing the limit approach or knowing which half of O2 was missing. One fixed 20 also suits no map in particular.
* Runs compared: fixed 20 (`min_turns = 20`) vs the new default; `playtest --quick 0.5 --no-heldout`, the 28-cell bot panel on the three tuning maps, same seeds. The held-out map was not run.
* Result: limits are 20 on repossession (route 30), 19 on cold-storage (25) and 19 on relay (26), and 15 on hollow-vault (13, a campaign map, not in the panel). Mean panel win rate 0.750 → 0.741 and mean turns 11.66 → 11.56. No cell changed outside its 95% interval. Largest drops were relay-greedy_saboteur 80% → 70% and relay-greedy_cautious 80% → 75% (timeouts in that cell 0.18 → 0.38). Repossession is unchanged because its limit is still 20.
* Feedback: player report of unexplained out-of-time losses.
* Decision: kept for the first round with deliberately loose settings. Bots finish near 12 turns and plan faster than people, so the margin for a human is the thing to watch. Next: playtest with people, then consider raising `turn_slack` if relay timeouts persist.

## 2026-12-06: suit air buffer (V3), remote console control (D4), mid-room consoles and map low walls

* Change:
  * `config/default.toml` & `src/cold_orbit/config.py`: added `suit_air = 2` (V3: two beats of suit air in vacuum before vacuum harms a unit, emitting `suit_air` events and refilling immediately on return to pressurised air) and `remote_control = true` (D4: engineer can trigger gravity, power and door consoles within line of sight; drill still requires adjacency).
  * `maps/repossession.toml`, `maps/cold-storage.toml`, `maps/relay.toml`, `maps/derelict.toml`: repositioned power and gravity consoles nearer contested mid-rooms (keeping corridors unobstructed) and added low walls (`_`) so crouching, crawling and one-way screening (B5) appear in play.
* Why: in the 1,000-game baseline, gravity was used 0 times and power 6 times, venting lowered win rate (55% vs 74%) because instant every-beat vacuum wounds caught crew as well, and no tuning map had low walls (`_`) for B5 screening.
* Runs compared: 100 games of Repossession (`greedy` crew vs `ai` guards, seeds 0 to 99, `simulate --no-measure`, config hash `da4ac2b91eda`), plus a 20-seed check across Cold Storage, Relay and Derelict, and a 25-seed ablation on Repossession (`main` map + old rules vs old map + new rules).
* Result:
  * Repossession (100 games): crew win 70.0% (95% CI 60.4% to 78.1%), objective reached 89.0%, mean 12.65 turns (wins 10.24), 2.27 crew and 3.31 guards killed a game. Vacuum harm fell to 27 events in 5 of 100 games; `window_broken` helped the crew in 75.0% of uses and `ejected` in 81.8%. 15 distinct winning approaches (entropy 2.98 bits).
  * 25-seed ablation on Repossession: baseline (`main`) 19/25 (76%) vs new rules on old map 20/25 (80%). An earlier draft that placed Repossession’s power panel inside the 2-square corridor created a chokepoint and dropped win rate to 4%–10%; moving it to quarters `(9, 3)` (in line of sight through the corridor door) restored 70% wins.
  * Multi-map 20-seed check: Cold Storage 8/20 (40%, 1 gravity, 6 power, 1 screened), Relay 14/20 (70%, 11 gravity, 5 power, 5 screened), Derelict 13/20 (65%, 2 gravity).
* Decision: keep `suit_air = 2`, `remote_control = true`, and the updated map layouts. Next: run a full `playtest --compare` round and gather human playtest impressions on whether 2 beats of suit air feels fair and whether mid-room remote console plays feel readable.

## 2026-12-06: guard archetypes (patroller, suppressor, breacher) and telegraphed intent (rule I8)

* Change: three guard roles added to `config/default.toml` (`patroller`, `suppressor`, `breacher`; `breacher` carries 1 grenade with ability `grenade`; legacy `guard` role kept as fallback). `GuardSpawn` and `maploader.py` now accept an optional per-guard `role`, assigned across `repossession.toml`, `cold-storage.toml`, `derelict.toml` and `relay.toml` (`salvage.toml` untouched). `GuardAI` dispatches by archetype: Patroller keeps standard aim/cover/patrol tactics; Suppressor sets Overwatch lanes down corridors and approaches (with a Beat 2 follow-up shot when a target is in sight); Breacher rushes aggressively when alerted and flushes covered targets with a grenade when safe. New rule I8 (`rules.telegraph = true` in `docs/resolution-rules.md`): `make_view` accepts `enemy_plan` and exposes `Telegraph` objects for visible enemies' key commitments (Overwatch lanes, aimed shots, rushes and grenade throws), rendered in the browser (`web/js/render.js`, `web/js/main.js`) and terminal (`ui/hotseat.py`).
* Why: every guard previously shared one profile (`abilities = [], grenades = 0`), making encounters feel uniform and over-reliant on accuracy rolls (A1–A8). Distinct archetypes and visible commitment telegraphs turn encounters into readable 3-beat planning puzzles (smoke, bank shot, breach charge, power cut, or flanking).
* Runs compared: 60-game smoke batch, greedy crew against guard AI, seeds 0 to 59, Repossession, `simulate --no-measure` (compared against the 200-game accuracy-on baseline in the 2026-12-05 entry; not a full paired panel round).
* Result: crew win 50.0% (30 of 60, 95% CI 37.7% to 62.3%; baseline was 61.5%); mean 11.25 turns (median 10.5, wins 6.23); objective reached 63.3%; 2.35 crew and 2.83 guards killed per game; 16 crew-eliminated losses, 14 out-of-time losses, 8 losses after objective. Zero invalid guard plans. Note: `greedy` crew bots do not yet read `view.telegraphs` explicitly, so human players should have more counterplay against Suppressors and Breachers than these numbers suggest.
* Decision: keep, provisionally. Next: run a full paired `playtest --compare` round and human playtests to judge whether Suppressor Overwatch lanes and Breacher grenades feel fair and readable.

## 2026-12-05: campaign layer added; baseline with bots, and crew recovery (C7)

* Change: new campaign layer (`docs/campaign-rules.md`, `config/campaign/`), with engine support for starting a mission from a roster (resolution rules C1 to C4). No tactical rule changed. During development, rule C7 (a killed crew member is carried out alive if anyone sent came back, `recover_chance`) and C8 (withdraw) were added because the first runs ended every campaign with the whole crew dead. `recover_chance = 0.6` is a first guess.
* Why: the user asked for the space-travel part of the game. The batch command exists so the campaign can be tuned the same way as missions.
* Runs compared: `cold-orbit campaign-sim --campaigns 60 --crew greedy --jobs 4`, seeds 0 to 59, one run per campaign bot style (`runs/campaign-r00-mercenary`, `-trader`, `-cautious`). Development runs of 24 campaigns (mercenary bot, greedy crew) compared recovery chances.
* Result:

  | | Mercenary | Trader | Cautious |
  | --- | --- | --- | --- |
  | Campaign win | 0% | 0% | 5% (3 of 60) |
  | Lost to “whole crew dead” | 55 | 52 | 41 |
  | Lost to debt or stranding | 5 | 7 | 16 |
  | Mean arc stage reached (of 4) | 0.67 | 0.62 | 1.32 |
  | Missions a campaign (bot win rate) | 3.75 (52%) | 3.87 (52%) | 2.68 (49%) |
  | Crew deaths a campaign | 5.2 | 5.3 | 3.5 |
  | Encounters a leg | 0.58 | 0.69 | 1.00 |
  | Income: contracts, arc, trade, encounters | 56/34/0/10% | 48/20/25/6% | 0/90/0/10% |

  Missions by map (mercenary): Relay 86% won, Derelict 58%, Cold Storage 40%, Repossession 29%; 1.5 to 3.1 crew killed a mission before recovery. Recovery during development (24 campaigns, mercenary): `recover_chance` 0 gave 6.7 deaths a campaign and no wins; 0.6 gave 5.6; 0.8 gave 5.1. None changed the win rate, because about 40% of bot missions end with the whole team dead, and nobody comes back to carry anyone out.
  Fewer guards does not fix it: 24 greedy games per cell with the first 3, 4 or all guards of each map left 1.0 to 1.5 crew dead a game even with 3 guards.
* Decision: keep `recover_chance = 0.6` and withdraw (C8) for people. Do not tune the campaign further on these numbers: the greedy crew bot plays every mission to win, never retreats and never uses Withdraw, so its losses are probably far worse than a careful player's. Next steps: human playtests of the campaign (how many crew does a person lose a mission?), a crew bot that values survival when its team is at risk, then tune `recover_chance`, contract pay and `danger` against those numbers. Cold Storage is the hardest map for the bots (40%) and is the first story job, which may make the opening too steep.

## 2026-12-05: rolls to hit and the Aim action (rules A1 to A8)

* Change: new rules A1 to A8 in `docs/resolution-rules.md`; config switch `rules.accuracy = true` with `aim_base = 0.85`, `aim_short_range = 3`, `aim_falloff = 0.06` (0.43 at 10 squares), `aim_bonus = 0.25`, `overwatch_penalty = 0.15`, `aim_min = 0.1`, `aim_max = 0.95`. New action `Aim` (1 AP). `GameState.seed` drives the rolls; views redact it. Crew planners add Aim-then-Shoot candidates at enemies beyond `aim_short_range`; guard AI aims then fires once at a target beyond that range instead of taking two snap shots. This drops the design brief’s “no randomness” pillar, at the designer’s request.
* Why: designer feedback that every shot seemed to hit. Before this change a shot at a still, visible, uncovered unit in range always wounded; only S2 (moving away) and K4 (cover) prevented it. All numbers are first guesses.
* Runs compared: 200 games each, greedy crew against guard AI, seeds 0 to 199, Repossession, `simulate --no-measure`, accuracy off (same config with `accuracy = false`) vs on. Not a full panel round; run `playtest --compare` before tuning the numbers.
* Result:

  | | Accuracy off | Accuracy on |
  | --- | --- | --- |
  | Crew win | 69.0% | 61.5% |
  | Mean turns | 12.15 | 12.12 |
  | Crew killed a game | 2.42 | 2.60 |
  | Guards killed a game | 3.07 | 2.70 |
  | Crew shots reaching a unit, missed | n/a | 240 of 1,699 (14%), mean chance 0.82 |
  | Guard shots reaching a unit, missed | n/a | 252 of 1,963 (13%), mean chance 0.85 |
  | Aim actions, crew / guards | n/a | 99 / 1,191 |
  | `pipe1` broken | 199 of 200 games | 195 of 200 |
  | Windows or pipes broken by a shot after a miss | 0 | 8 |

  The crew win rate falls by about 7 points (each rate is about ±7 points at 200 games, so this is at the edge of noise). Most shots that reach a unit are short, so the miss rate is modest; guards aim far more often than the crew because their script aims at every distant target.
* Decision: keep, provisionally. Next: a full `playtest --compare` round, then check whether guard aiming is too strong a habit and whether long-range misses (0.43 at 10 squares) feel fair to human players.

## 2026-12-04: whole-station decompression made every broken window lethal

* Change: venting rules V2 and V3 in `docs/resolution-rules.md`; config `air_drain = 0.5` (flat pressure loss per beat for any breached zone) replaced by `vent_rate = 12.0` (air squares lost per beat per breach, so pressure falls by `vent_rate / zone size`) and new `vent_reach = 5` (venting only pulls entities within 5 path squares of a breach). Guard AI now seals the doors of a venting room and leaves it.
* Why: every door on Repossession starts open, so the whole station (about 180 air squares) was one zone. With the flat drain, one broken window emptied the entire station in two beats and the vacuum then wounded every unit each beat. The pull also dragged units across the whole station.
* Runs compared: 40 games each, random crew against guard AI, seeds 0 to 39, map `repossession`, before and after (ad hoc script before the `simulate` command existed).
* Result before: a window was broken in 30 of 40 games. Of 349 deaths, the largest share traced back to venting or vacuum; both sides were wiped out by decompression, and the crew never won.
* Result after (volume-based drain and pull reach only): guards still died mostly from vacuum (131 of 300 guard deaths), because nobody closed doors and the station slowly emptied.
* Result after adding guard containment: random crew 0 of 40 wins, 3.6 guards killed a game; greedy crew 7 of 10 wins, deaths now spread across shots, grenades, ejection and ignition.
* Decision: keep volume-based venting and guard containment. Watch `window_broken` usage and its win-rate share in batches; venting should be strong when set up, not automatic.

## 2026-12-04: baseline, 1,000 games, greedy crew against guard AI

* Change: observation only. Run `runs/baseline-greedy` (config `default`, hash `531ff23c7252`, seeds 0 to 999, 9 minutes on 4 cores). Runs are not committed; rerun with `uv run cold-orbit simulate --games 1000 --out runs/baseline-greedy`.
* Result: crew win 70.0% (95% CI 67.1 to 72.8%); mean 13.3 turns (median 12); objective reached in 89.7%; 2.5 crew and 4.9 guards killed per game. Losses: 162 crew eliminated, 138 out of time (197 losses came after the objective).
* No dominant trick. Grenades help in 55% of wins but win 70.7% when used against 69.2% without, so they are common rather than decisive. Venting (window broken, pulled, ejected) appears in 15% of wins and wins less often when it is involved (55% against 74%): bots break windows that hurt themselves.
* 23 distinct chains, 18 not in the designed list. Most frequent unplanned: `ice_slid > vacuum` (51), `window_broken > vacuum` (27), `ice_slid > thrown > detonated` (11), `ice_slid > bank_shot` (5), `dust_released > window_broken > vent_pulled > ignited` (3).
* Winning approaches: 51 distinct, entropy 3.46 bits (normalised 0.61). The top two are grenades (219 wins) and plain shooting (148).
* Branching: mean 10^12.2 plans per crew turn, max 10^20.6. Predictability lift of the belief model 3.25× over a uniform guess; true square in the top five 22.7% of the time.

Observations to investigate (not yet changed):

* Coolant pipe `pipe1` at (6, 6) is broken in 99% of games, leaving the dock exit icy. Crew slide 5.6 times a game. The cause was misread here as stray shots; see the next entry. It is a deliberate crew opening.
* The ice-dust canister is released by stray fire in 91% of games.
* Gravity (0 uses) and power (6 uses in 1,000 games) are almost never touched. That is a bot limitation (the engineer rarely reaches a console and one-turn lookahead cannot see the payoff), not evidence that the mechanics are weak. Needs human playtests or a deeper search.
* Vacuum harm: 624 vacuum hits; the tricks table shows a 6.5% win rate in games where vacuum helped the crew, which suggests vacuum usually catches the crew as well.
* Out-of-time losses (13.8%) with a 20-turn limit; mean length of wins is 12.2 turns, near the upper end of the 10 to 15 minute target if a human turn takes about a minute.

## 2026-12-04: the dock pipe is a deliberate crew opening, not stray fire

* Change: observation only. The map is unchanged.
* Why: the baseline read the 99% break rate of `pipe1` at (6, 6) as stray shots down the corridor and suggested moving the pipe. Before moving it, the replays were checked for who broke it and where they aimed.
* Runs compared: 200 games each, greedy crew against guard AI, seeds 0 to 199, config `default`. `before` is the current map; the others move `pipe1` to another wall square (map variants were not committed). Breakers were classified from the `pipe_broken` event’s `caused_by` shot: its actor and whether its aim was the pipe’s square.
* Result, current map: `pipe1` broken in 198 of 200 games. 188 breaks were crew shots aimed at the pipe and 10 were stray crew shots; guards never broke it. The engineer fires 164 of them, from the dock, with a median of turn 1. Crew win 71.5%, 6.5 ice slides a game.
* Result, pipe moved:

  | Pipe at | Crew win | Pipe broken | Aimed by crew | Ice slides a game |
  | --- | --- | --- | --- | --- |
  | (6, 6), current | 71.5% | 99.0% | 188 | 6.5 |
  | (7, 5) | 54.5% | 64.0% | 92 | 1.6 |
  | (7, 8) | 46.0% | 72.0% | 141 | 1.7 |
  | (8, 8) | 55.0% | 57.5% | 107 | 1.7 |

  The bot still finds and shoots the pipe wherever it is, and the crew win rate falls by roughly 15 to 25 points (200 games, so each rate is about ±7 points) when the pipe is no longer in sight of the spawn.
* The ice-dust canister observation was checked the same way and holds: 179 of 182 releases are stray guard shots.
* Decision: keep the pipe at (6, 6). Breaking it on turn 1 is a strong, cheap opening (fog and ice cover the extraction route), which is the kind of environment play the game wants, but it is automatic for the bot. Whether a pipe in sight of the spawn makes the opening too obvious for human players is now an open question for playtests.

## 2026-12-04: playtest panel set up; guard friendly fire fixed; new maps adjusted

* Change: guard AI (`ai/guards.py`, `_hold_fire`) drops a planned shot when an ally’s planned square for that beat lies on the shot line. Not a rule change: guards could always see their own side.
* Why: on the new Relay map the walk-to-the-goal player (`advance`) won 20 of 20 games. Replays showed guards shooting each other: four guards fired along one row at a scout and hit two of their own. On Cold Storage the same player also won 20 of 20, because guard shots ignited the ice-dust canister next to the dock door and wounded the guards.
* Map fixes (my maps, before any tuning): Cold Storage canister (7, 7) → (3, 3), Relay canister (17, 7) → (19, 10), out of the main lanes.
* Result, 20 games per cell, `advance` / `greedy` crew win: Repossession 0% / 85% (greedy was 70% in the 1,000-game baseline; guards now waste fewer shots on each other but also fire less), Cold Storage 0% / 60%, Relay 0% / 55%, Salvage (held out) 0% / 35%.
* Decision: keep. All later rounds use the fixed guards, so the old baseline numbers are not comparable with round numbers.

## 2026-12-04: Overwatch action (rules W1 to W5)

* Change: new action `Overwatch(aim)` and config switch `rules.overwatch = true`; rules W1 to W5 in `docs/resolution-rules.md`. Crew bots offer overwatch lanes (`ai/options.py`) only when no guard in sight can be shot directly. Guard AI does not use it.
* Why: the first human playtest of the browser build. The player could not hit patrolling guards (S2: movers dodge) and could not see why. Overwatch fires mid-move at an enemy that walks into the covered line; units standing still do not trigger it.
* Runs compared: `runs/round-00-baseline` vs `runs/round-01-overwatch` (naive bot candidates) vs `runs/round-02-overwatch-bots`, full panel, seeds from 1000, paired. Report: `docs/rounds/round-01-overwatch.md`.
* Result: round 01 crew win rate 42.4% → 34.6% (Relay cells −20 to −25, significant) because bots fired on only 8 to 12% of planned overwatch (plain shots hit 68 to 78%): the evaluator's sampled guards have no memory and patrol into lanes. Round 02 (bot candidate fix only): 42.0%, held-out 24.3% → 25.7%, timeouts 13.8% → 12.4%; only significant change `repossession-novice` −15. No dominant-trick finding for overwatch.
* Decision: keep. Watch novice on Repossession, and whether guards should get overwatch (symmetry) once humans have played with it.

## 2026-12-04: browser client rebuilt (no rule change)

* Change: isometric canvas client (`web/js/`), animated playback, shot and blast previews, planner warnings for friendly fire and crew bumps (M2, M3, M6), first-game tips. `web_api` gains `preview_shot` (with the crew's planned positions), `preview_throw`, `reach` and full event data per beat. Events gain non-rule data: `path` on `moved`, `end` on shots. Event streams for 12 test games matched the previous engine.
* Why: the playtester found the flat glyph grid unreadable and could not tell what happened each turn. In the first scripted test of the new client, a planned shot at the dock pipe wounded the scout, who had walked into the line on the same beat; the old preview ignored planned positions. Ally bumps are the most common no-op in round 00 (7 to 11 a game for bots).
* Decision: keep; judge with human playtests (`docs/playtest-template.md`).

## 2026-12-05: stances (rules B1 to B7)

* Change: new rules B1 to B7 in `docs/resolution-rules.md`; config `stance = true`, `sneak_range = 2`, `crawl_range = 1`, `prone_sight_range = 3`. `Move` gains a gait (`run`, `sneak`, `crawl`) and a new `Stance` action sets stand, crouch or prone. New events `stance_changed` and `screened`. Crew bots offer a silent goal-ward sneak, a sneak to a square screened by a low wall, and stance changes; guards that fire from beside a low wall facing the crew crouch on beat 3 instead of the follow-up shot.
* Why: requested feature. Units could only stand and walk; stances give a speed-for-stealth trade.
* Runs compared: `runs/scratch-nostance` (same code, `stance = false`) vs `runs/scratch-stance`, `playtest --quick 0.25 --no-heldout`, seeds paired. Stance usage from an ad hoc script: greedy crew against guard AI, 12 games per tuning map.
* Result: mean win rate over tuning cells 65.5% → 66.2%, turns 10.3 → 10.2, timeouts 15.4% → 14.7%, confusion 4.5 → 4.3. One significant cell: `cold-storage-greedy_cautious` +30 points (+10 to +60). Most cells moved within noise in both directions; `cold-storage-greedy-ai_alert` −40 (−80 to 0) is worth a full-size check. Greedy crew change stance about 3 to 5 times a game (crouch 1.3 to 2.2, prone 0.5 to 0.75). Guards never crouched and no shot was screened: none of the four maps has a low wall, so B5 does nothing in play yet.
* Decision: keep. Next: add low walls to a tuning map (a separate round) so screening is exercised, and run the full panel to check the alert-guard cells.

## 2026-12-05: breach charges (rules X1 to X7)

* Change: new rules X1 to X7 in `docs/resolution-rules.md`; new action `PlantCharge(wall)`, ability `breach_charge`, role field `charges` (engineer 1) and `rules.charge_fuse = 1`. New events `charge_planted` and `wall_breached`, both combo kinds. `GameState.holes` holds blown walls: interior holes read as floor, hull holes as breaches that vent like broken windows. The browser client gains a Breach charge tool (key N) with blast previews and warnings when crew will be in the blast. Crew bots are offered a charge on an interior wall when the far side is more than 4 squares nearer the goal; they never blow the hull.
* Why: requested feature. The designer wants the engineer to open new routes and vent rooms on purpose, not only through windows. Fuse and separate stock were the designer’s choice: the charge gives a beat of warning and does not use up the breach seal.
* Runs compared: 60 games per cell, greedy crew against guard AI, seeds 0 to 59, `simulate --no-measure`, `charges = 1` vs `charges = 0` on the same code.
* Result: Repossession crew win rate 68.3% → 71.7%, Relay 91.7% → 91.7%; both within noise. The bots planted no charge in any game: the shortcut test rarely passes and the evaluator scores one turn, so a hole that opens on the next beat pays off too late for it. The difference on Repossession comes from the changed candidate lists, not from charges.
* Decision: keep. Judge with human playtests; teach the bots to value holes (or use a longer evaluation horizon) before any number is tuned from batch runs. Watch whether unsealable hull breaches dominate.

## 2026-12-06: crew manifest (presentation only)

* Change: a new campaign in the browser opens on a crew manifest where the player names the ship and crew, picks generated portraits and background lines, or signs on with the defaults. `new_campaign` takes an optional identity; `CrewMember` gains `look` and `bio`. The story text uses the chosen ship name.
* Why: requested feature, to build attachment to crew whose deaths carry over. Roles stay fixed, so the screen sets identity only and opens no build choices.
* Runs compared: none. No rule number changed, and a test checks that a campaign with a manifest equals one without apart from names, portraits and bios.
* Decision: keep. Open question for playtests: does naming the crew change how players weigh withdrawing (C8) against pushing on?

## 2026-12-13: crew manifest editing (presentation only)

* Change: the manifest gains a per-part appearance editor, written or role-matched background lines (the starting four show their canonical bios), locks that keep a card or the ship name through Randomise all, Undo for Randomise all, and a live warning for duplicate names.
* Why: requested feature. Naming and appearance control are what build attachment to crew who can die; roles stay fixed and no trait has a rule effect, so the screen still opens no build choices and Enter still signs on at once.
* Runs compared: none. No rule number changed; looks and bios already pass through `new_campaign` unchanged.
* Decision: keep.

## Lean round corners (Y1 to Y3)

Change: a unit with a wall beside it can shoot from an open orthogonal neighbour when its direct line hits a wall (`lean`, default on). Reason: player request, units next to a doorway could not shoot round the frame. Bots do not plan lean shots yet (`ai/options.py` still uses the direct line), so batch numbers are unchanged until they do. Not yet measured with `playtest --compare`; log numbers once a bot uses it.

## Shooting over a low wall (B5)

Change requested by the designer: a unit keeping low behind a low wall can shoot over it. Before, B5 stopped a crouched or prone unit seeing or shooting past its own wall, so it had to stand first. Now sight is one way: the screened unit sees out and fires over the wall, and shots at it still stop on the wall. No batch run yet. Watch whether this makes low walls too strong (a shooter who cannot be hit); if so, expose the unit on the beat it fires.

## 2026-12-06: realistic Solar System and elliptical orbits (rule T1)

* Change: rule T1 now uses Keplerian elliptical orbits (`eccentricity`, `periapsis`, `retrograde` in `Body`; Halley's method in `campaign/orbits.py`). `config/campaign/system.toml` now includes all eight planets (adding Uranus and Neptune), major moons (Phobos, Deimos, Io, Europa, Enceladus, Rhea, Iapetus, Miranda, Ariel, Titania, Oberon, Proteus, retrograde Triton, and Charon), belt and Kuiper dwarf planets (Pallas, Hygiea, Pluto, Haumea, Makemake, Eris) and Halley's Comet, plus `kuiper_inner`/`kuiper_outer` in `config/campaign/rules.toml` for presentation. Phobos Yard now orbits on `phobos`. All twelve stations, factions, goods, encounters and arc stages are unchanged. The browser map (`web/js/system.js`) draws true elliptical tracks, larger scale, solar-lit bodies, asteroid/Trojan/Kuiper belts, and adds smooth damped pan/zoom, left-drag panning, keyboard/HUD region presets and body inspection.
* Why: requested feature, to make the Solar System realistic and enjoyable to explore.
* Decision: keep. Station travel distances change only slightly from planetary eccentricities (Mercury most, Saturn/Mars moderately); watch whether Mercury or Mars contract deadlines ever feel tight near aphelion.

## 2026-12-07: tactical combat pass — role HP, cover/flank accuracy, low boxes and doorway peeking

* Change:
  * Added role-based `hp` and `aim_offset` (`config.py`, `config/default.toml`, `state.py`, `combat.py`): crew roles start at 3 HP (wounded only at 1 HP), patrollers and breachers at 1 HP (one flanked hit kills), suppressors at 2 HP; guard roles carry `aim_offset = -0.15`. `medical_foam` restores any hurt or wounded unit to full HP.
  * Added `cover_penalty = 0.25` and `flank_bonus = 0.15` to hit chance (A2, A5), so flanking an uncovered target is both far more accurate and lethal while cover both reduces hit odds and converts hits into pins.
  * Waist-high cover (low walls `_`, crates `o`, and consoles) now lets shots pass over crates and screens crouched or prone units behind any of them (S1, B5).
  * Units beside a wall or doorframe now peek from their open lean squares (without extending sight or prone-detection range) and can lean out for Overwatch as well as plain Shoot (Y1 to Y3).
  * Updated `web_api.py`, `web/js/plan.js` and `web/js/main.js` to display multi-pip crew HP, flank/cover accuracy previews and doorway Overwatch lean.
* Why: player feedback that combat felt punishing and not tactical enough — crew died too quickly, enemies felt too accurate and durable, crates blocked shots instead of acting as low cover, and units beside doorways could not peek or watch round corners.
* Decision: keep; verify with human playtests and batch simulations.

## 2026-12-07: chrome and debt (tactical rules U1 to U4, campaign rules U5 to U9)

* Change: four augments a crew member carries for good (`Entity.augments`, `CrewStart.augments`): mag-boots (walk in zero-G, no drift, no ice slide; venting still pulls), sub-dermal air tank (`air_tank_beats = 2` more beats of air), optic link (own sight ignores fog, smoke and dust, so sight becomes one-way) and wired reflexes (`reflex_squares = 1` more on moves resolved on beat 1). In the campaign, a new `clinic` service at Gateway Ring, Phobos Yard, Ceres Hollow and Titan Port fits them (prices 600 to 1,400 cr, two per crew member). New actions `Augment(crew, augment, finance)` and `Repay(faction, amount)`. Financing adds `loan_fee = 0.25` and is owed to the station’s faction (needs reputation `loan_rep = 0`, at most `loan_cap = 3000`); `loan_instalment = 150` is collected every `loan_days = 20` days wherever the ship is; a miss adds 10% and costs 8 reputation; three misses in a row and the lender repossesses the last financed augment and wounds its wearer. Browser: a Chrome tab at every port (debts, repay, clinic). Terminal: `clinic`, `chrome`, `repay`.
* Why: requested feature. The setting (`design-brief.md`) promised chrome bought on credit and debt as the real currency, but upgrades were lore only. The aim is a build choice per crew member and a reason to take alert-guard jobs that pay more.
* Design calls not yet tested by players: mag-boots do not resist venting, so the tether keeps its job; the optic link changes only what a side knows, since shots never needed sight; owing a faction never ends the campaign by itself (the teeth are reputation, gunships, refused docking and repossession); a dead crew member’s chrome is lost but the debt stays.
* Runs compared: `campaign-sim --campaigns 60`, greedy crew, seeds 0 to 59, same code; baseline bots ignore clinics (`runs/chrome-base-*`) vs bots that buy chrome (`runs/chrome-*`). Mercenary finances by role (engineer air tank then boots, scout optic link, gunner and leader boots) while it owes under 1,500 cr; trader pays cash with 1,500 cr to spare; cautious buys none. No bot buys wired reflexes, because crew bots never plan the extra square.
* Result: mercenary win rate 0% → 0%, arc stage 0.33 → 0.30, missions won 34.5% → 32.4%, deaths per campaign 4.47 → 4.35; financed 254 cr per campaign, 0.7 missed instalments and 0.07 repossessions per campaign. Trader 0% → 0%, unchanged within noise, 35 cr of chrome per campaign. Both bots lose about 90% of campaigns to a whole-crew wipe by a median of day 52 to 60, so they rarely reach a clinic with money or standing to spare. These batches cannot judge whether chrome is worth its price.
* Decision: keep, flagged provisional. Next: judge with human playtests; measure the tactical value of each augment directly (`simulate` with the config crew given `augments`, paired seeds, per map) before tuning prices; teach crew bots the reflex square (U4) and guards to take advantage of their own sight in smoke if guards ever get chrome.

## Solar System exploration: Orbital Survey & Drop (campaign S1 to S10, tactical V6)

* Change: added meso-scale orbital exploration across the 33 surveyable bodies in `config/campaign/system.toml` (all rocky worlds, moons, dwarfs, rings, hulks and `1P/Halley`; Sun and gas/ice giant cores remain unsurveyable). Local orbit advances in 6-hour Watches (`watches_per_day = 4`, syncing with `T5` every 4th watch and with `FreeFlight.day_frac`), rotating orbital hazards across 6 sectors. Sites are procedurally generated once from `(CampaignState.seed, body_id)` via `config/campaign/exploration.toml` and stay fixed for the campaign. Added `Orbit`, `Survey` (`drift`, `skim`, `probe`), `SkimFuel`, `ExploreSite`, `BuyProbe`, `SellCharts`, and `BuyLead`, three ship upgrades (`scoop`, `array`, `shielding`), multi-stage delve chains, side-symmetric `sealed` machine-mind security frames (`>15 AU`) and salvaged `sealed` crew bionics (V6), world tactical baselines (`gravity`, inward `"dust"`/`"fog"` breaches, `unpressurised` vaults, `flank_spawns`, Scout `pre_noise`), a `prospector` campaign bot, terminal CLI commands, and the browser Polar Orbital Chart in `web/js/system.js`.
* Why: 25 of the 38 orbiting bodies in `system.toml` had no stations and no gameplay purpose, and tactical drops had no connection to planetary environments or orbital reconnaissance.
* Smoke run: `campaign-sim --campaigns 10 --bot prospector --crew advance` (seeds 0–9): 0 stuck campaigns; exercised orbiting, volatile fuel skimming (up to +50 fuel on icy moons), multi-stage delves, bionic salvage (`sealed`), tactical drops, and chart sales (590 cr on seed 3).
* Decision: keep, flagged provisional. Next: run a 60-campaign `greedy` comparison across `prospector`, `mercenary`, `trader`, and `cautious` to tune `chart_base_pay`, `skim_fuel`, and delve risk/reward.

## 2026-12-07: crew bot deadlock in the dock doorway (bot only)

* Change: `src/cold_orbit/ai/paths.py` `goal_squares`: after the objective the crew bot aims for dock squares at least two steps from any door or interior hole (the whole dock if there are none), not any dock square. No rule changes.
* Why: on the new Hollow Vault map every timed-out loss had the drill started and every guard dead. The first crew member home stopped on the dock square just inside the door, at distance 0 from the goal, so the bot never moved them; a team-mate on the door square could only step into that occupied square (no diagonal steps through a door frame). The bot then sat out the clock. The same deadlock appeared in Cold Storage replays (seed 22).
* Runs compared: Cold Storage, greedy crew against guard AI, seeds 0 to 59, `simulate --no-measure`: old code (`runs/cs` in a clean worktree) vs a fix in `advance_plan` (crew already home step deeper) vs this fix. Hollow Vault, seeds 0 to 59, the same three.
* Result: Cold Storage crew win 30.0% (26 timeouts) → 36.7% (22) → 38.3% (22); Hollow Vault 80.0% (40 games, 8 timeouts) → 90.0% (6) → 83.3% (10). Both fixes are within noise of each other and of the old code (±12 points); the deadlock itself is gone from the traced seeds. The `advance_plan` version was dropped because the plan search could override it (the scorer did not value stepping deeper), and `goal_squares` feeds both the plan and the scorer.
* Still open: most remaining timeouts have guards alive that the crew cannot see, or a unit (often wounded) sliding back and forth on ice. Logged in `AGENTS.md`.
* Decision: keep.

## 2026-12-07: side jobs (rules O3 to O6, campaign J7) and a forgiving first story job

* Change:
  * Rules O3 to O6 (`docs/resolution-rules.md`): salvage caches (`$`) any crew member can take (1 AP, `cache = 6` noise) and the transmitter job (`T`), which only the crew member named by `transmitter_job` (the scout) can plant, quietly. Neither is needed to win. Each counts only if whoever did it gets out alive, won or lost; salvage is lost with its carrier. Campaign J7: `cache_pay = 300` per cache, `transmitter_pay = 250`. The `job_offered` stub event now offers a real job, only on maps with a transmitter point.
  * Maps: one cache and one transmitter point on Cold Storage (cache in the store room by guard g4, transmitter in the bay), Relay (cache in the relay room beside the pipe and canister, transmitter in the workshop), Derelict (cache in the engine room, transmitter in a corner of the quarters) and Repossession (cache in the quarters beside the canister, transmitter in the airlock).
  * New map `maps/hollow-vault.toml` for the first story job (`config/campaign/arc.toml`, “Cold Ledger”), replacing Cold Storage there: three guards, a short route to the drill, and a coolant pipe in the dock wall beside the only door out, in sight of the spawn. The salvage sits in the cold room beside a window and a guard; the transmitter in an unguarded office. The brief hints at the pipe.
  * Bots: `W["loot"]`, `W["transmitter"]` and `W["side_distance"]` are 0, and a crew whose weights are all 0 is offered no side-job candidates, so the default crew plays the maps as before. New style `greedy:looter` (`loot` 60, `transmitter` 40, `side_distance` −3) chases them.
* Why: requested feature. Missions were binary (drill, then dock), so there was no reason to push one more room. Cold Storage, the first story job, is the hardest map for the bots (30 to 40%), which made the campaign opening steep (2026-12-05 entry).
* Runs compared: greedy crew against guard AI, `simulate --no-measure`, maps as committed vs the same maps without side-job consoles (`runs/side-off-*`, old map files, same code), seeds 0 to 79 on the panel maps, 0 to 39 on Derelict; `greedy:looter` on seeds 0 to 39; `campaign-sim --campaigns 60 --bot mercenary` (greedy, then `greedy:looter` crew) against the old code and maps.
* Result, side jobs on the panel maps (default crew, 80 games each): Relay 71.3% → 66.3%, Repossession 52.5% → 51.3%, Cold Storage 42.5% → 32.5%, Derelict (40) 62.5% → 65.0%. All within noise (about ±15 points on a difference at 80 games); Cold Storage is the one to watch. Two placement lessons on the way:
  * The first Relay transmitter point, at (12, 1) in the barracks, dropped Relay to 52.5% (80 games): consoles give cover (K1), and that square handed the barracks guards new cover on the crew's route. Moved to (12, 10) in the workshop. A cache-only Relay variant played at 82.5% (40 games).
  * Offering side-job candidates to the default crew even at zero weight cost Relay 15 to 20 points (the extra move towards the transmitter pulled the scout off the route); with the move left out it played at 67.5%. Hence the gating above.
* Result, greed (paired seeds 0 to 39, default crew → looter; looter caches taken / carried out, transmitters planted / carried out per game):

  | Map | Crew win | Looter caches | Looter transmitters |
  | --- | --- | --- | --- |
  | Hollow Vault | 90.0% → 72.5% | 0.30 / 0.23 | 0.23 / 0.18 |
  | Cold Storage | 27.5% → 40.0% | 0.43 / 0.20 | 0.15 / 0.08 |
  | Relay | 57.5% → 32.5% | 0.13 / 0.13 | 0.20 / 0.15 |
  | Derelict | 65.0% → 42.5% | 0.50 / 0.43 | 0.58 / 0.43 |
  | Repossession | 52.5% → 20.0% | 0.33 / 0.28 | 0.03 / 0.03 |

  Chasing side jobs costs 17 to 33 points of win rate on four maps; Cold Storage moved the other way within noise. On Cold Storage half the salvage taken never gets out (the store room guard). An earlier looter with `side_distance` −1 almost never went for a cache (0 to 0.25 a game), so it could not show the trade-off.
* Result, opening: Hollow Vault, default crew, 60 games: 85.0% (95% CI 74% to 92%), 1.45 crew dead a game, wins in 7.0 turns; the pipe was broken in 38 of 40 games of an earlier batch (who broke it and when was not checked), and the other pipe positions tried either lost the bot's interest (pipe on the far hall wall: broken in 4 of 40) or changed nothing (pipe by the vault door: 75%).
* Result, campaign (60 mercenary campaigns, greedy crew): old code and maps → now: arc stage 0.30 → 1.02, median length 54.5 → 106.5 days, mission win rate 32.4% → 52.4%, campaigns ended by a whole-crew wipe 54 → 43, deaths 4.35 → 4.53 (longer campaigns), campaign wins 0 → 0. Hollow Vault won 85% of 60 attempts. With the looter crew: side jobs are 20.8% of income, but mission wins fall to 45.6%, arc stage to 0.95 and median final credits from 249 to 139: for the bots, greed does not pay at these prices. (The default-crew campaign ran with the first Relay transmitter position.)
* Recheck after merging main (combat rebalance #59, exploration): Hollow Vault, default crew, seeds 0 to 39: 85.0% (95% CI 71% to 93%), 0.62 crew dead a game (was 1.45). The other numbers above predate the rebalance. The Derelict transmitter point moved to (4, 1), clear of the new flank spawns.
* Decision: keep all of it, numbers provisional. Whether 300 and 250 cr tempt a person into the dilemma, and whether the pipe on Hollow Vault is the “aha” it is meant to be, are questions for human playtests. Next: put a side-job question in the feedback form; try a carry penalty (salvage slows the carrier) if players take caches too freely; make guards react to an empty cache.

## 2026-12-07: flashbangs for storming a room (rules F1 to F7, campaign M6)

* Change: `config/default.toml` & `src/cold_orbit/config.py`: added `flashbang = true`, `flash_radius = 2`, `flash_beats = 2`, `flash` noise 10, the `flashbang` ability and `flashbangs = 2` on the leader; `config/campaign/rules.toml`: `[kits.flashbangs]` (40 cr, at most 3, leader only); `designed_combos` gains `thrown → flashed → stunned`.
* Why: designer request. There was no way to enter a defended room without walking into overwatch and plain shots. A flashbang stuns everyone in sight of it for 2 beats (actions dropped, no sight or hearing, no cover), so a crew can open a door or blow a hole, flash the room and go in.
* Runs compared: `playtest --quick 0.25 --no-heldout --no-replays` on the commit before (b6a49ac) vs this change, same panel and seeds.
* Result: every cell identical (win rates paired by seed all +0%, 4 findings before and after). Expected: no bot throws a flashbang yet, and nothing else in play changed. Scenario tests cover the door and breach storms (`tests/test_flashbang.py`), and side-swap symmetry holds with flashbangs (`tests/test_properties.py`).
* Decision: keep. Next: teach the crew bots (and perhaps breacher guards) to flash a room before entering, then measure whether 2 beats is too strong.

## 2026-12-07: ship engagements (campaign rules B1 to B12, E8)

* Change: the raiders' “Open fire” and the hostile gunship's “Fight” start an engagement instead of rolling one check. New `[battle]` block in `config/campaign/rules.toml`, two ship profiles in `config/campaign/battle.toml` (converted tugs: hull 40, helm 2, want to grapple; patrol gunship: hull 45, helm 3, fights at Medium and Long), `helm = 1` on the tuned drive, engine in `src/cold_orbit/campaign/battle.py`, a battle panel in the browser.
* Why: requested feature (“a fun and engaging spaceship battle mechanic”). The old fights were one click and one roll, with nothing to decide after the click.
* Tuning while building (200 forced engagements per row, bots and fixed order sequences, `tests/test_battle.py` covers the rules):
  * First pass: breaking away and jamming every round escaped the tugs 100% of the time for 0.2 hull, so running was free. Burns now cost 2 heat and 1 fuel, a venting ship cannot burn, the tugs' helm went from 1 to 2 (a tie holds the range) and the gunship chases a ship breaking away at the edge of its range.
  * Gunship hull 80 could not be beaten inside 6 rounds (wins 0 to 2%). At hull 45 and helm 3: closing and firing every round wins 41% for 45 hull, holding and firing wins 16%, running escapes 40% for 14 hull, and the rest end in a standoff.
  * Tugs, final: closing always ends in a boarding (the old “Let them dock” route); holding and firing boards 87% and wins 10%; breaking and jamming escapes 53% for 11 hull and 1 fuel a round. No fixed sequence wins every engagement, and the bots see four or five different endings.
* Runs compared: `campaign-sim --campaigns 60 --seed 1`, commit before (fb684c0) vs this change, bots `mercenary` and `cautious`.
* Result:
  * Mercenary: 0 engagements (it always takes the boarding choice instead), so the shift is in boardings (0.72 → 1.27 a campaign) because the boarding choice no longer competes with a checked fight. Campaign wins 1 → 5 of 60, whole-crew wipes 43 → 47, deaths 5.30 → 5.87.
  * Cautious: 1.23 engagements a campaign, 4.5 rounds and 15.9 hull lost on average; ends: win 14%, escape 12%, board 39%, standoff 31%, yield 4%, ship lost 0%. Campaign wins 7 → 20 of 60, median final credits −581 → 83, bankruptcies 18 → 10. Two causes: the bot now picks the fight (its old score penalised checked choices), and engagements wound no crew where a failed check wounded one or two.
* Decision: keep, numbers provisional. The cautious bot's campaign gain is too large to pin on the battle rules alone; it is the next thing to look at. Next: decide whether heavy hits should wound crew at the station they strike (which would also make B5 bite harder), and put an engagement question in the feedback form so human players can say whether reading the enemy feels like a decision.

## 2026-12-07: door frames as heavy cover (rule Y4)

* Change: `config/default.toml` & `src/cold_orbit/config.py`: `doorway_cover = true`, `heavy_cover_penalty = 0.15`; `engine/state.py` `door_frame`, `engine/combat.py` `heavy_cover`, `engine/cover.py` prefers a frame when choosing the cover square; web preview applies the same penalty.
* Why: designer request. Leaning (Y1 to Y3) already lets a unit beside a doorway see and shoot round it, but its cover was no better than any wall. A door frame is now heavy cover.
* Runs compared: not run. Only the hit chance of covered shots beside doorways changes, and no `playtest --compare` was made. Scenario test in `tests/test_tactical_combat.py`.
* Decision: keep, numbers provisional. Next: run `playtest --compare` on fixed seeds to see whether doorway camping is too strong (done 2026-12-11, kept).
* Addition (Y5): grenade and flashbang throws lean like shots, so a thrower beside a door frame can lob through or round the doorway. `engine/physics.py` `throw_origin`; telegraphs, the web throw preview and the breacher bot use it. Test in `tests/test_flashbang.py`. No `playtest --compare` run yet.

## 2026-12-12: Repossession drill room reached only through the quarters (map only, reverted)

* Target: `skill-gap:Repossession:ai` (rank 0.24, the round’s worst finding). Walking straight to the goal (`advance`) won 100% of 15 panel games, as did the best planners, so planning added nothing. The replays show why: the dock door, the corridor and the drill room door (16, 5) line up, the crew reach the console in three turns, and most guard fire lands on squares the crew have already left.
* Change tried: wall up the corridor door into the drill room (16, 5) and open a door in the wall between the quarters and the drill room, so every route to the console crosses a guarded room. Map edits only; no rule changes.
  * Variant A: door at (13, 3), guards unchanged.
  * Variant E: as A, with breacher g2 moved from the quarters into the drill room (start (17, 2), patrol to (14, 3)) to thin the quarters.
* Screening (`simulate --no-measure`, seeds 0 to 29, crew win rate, base → variant): A: `advance` 100% → 0% (crew wiped out in about 7 turns, no deadlock), `greedy` 90% → 77%, `novice` 97% → 57%. Variant B (door at (13, 2)) and a door at (13, 4) screened the same as A within noise. E: `advance` 100% → 0%, `greedy` 90% → 80%, `lookahead` 80% → 80%.
* Runs compared: `playtest --quick 0.25 --no-replays` (panel, fixed seeds, held-out map included but not inspected): `runs/r-base` vs `runs/r-quarters` (A) and `runs/r-quarters-e` (E), `--target skill-gap:Repossession:ai`.
* Result: both variants remove the target finding (rank 0.24 → 0.00, total rank 0.56 → 0.34) and leave the held-out map unchanged (70% → 70%). Both make Repossession harder for planners as well as walkers on the panel seeds:

  | Cell | Before | A | E |
  | --- | --- | --- | --- |
  | `advance` | 100% | 0% | 0% |
  | `novice` | 80% | 40% | 40% |
  | `greedy` | 100% | 67% | 73% |
  | `greedy:cautious` | 100% | 40% | 60% |
  | `lookahead` | 100% | 50% | 70% |
  | `greedy vs ai:alert` | 100% | 50% | 70% |
  | `beam` | 100% | 100% | 100% |

  E also pushed confusion from 3.67 to 4.09 (limit 4.04); timeouts rose 0.12 → 0.16 with both.
* Verdict: REVERT for both (paired win-rate drops of 10 points or more on Repossession cells; E also fails the confusion gate).
* Note on the gate: when every planner already wins 100% on a map, this finding can only be cleared by making the walker lose, and the `advance` cell’s own drop then fails `max_win_drop`. A map-side fix for a saturated skill gap cannot reach KEEP as the gates stand. Options for a later round: exclude `advance` (and other floor players) from the win-drop gate, as the checks already do for most findings; or accept a harder Repossession on purpose and retune guards so planners recover.
* Decision: revert. Repossession is unchanged.

## 2026-12-13: the walking floor is no longer gated on win-rate drops (verdict tooling)

* Change: `analysis/panel.py` `decide`: a paired win-rate drop in an `advance` cell no longer fails the `max_win_drop` gate; it is listed as a passing line instead. Every other cell is gated as before. Test in `tests/test_checks.py`.
* Why: the 2026-12-12 entry showed that a saturated skill gap (`skill-gap`, planners and walker both at 100%) can only be cleared by making the walker lose, which the gate always refused.
* Rerun: the same two Repossession variants against `runs/r-base` (`runs/r2-A`, `runs/r2-E`, panel seeds, held-out map not inspected). The `advance` drop (−100%) now passes. Both still REVERT: variant A on planner drops (`novice` −40%, `greedy` −33%, `greedy:cautious` −60%, `lookahead` −50%, `greedy vs ai:alert` −50%); variant E on planner drops (`novice` −40%, `greedy` −27%, `greedy:cautious` −40%, `greedy vs ai:alert` −30%) and confusion 3.67 → 4.09 (limit 4.04).
* Decision: keep the gate change; Repossession stays as it was. A quarters route needs a further change that helps planners through the quarters (cover, a thinner guard rota, a second entrance to the quarters) before it can pass.

## 2026-12-13: cover on the Repossession quarters route (map only, reverted)

* Target: `skill-gap:Repossession:ai`, as in the two entries above. The quarters route (drill room door moved from (16, 5) to (13, 3)) removed the finding but cost planners 27 to 60 points; this round adds cover so planners can cross the quarters.
* Lesson from screening: a low wall blocks movement (K5), so cover on the path through the quarters turns it into a choke point. Low walls at (10, 4) and (12, 4) dropped `greedy` to 23% and `novice` to 17% (seeds 0 to 29); two other layouts failed `check-map` (no 4-way path to the drill, a low wall on a patrol point). Cover has to sit beside the route.
* Variants compared (`simulate --no-measure`, seeds 0 to 29, crew win rate `advance` / `novice` / `greedy` / `lookahead`; base 100 / 97 / 90 / 80):
  * C7: low wall (11, 3) removed (it sat on the route), cover at (12, 2) and (14, 2): 0 / 60 / 80 / 70.
  * C8: C7 with breacher g2 moved into the drill room (start (17, 2), patrol to (14, 3)): 0 / 70 / 77 / 70.
  * C9: low wall (11, 3) removed, cover at (7, 4), (11, 1) and (14, 2), guards unchanged: 0 / 73 / 83 / 77.
  * C10: C9 with g2 moved as in C8: 7 / 70 / 77 / 73.
* Runs compared: `playtest --quick 0.25 --no-replays`, `runs/r-base` vs `runs/r3-C9` and `runs/r3-C10`, `--target skill-gap:Repossession:ai` (held-out map not inspected).
* Result: both remove the target (rank 0.24 → 0.00) and leave the held-out map at 70%.

  | Cell | Before | C9 | C10 |
  | --- | --- | --- | --- |
  | `advance` (not gated) | 100% | 0% | 13% |
  | `novice` | 80% | 33% ** | 67% |
  | `greedy` | 100% | 80% | 67% ** |
  | `greedy:cautious` | 100% | 90% | 80% |
  | `greedy:aggressive` | 80% | 90% | 80% |
  | `lookahead` | 100% | 80% | 70% |
  | `greedy vs ai:alert` | 100% | 80% | 70% |
  | `beam` | 100% | 100% | 100% |

  `**` marks a paired drop with its interval below zero. C9 also pushed confusion from 3.67 to 4.06 (limit 4.04); C10 stayed at 3.80.
* Verdict: REVERT for both. C9 fails on `novice` (−47%) and confusion; C10 fails on `greedy` (−33%). The 15-game panel cells disagree with the 30-game screens by 20 to 40 points for the same bot (C9 `novice` 73% screened, 33% on the panel), so these single-cell failures sit near the noise floor.
* Decision: revert; Repossession is unchanged. C9 is the best layout found and the one to retry. Next: rerun C9 at `--quick 0.5` or above so each cell has enough games to tell a real `novice` drop from noise, before any further layout changes.

## 2026-12-13: Repossession C9 rerun at `--quick 0.5` (map only, reverted)

* Target: `skill-gap:Repossession:ai`. Rerun of layout C9 from the entry above (quarters route, low wall (11, 3) removed, cover at (7, 4), (11, 1) and (14, 2), guards unchanged) with twice the games per cell, to tell whether its `novice` drop was noise.
* Runs compared: `playtest --quick 0.5 --no-replays`, `runs/r4-base` vs `runs/r4-C9`, `--target skill-gap:Repossession:ai` (held-out map not inspected).
* Result, Repossession cells (paired by seed, 95% interval):

  | Cell | Before | After | Change |
  | --- | --- | --- | --- |
  | `advance` (not gated) | 100% | 0% | −100% |
  | `novice` | 87% | 50% | −37% (−57% to −17%) |
  | `greedy` | 93% | 83% | −10% (−23% to +3%) |
  | `greedy:cautious` | 85% | 90% | +5% |
  | `greedy:aggressive` | 80% | 75% | −5% |
  | `lookahead` | 80% | 80% | +0% |
  | `greedy vs ai:alert` | 90% | 70% | −20% (−45% to +5%) |
  | `beam` | 100% | 100% | +0% |

  The target goes (rank 0.28 → 0.00), along with `too-easy` on `advance`, `greedy` and `novice` and four `flat` and `dragging` findings on Repossession. Held-out map 67% → 67%. Four new findings above rank 0.20: ally bumps for `advance` (3.6 a game, crew queueing at the single quarters doorways), timeouts for `greedy vs ai:alert` (25% of games), and grenades deciding 80% of `greedy:rusher` wins. Confusion 3.64 → 4.01 (limit 4.00).
* Verdict: REVERT (`novice` drop, new findings, confusion).
* Reading: the `novice` drop holds at 20 games a cell, so it is not noise; the stronger planners stay within noise of the baseline. The map now rewards skill, which is the aim of the target, but the gates treat the weakest planner’s loss as a regression. The ally bumps point at the two one-square doors in and out of the quarters.
* Decision: revert; Repossession is unchanged. Options: accept C9 as a deliberate difficulty step for weak play (would need the gates to treat `novice` like `advance`, or a designer override); or widen the quarters entry (a second door from the corridor into the quarters) to cut bumping and help `novice`, and rerun at `--quick 0.5`.

## 2026-12-13: Repossession C9 with a second door into the quarters (map only, reverted)

* Target: `skill-gap:Repossession:ai`. Layout C9 (entry above) plus a second door from the corridor into the quarters, to cut ally bumps at the single doorway and help `novice`.
* Screening (`simulate --no-measure`, seeds 0 to 29, `advance` / `novice` / `greedy` / `lookahead`; base 100 / 97 / 90 / 80, C9 0 / 73 / 83 / 77):
  * D11, door at (11, 5): 40 / 83 / 87 / 87.
  * D12, door at (12, 5): 100 / 77 / 90 / 90. It reopens a near-straight walk to the drill room door (13, 3); dropped.
* Runs compared: `playtest --quick 0.5 --no-replays`, `runs/r4-base` vs `runs/r5-D11`, `--target skill-gap:Repossession:ai` (held-out map not inspected).
* Result, Repossession cells: `advance` 100% → 40% (not gated), `novice` 87% → 77%, `greedy` 93% → 80%, `greedy:cautious` 85% → 95%, `greedy:aggressive` 80% → 75%, `greedy:saboteur` 65% → 90%, `greedy:rusher` 35% → 40%, `lookahead` 80% → 95%, `greedy vs ai:alert` 90% → 85%, `beam` 100% → 100%. No paired drop has its interval below zero. Target gone (0.28 → 0.00), along with `too-easy` for `greedy`, two `flat`, one `dragging`, two `self-harm` and the `advance` dead-time finding. Held-out map 67% → 67%; confusion 3.64 → 3.56 and every headline measure within its limit.
* Verdict: REVERT, on new findings above rank 0.20 alone:
  * `confusing:repossession-advance` 0.27: 3.9 ally bumps a game for the walking floor.
  * `dragging:repossession-lookahead` 0.25: 5.7 turns played after the estimated result passes 85% (the baseline already had this finding for `greedy` at 10.3 turns, `greedy vs ai:alert` 9.4 and `greedy:cautious` 6.3).
  * `flat:repossession-greedy_saboteur` 0.204: 0.40 swings a game (baseline `greedy` 0.33).
* Reading: D11 is the first layout to pass every win-rate and headline gate. Two of the blocking findings are the same symptoms the baseline Repossession already shows in other cells, moved to new cells as win rates shifted; the third is a confusion finding on the `advance` cell, which the win-drop gate already exempts.
* Decision: revert under the gates; Repossession is unchanged. D11 is the candidate layout: `maps/repossession.toml` with the drill room door moved from (16, 5) to (13, 3), a door at (11, 5), the low wall at (11, 3) removed and low walls at (7, 4), (11, 1) and (14, 2). Keeping it needs a designer call, or a new-finding gate that counts only findings whose check was not already firing on the same map.

## 2026-12-13: Repossession D11 kept as a design decision

* Change: `maps/repossession.toml` takes layout D11 from the entry above: the drill room door moves from (16, 5) to (13, 3), off the quarters; a second door from the corridor into the quarters at (11, 5); the low wall at (11, 3) removed; low walls at (7, 4), (11, 1) and (14, 2). Guards unchanged. Layout test in `tests/test_maps.py`; design brief updated (five doors).
* Why: designer call. The `--quick 0.5` verdict was REVERT only on the new-findings gate; every win-rate and headline gate passed and the target finding went (see the entry above for the numbers). The three blocking findings are accepted for now: ally bumps for `advance` (the walking floor), and `dragging` and `flat` on two planner cells, both symptoms the old layout already showed in other cells.
* Decision: keep (designer override of the gates). Next: watch ally bumps at the quarters doors and Repossession endings in human playtests; the next panel round becomes the new baseline.

## 2026-12-13: Relay route variants (map only, reverted)

* Target: `skill-gap:Relay:ai` (rank 0.30 on `runs/r6-base`, `--quick 0.5`, with Repossession D11). Walking straight to the goal (`advance`) wins 100%. The replays show the same pattern Repossession had: the dock door (6, 3), the barracks and the drill room door (13, 3) all sit on row 3, and the scout reaches the console on turn 4.
* Screening (`simulate --no-measure`, crew win rate `advance` / `novice` / `greedy` / `lookahead`; 30 games unless marked, seeds from 0):
  * base: 100 / 93 / 97 / 80 (60 games: 100 / 88 / 93 / 90).
  * R1, wall up (13, 3) so the drill room opens only on the lit corridor: 0 / 47 / 77 / 40. Planners mostly lose on the clock after starting the drill (`lookahead`: 11 of 30 games out of time).
  * R2, wall up (6, 3): 83 / 80 / 83 / 93. The walk moves to the corridor.
  * R5, R1 plus a second corridor door into the drill room at (19, 5): 0 / 53 / 57 / 73 (60 games: 0 / 53 / 55 / 65).
  * R6, R5 with the corridor low wall (10, 6) removed: 0 / 47 / 70 / 43.
  * R7, R1 with corridor cover moved to (8, 6) and (18, 6): 0 / 37 / 73 / 43. (A low wall at (11, 6) closed the two-square corridor against the power panel (12, 7) and failed `check-map`.)
  * G1, suppressor g3 moved from the drill room into the barracks (start (11, 1), patrol to (11, 4)): 67 / 87 / 77 / 90. G2, barracks door moved from (13, 3) to (13, 1): 100 / 97 / 93 / 93; G3, both: 100 / 93 / 93 / 97.
  * H, R5 plus G1’s guard move (60 games): 0 / 57 / 77 / 40.
  * R8, wall up (6, 3) and (15, 5), so the only route is dock → corridor → barracks → drill (60 games): 90 / 85 / 87 / 93.
  * R8b, R8 plus a second corridor door into the barracks at (11, 5) (60 games): 13 / 85 / 85 / 83.
* Runs compared: `playtest --quick 0.5 --no-replays`, `runs/r6-base` vs `runs/r6-R8b`, `--target skill-gap:Relay:ai` (held-out map not inspected).
* Result: target gone (0.30 → 0.00); no paired win-rate drop below zero on a planner cell (`novice` 90% → 87%, `greedy` 90% → 83%, `lookahead` 95% → 95%); held-out map 67% → 67%. But the `advance` losses are a bot deadlock, not guard play: 76 confusing no-ops a game (ally bumps) and 87% of its games lost on the turn limit, against 9.0 and 0% before. Planner cells bump more too (confusion 2.2–4.0 → 4.3–7.2 a game) and take 2 to 4 more turns. Pooled confusion 3.56 → 6.68 (limit 3.92); new `dragging` findings for `greedy:cautious` and `greedy:rusher` (0.39) and `timeouts` for `greedy:saboteur` (0.31).
* Verdict: REVERT. Even without the confusion gate, R8b clears the finding by jamming the walking bot in the doorways, not by making walking lose to the guards.
* Reading: Relay’s corridor is the problem. Any layout that sends the crew through it costs planners 25 to 50 points, mostly on the clock, because no bot darkens the lit corridor with the power panel (0 helpful uses a game panel-wide) and the extra length leaves no time to get home. Two doors into one room from the same corridor, as in R8b, set the walking bot bouncing between them.
* Decision: revert; Relay is unchanged. Next: either teach crew bots to use the power panel before judging corridor routes, or try a change that keeps the barracks route but makes the drill room itself harder to walk into.

## 2026-12-12: no turn limit on combat missions (O7)

* Change: `max_turns` is now 0 in `config/default.toml`, meaning no limit. The per-mission formula (`min_turns`, `turn_pace`, `turn_slack`) applies only when `max_turns` is above 0. The browser shows the turn count without a limit or clock warnings. Bot games stop after 200 turns (`BOT_STALL_TURNS`) so a stalled simulation cannot run forever.
* Not compared on fixed seeds: this was a direct request, not a tuning round. Expect the `timeouts` check to read 0 and win rates to rise slightly; re-baseline on the next playtest.

## 2026-12-12: allies do not block movement (rules M3, M9)

* Change: `config/default.toml` & `src/cold_orbit/config.py`: `ally_pass = true`; `engine/movement.py`: units of the same side swap squares and walk through allies that are not stepping, but cannot finish on one (stop quietly, `blocked` reason `ally`). Applies to crew and guards alike, so side-swap symmetry holds. Scenario tests in `tests/test_movement.py`.
* Why: designer request. A crew member standing in a corridor stopped a teammate behind it, with a bump noise, which felt like the game fighting the player.
* Runs compared: `playtest --quick 0.25 --no-heldout --no-replays`, `ally_pass = false` vs `true`, same panel and seeds.
* Result: tuning-map win rate 0.761 → 0.751; confusion 3.67 → 3.27; after_decided 5.21 → 4.87; other headline measures within their limits. One cell fell with its interval below zero: Cold Storage, greedy crew, 73% → 47% (−53% to −7%, 15 seeds), and one new finding (`ladder:Cold Storage:novice>greedy`, rank 0.04). The verdict gate says REVERT on that cell and on the total finding rank (0.56 → 0.61). Guards pass each other too, which may help them on Cold Storage; not checked.
* Decision: keep provisionally as a design request, pending the designer's call. Next: rerun Cold Storage at full size to see whether the greedy drop holds, and watch whether guards bunching through each other is the cause.

## 2026-12-12: the objective ends the mission (rules O2, O7)

* Change: `config/default.toml` & `src/cold_orbit/config.py`: new switch `extraction = false`. With it off, the crew win at the end of the turn the drill starts (`engine/mission.py`), and the O7 route stops at the drill (`engine/routes.py`). `extraction = true` restores the old walk back to the dock. The browser hides the dock count and dock step when the switch is off.
* Why: designer request. Walking the team back to the dock after the drill was a chore with little decision in it.
* Runs compared: `playtest --quick 0.25 --no-heldout --no-replays` on the commit before (3703763) vs this change, same panel and seeds.
* Result: win rate 76.1% → 91.2% on the tuning maps; turns 12.0 → 8.4; timeouts 0.124 → 0.021; crew dead a game 1.67 → 1.18; dead share 0.257 → 0.187; swings 1.09 → 0.30. Every cell gained or held; the rusher crew gained most (+40 to +60 points, intervals clear of zero), since it reached the drill but often died or ran out of time on the way back. Findings 3 → 3 (rank 0.56 → 0.57). Verdict INCONCLUSIVE (no target finding), no regression gate failed. Turn limits barely move, because `min_turns` (18) sets most of them.
* Decision: keep. Missions are now noticeably easier for the bots; side jobs must be done before the drill. Next: if missions feel too easy in human playtests, tighten `min_turns` or `turn_slack` rather than bring back the walk.

## 2026-12-13: the creditor takes over cash debt (campaign rules M8, U10)

* Change: `config/campaign/rules.toml` & `campaign/config.py`: new `debt_creditor = "inner"` and `debt_fee = 0.25`. When wages take cash debt past `debt_limit` (1,000 cr), the Compact clears it, credits go to 0, and the debt plus a quarter is added to the crew's Compact loan, beyond `loan_cap`. From then on U7 to U9 apply: instalments, missed fees, lost reputation, then gunships and refused docking. `debt_creditor` unset restores the old loss. New event `debt_taken_over` (`campaign/chrome.py`, called from `travel.tick`). Scenario tests in `tests/test_campaign_chrome.py`.
* Why: designer question. Losing the campaign the moment debt passed the limit turned a bad run into a death spiral and taxed long legs to the outer system hardest. The aim is to make going broke a change of state, not an ending. It also matches the setting: the *Kittiwake* already runs on a Compact credit line (`characters.md`).
* Runs compared: `campaign-sim --campaigns 60 --seed 0`, all four bots, greedy crew, on the commit before (923e4f9) vs this change.
* Result (wins, mean arc stage, median days, campaigns docked at Saturn; losses to bankruptcy → losses to out of time):

  | Bot | Wins | Arc stage | Median days | Saturn | Bankrupt | Out of time |
  |---|---|---|---|---|---|---|
  | Mercenary | 1 → 1 | 1.78 → 1.78 | 372 → 384 | 25 → 25 | 5 → 0 | 14 → 17 |
  | Prospector | 0 → 0 | 1.37 → 1.37 | 275 → 302 | 22 → 22 | 11 → 0 | 3 → 9 |
  | Cautious | 0 → 0 | 1.93 → 1.93 | 252 → 253 | 26 → 26 | 17 → 0 | 0 → 15 |
  | Trader | 0 → 0 | 1.82 → 1.82 | 352 → 354 | 23 → 23 | 4 → 0 | 6 → 10 |

  * All 37 bankruptcies are gone. 28 of those campaigns now run to `max_days`, 8 end stranded later on, and 1 ends with the hull worn through. No campaign that did not go bankrupt changed.
  * The bankrupt campaigns flew the same legs and missions before and after (two gained one leg or one mission). Their bots had already stalled: they were waiting at a station while wages ran, which is how the debt built up. For the bots, debt was a symptom of the stall, not its cause, and lifting the loss only makes the stall longer.
  * Debt compounds without limit while a bot waits: a 10% miss fee every 20 days took the Compact balance to 16,000 to 44,000 cr in 24 of the 28 campaigns that ran out of time. A human facing that number has no way back, and the Compact turns hostile within about four misses.
* Decision: keep. The rule does what it was meant to, with no change to wins, arc stage or reach. The bots cannot say whether it is more fun, because none of them plays a broke ship any differently. Next, as separate rounds: (1) find why the cautious and trader bots stall at a station (most cautious stalls follow two missions), since that is what kills those campaigns; (2) cap the U8 miss fee or the creditor balance, or offer the creditor's own jobs as a way to work the debt off; (3) stranding (M8) is now the commonest money loss and could get the same treatment (a tow on credit).

## 2026-12-13: missed-instalment fees stop at a cap (campaign rule U8)

* Change: `config/campaign/rules.toml` & `campaign/config.py`: new `loan_missed_cap = 3000`. A missed instalment's fee (U8) is cut so the balance never goes above the cap, and a balance already above it gets no fee. A miss still costs reputation. This applies to every loan, since a faction keeps one balance (U6) and the Compact's holds chrome and taken-over debt together. Scenario test in `tests/test_campaign_chrome.py`.
* Why: follow-up to the creditor round above. A 10% fee every 20 days compounded the Compact balance to 16,000 to 44,000 cr in campaigns that stalled.
* Runs compared: `campaign-sim --campaigns 60 --seed 0`, all four bots, greedy crew, against the creditor round.
* Result: highest balance at the end of a campaign: mercenary 31,446 → 7,628, prospector 18,590 → 6,343, cautious 35,172 → 7,718, trader 43,964 → 9,092. Outcomes, wins, arc stage, days and missed instalments are identical in every bot. What growth remains is linear: unpaid wages taken over again each time cash debt passes `debt_limit` (U10).
* Decision: keep. Next: give a player in deep debt a real way back, as a choice with costs (see the debt choices proposed alongside this round).

## 2026-12-13: skipping out on the Compact at a Free Port (campaign rules M8, U11)

* Change: `config/campaign/rules.toml` & `campaign/config.py`: new `skip_faction = "belt"` and `skip_rep = -100`. New action `Skip` (`campaign/chrome.py`): docked at a Free Port, a crew that owes the Compact anything can walk away from it once a campaign. The balance is wiped and financed chrome stays, but Compact reputation goes to −100: Earth, Luna and Venus stations refuse the ship and Compact patrols are hostile. After a skip the Compact covers no more cash debt, so passing `debt_limit` again loses the campaign. The skip is refused while the next story job waits untaken at a Compact station (stage 1 is offered at Tycho), so it cannot make the campaign unwinnable. New event `debt_skipped`. Browser: a "Skip out" section in the Chrome tab at Free Ports, with the cost spelt out. Terminal: `skip`. Bots skip at a Free Port once the Compact balance reaches `debt_limit`. Scenario tests in `tests/test_campaign_chrome.py`. The browser panel was checked in Chromium with a debt save at Ceres Hollow: it renders, and the button wipes the debt and drops reputation from +10 to −100.
* Why: designer request, to turn debt into a strategy choice with a way back. The skip trades the inner system for a clean slate and pushes a broke crew outwards, which also answers the worry that the money clock deters exploration.
* Runs compared: `campaign-sim --campaigns 60 --seed 0`, all four bots, greedy crew, against the fee-cap round.
* Result: 21 campaigns skipped (mercenary 2, prospector 4, cautious 12, trader 3), and all 21 later went bankrupt with nobody to cover them, after the same legs and missions as before (two cautious runs flew two legs fewer). These were the stalled campaigns from the creditor round: before, they ran to `max_days` (20 of 21) or ended stranded (1); now they end on days 290 to 700. Wins, arc stage, median days, Saturn arrivals and reach are unchanged for every bot.
* Decision: keep, as a designer request. The bots cannot judge it: they skip only when they are already stuck, and they play no differently after. Three debt rounds in a row now point to the same next step: fix the bot stall at stations (cautious and trader bots especially), or no bot measure can say whether these choices help. Open question for a human playtest: whether the skip should also clear existing cash debt, since a crew that skips at −900 cr has only 100 cr of wages before the second, final bankruptcy.

## 2026-12-13: the skip clears cash debt too (campaign rule U11)

* Change: `campaign/chrome.py` `apply_skip`: negative credits go to 0 as well as the Compact balance being wiped. The `debt_skipped` event and the browser's Skip out panel give the back pay cleared. No new rule values. Scenario test in `tests/test_campaign_chrome.py`.
* Why: designer call on the open question from the skip round. A crew that skipped at −900 cr had 100 cr of wages left before the second, final bankruptcy, so the skip was not the fresh start it promised.
* Runs compared: `campaign-sim --campaigns 60 --seed 0`, all four bots, greedy crew, against the skip round.
* Result: identical in every measure and every campaign, including the 21 that skip. The bots skip on their first move after the Compact takes over their debt (U10), which has just set credits to 0, so they never skip with cash debt to clear. A human who waits before skipping is the only case the change touches.
* Decision: keep, as a designer call; the bots do not reach the case it changes.

## 2026-12-13: jump gates to Jupiter and Saturn that the arc opens (campaign rules G1 to G4)

* Change: `config/campaign/system.toml` & `campaign/config.py`: new `[gates.*]`. The Jovian gate links Gateway Ring and Callisto Ice Works and opens after Cold Ledger (3 days, 6 fuel, 300 cr toll); the Saturnian gate links Gateway Ring and Titan Port and opens after Static on the Line (4 days, 8 fuel, 400 cr). New action `Jump` (`campaign/gates.py`): the days tick as usual, but no strain or encounter reaches a ship in the gate. New events `gate_jumped` and `gate_opened`. An open, affordable gate counts as a way out for the stranding check (M8). Bots take a gate, or fly to its near end, when that saves at least 5 days on the cruise to their goal (`GATE_MARGIN_DAYS`, bot policy). Browser: a Jump gates block in the Ship tab, checked in Chromium with a save at Gateway Ring (renders, and the jump docks at Callisto on day 3). Terminal: `jump GATE`. Scenario tests in `tests/test_campaign_gates.py`.
* Why: designer request. The outer planets stay reachable the slow way from day 0; the gates make the long haul optional once the story reaches them.
* Runs compared: `campaign-sim --campaigns 60 --seed 0`, mercenary and trader bots, greedy crew, with and without the `[gates.*]` tables (same code otherwise).
* Result, mercenary → with gates: wins 1/60 → 3/60, mean arc stage 1.82 → 2.00, median days 456 → 376, Saturn reached 45% → 53% (median first dock day 336 → 214), encounters per campaign 11.3 → 8.7, strandings at the Long Patience 14 → 6, out of time 17 → 11, whole-crew wipes 13 → 22, median final credits 1,155 → 411.
* Result, trader → with gates: wins 0/60 → 12/60, mean arc stage 1.90 → 2.35, Saturn reached 42% → 62% (day 314 → 248), missions per campaign 8.4 → 15.7, strandings at the Long Patience 19 → 2, whole-crew wipes 8 → 21, median final credits 189 → 2,129.
* Reading: the gates do what they are for. The largest single change is fewer strandings at the Long Patience, which suggests the gain comes mostly from the return from Titan to the derelict in the belt (not checked leg by leg). Jupiter arrivals move less than Saturn's: the share reaching Jupiter is unchanged and the median first dock comes 24 days earlier for the mercenary (111 → 87) and 9 for the trader (115 → 106). Campaigns that used to stall now live long enough to fight more missions, so whole-crew wipes rise; that is the next limit on wins, not a cost of the gate. Win counts are small and within noise for the mercenary (about ±6 points at 60 campaigns); the trader gain is well outside it.
* Decision: keep, as a designer request. Next, as separate rounds: (1) with Saturn reached by gate, rad shielding Mk II and the fission reactors at Callisto and Titan protect less of the trip, so check whether they are still worth buying; (2) the prospector and cautious bots were not run.

## 2026-12-13: courses warn of a one-way trip, and bots stop flying them (campaign preview M8a)

* Change: no rule values. Every course in `campaign/view.py` `routes()` now carries `way_out`, `arrive_fuel` and `arrive_credits`. These come from the M8 stranding check run at the destination (`campaign/station.py` `has_way_out`, now shared with `check_stranded`), using the fuel left after the leg and its strains, and the credits left after wages on the way plus the pay of jobs held there. The browser course card and the terminal route list warn of a one-way trip but do not block it; the browser was checked in Chromium with a save at Titan holding The Long Patience. Bot policy (`campaign/bots.py`):
  * Bots do not fly one-way courses.
  * They take a gate when the direct cruise is unsafe.
  * They hop to a fuel stop only if it is at most `HOP_GAIN` (0.75) of their distance to the goal.
  * The cautious bot takes ordinary contracts while below its reserve.
  * Offers skip the way-out test, since their pay counts only once held.
  * Scenario tests in `tests/test_campaign_way_out.py`.
* Why: the stall named as the next step in the debt rounds. Re-diagnosed after the gates: the cautious bot no longer stalled, it stranded. It cruised from Titan to the Long Patience on a full tank, arrived with 0 fuel, won the job and was lost, or it arrived at Titan too broke to buy fuel or pay the gate toll. A human gets no warning of either trap.
* Runs compared: `campaign-sim --campaigns 60 --seed 0 --crew greedy`, all four bots, on the commit before (632c3e2) vs this change.
* Result (base → new):

  | Bot | Wins | Arc stage | Median days | Strandings | Crew dead | Out of time |
  |---|---|---|---|---|---|---|
  | Mercenary | 4 → 6 | 1.98 → 2.00 | 252 → 255 | 32 → 18 | 21 → 25 | 2 → 6 |
  | Trader | 19 → 18 | 2.58 → 2.57 | 446 → 456 | 5 → 3 | 20 → 22 | 16 → 17 |
  | Cautious | 3 → 46 | 2.78 → 3.53 | 140 → 190 | 51 → 3 | 6 → 10 | 0 → 0 |
  | Prospector | 3 → 5 | 1.65 → 1.75 | 200 → 206 | 10 → 7 | 39 → 39 | 4 → 6 |

  * Cautious strandings at the Long Patience (30) and Titan Port (20) are gone. The cautious bot now wins 77% of campaigns, by far the best of the four.
  * Mercenary strandings at the Long Patience fall 18 → 8 but do not vanish. This was not traced; likely causes are encounter or battle fuel spent after setting out, or the mercenary's launch rule. Bankruptcies after a skip rise 2 → 5.
  * The trader barely changes; its losses are crew deaths and running out of time.
  * Cost of the preview: about 10% more sim time a campaign for the mercenary, 2% for the prospector (the cautious runs are longer, not slower per day).
* Decision: keep. Stranding is no longer the main way campaigns end; crew deaths are, for every bot but the cautious. Open questions:
  1. A careful player who watches fuel and money and fights only the story jobs now wins three times in four. A human playtest should say whether the story is too easy once the trap is visible. If so, tighten the arc rather than hide the warning.
  2. Trace the mercenary's remaining Long Patience strandings.
  3. Crew wipes (25 to 39 per 60 campaigns) are the next limit on wins.
  4. Still open from the gates round: whether rad shielding Mk II and the reactors are worth buying.

## 2026-12-13: does each environment pairing in the brief pay off? (issue #152)

* Change: observation only. New scenario tests with replays, one per pairing in the design brief’s environment table (`tests/test_env_combos.py`); results tabulated under Environment combinations in `docs/resolution-rules.md`.
* Why: nobody had confirmed that each pairing pays off when set up on purpose, or what it costs.
* Runs compared: scripted plans from a fresh start, default rules with the scenario-test baseline (shots always hit, 2-HP units), each against a control without the setup. The guard bot (`ai`) plans the guard side where its reaction matters.
* Result: seven of eleven pairings pay off for 2 beats and 2 or 3 AP. Gravity off + venting pays off only in a narrow case (the air must run out mid-pull, with the guard near the edge of `vent_reach`). Coolant + shove does not combine: ice only slides runners (M8), so a shoved guard stops after one square. Power cut + torches and coolant + heat have no mechanic. Side finding: the guard bot never moves out of a venting room, even with an open side room to run to, so the trapping test scripts the guard’s escape.
* Decision: no rule change. Candidates for later rounds, one at a time: let a shove slide on ice; teach the guard bot to flee vacuum; decide whether torches and heat stay in the brief.

## 2026-12-13: crew names into missions and replays, and a quick start (issue #156, presentation only)

* Change: `CrewStart` gains a `name` that the campaign fills from the roster, so a mission and its replay carry the crew’s names; `cold-orbit replay view` lists them. The campaign’s end-of-mission banner shows a named roll call with portraits. The crew manifest gains **Quick start**, which randomises the ship and all four cards and signs on in one click.
* Why: issue #156 asks for names that carry through missions, debriefs and replays, and for a creation step that can be skipped in one click.
* Runs compared: none. No rule number changed, and a test checks that the same mission played with and without names produces the same events and that a named replay still verifies.
* Decision: kept. Traits with rule numbers remain a separate, later round.

## 2026-12-13: a crew bot that plans over several turns (issue #151, bots only)

* Change: new crew policy `planner` (`GreedyCrew` with `lookahead=2`, `errands=3`, `final_progress=True`). Errands (`ai/errands.py`) are multi-turn jobs for one unit: walk to where the gravity switch or a power panel can be worked and flip it (engineer), or walk to an interior wall that is a shortcut of more than 4 squares and plant a charge, then step out of the blast (anyone with a charge). Each errand is offered as a candidate; in the two follow-up turns the evaluator rolls out, the unit keeps to its errand instead of advancing, and the bot remembers last turn’s errand. With `final_progress` the distance terms are scored once, on the rollout’s last state, so a detour is not charged after every turn. `score` gains `with_progress`. No rule or number changed; `greedy`, `lookahead` and the other bots are unchanged (60-game `greedy` runs on Repossession and Derelict reproduce the baseline exactly).
* Why: the one-turn evaluator cannot see a switch or a hole that pays off a turn or two later, so batch numbers were blind to gravity, power and charges (2026-12-05 entries above).
* Runs compared: `simulate --no-measure`, crew against guard AI, seeds 0 to 59 on Repossession, Relay, Cold Storage, Derelict and Hollow Vault (held-out map not used). Crew uses of gravity / power / charges summed over the five maps (uses on a causal path to an outcome in brackets), with crew win rate and mean turns:

  | Crew | Gravity | Power | Charges | Win rate (Rep / Relay / Cold / Der / Hollow) | Turns (Rep / Relay / Cold / Der / Hollow) |
  |---|---|---|---|---|---|
  | `greedy` | 30 (6) | 56 (0) | 2 (0) | 97 / 97 / 93 / 98 / 100% | 8.7 / 9.6 / 16.1 / 8.4 / 4.6 |
  | `lookahead` | 29 (11) | 31 (0) | 3 (0) | 95 / 98 / 92 / 98 / 100% | 7.6 / 5.9 / 16.4 / 8.6 / 4.0 |
  | `planner` without errands | 5 (1) | 46 (0) | 8 (0) | 97 / 100 / 95 / 100 / 100% | 10.2 / 7.0 / 11.0 / 8.7 / 3.9 |
  | `planner` | 57 (15) | 140 (0) | 80 (10) | 98 / 97 / 93 / 98 / 100% | 6.7 / 7.5 / 7.8 / 8.6 / 3.8 |

  * Errands, not the longer horizon alone, bring the use: without them the same rollout flips gravity 5 times and plants 8 charges in 300 games.
  * Charges go from almost never to 80 plants. Most are on Derelict (30) and Hollow Vault (27), where they shorten the walk rather than hurt guards, so few sit on a causal path to an outcome.
  * Power is flipped in between half and nine in ten games on Relay, Cold Storage and Derelict but never lies on a causal path to an outcome: the bot cuts the lights without the darkness deciding a fight. Gravity changes contribute in 15 of 57 uses.
  * Win rates do not move beyond noise. Missions get shorter on Repossession (8.7 → 6.7 turns) and Cold Storage (16.1 → 7.8).
  * Cost: about four times the sim time of `greedy` (2 minutes against 30 seconds for the 300 games on 4 workers).
* Decision: keep as a separate policy. Balance numbers still come from `greedy`; use `planner` (or add it to the round panel in a later round) when a change concerns gravity, power or charges. Open questions: why power cuts never pay off (a gap in the scoring, or darkness that is too weak), and whether the panel should switch to `planner` once its cost is acceptable.

## 2026-12-14: kit belongs to whoever carries it (loadouts, round 1)

* Change: new rules E1 and E2. Kit abilities (`grenade`, `slow_grenade`, `decoy`, `breach_charge`, `flashbang`) leave the role lists in `config/default.toml`; `has_ability` grants them to any unit carrying that kit. Each crew member’s kit must fit `kit_capacity = 4`, with `[rules.kit_size]` (a breach charge 2, anything else 1). A `[[crew]]` entry may give its own counts. The campaign outfitter (M6) drops `kits.*.ability` and checks the capacity instead.
* Why: the designer asked for each character’s loadout to be customisable. Role gating made that impossible for anything but the escape item.
* Runs compared: `playtest --quick 0.25 --no-heldout` on the base commit (`runs/loadout-base`) against this change (`runs/loadout-r1`), same seeds.
* Result: every cell identical (win rates, measures and findings); only the config hash differs. The default loadouts fit the capacity (engineer 2, gunner 3, scout 2, leader 2), and no guard role carried kit it could not already use.
* Decision: keep. A gunner who bought a sixth grenade before this change keeps it (capacity is checked when kit is bought, not when a mission starts).

## 2026-12-14: weapons (loadouts, round 2)

* Change: new rule E3. `[weapons.*]` in `config/default.toml` (carbine, shotgun, marksman rifle, sidearm) set a unit’s shot range, accuracy curve and shot noise; a value left out is the `[rules]` one, so the carbine is the old gun. Each role carries `weapon = "carbine"` by default; a `[[crew]]` entry may name another. Shot and banked-shot events carry `weapon`. The guard and crew bots read each unit’s own range. New variant `config/loadouts-mixed.toml` (engineer and leader with shotguns, gunner with a marksman rifle, scout with a sidearm and 2 grenades).
* Why: the designer asked for each character’s loadout, weapons included, to be customisable. Every unit fired the same gun.
* Runs compared: `playtest --quick 0.25 --no-heldout`, same seeds: this change with default loadouts (`runs/loadout-r2`) against round 1 (`runs/loadout-r1`); then `loadouts-mixed.toml` (`runs/loadout-mixed`) against `runs/loadout-r2`.
* Result: with default loadouts every cell is identical. With the mixed loadout the bots do a little worse: win rate 0.911 → 0.871, turns 9.3 → 11.9, timeouts 0.002 → 0.018, swings 0.30 → 0.45; no cell loses 10% with its interval below zero. Cold Storage, the map with the longest sight lines, loses most (greedy 93 → 87%, rusher 90 → 70%). The bots plan shots by range only, so a shotgun leader walks into lanes a carbine would have covered from further back.
* Decision: keep the weapons with default loadouts unchanged. The mixed numbers are a first look, not a balance claim: the bots do not choose weapons or play to their strengths. Open questions: whether the shotgun’s 5-square range is too short for the maps’ room sizes; whether the sidearm’s quiet shot (noise 5) is worth its range in stealth play; and a crew bot that picks its loadout per map.

## 2026-12-14: deeper ship engagements, new craft and battle theatre (campaign rules B1 to B14)

* Change:
  * Rules & engine (`config/campaign/rules.toml`, `src/cold_orbit/campaign/{actions,battle,config,economy,events,state,view}.py`): added `Lock` order (`lock_heat = 1`, `+lock_hit = 0.20`, `+lock_damage = 4` consumed on next `Fire`, cleared on scram); `Jam` breaks an enemy's existing lock *before* simultaneous shots resolve and spoofs simultaneous `Lock`; targeted subsystem fire (`hull`, `drives`, `weapons`, `radiators`) trading `−0.10` hit and `0.65` damage multiplier (rounded up) to disrupt `helm` or `guns` by `−1` for `2` rounds or add `+2` radiator heat (`Brace` halves damage and shields subsystems); gated shots strictly to bands 1–3 (no phantom `CK.SHOT` at Grapple or Clear); raised `max_rounds` 6 → 8.
  * Upgrades (`config/campaign/{rules,system}.toml`): wired `drive2` (`+1` helm), `array` (`+1` sensors), `reactor` (`+1` engines), new `turret` (`+1` guns, sold at Phobos/Drift) and `radiators` (`+1` engines, `+2` battle `heat_max`, sold at Gateway/Phobos/Titan).
  * Enemies, encounters & bots (`config/campaign/{battle,encounters,lore}.toml`, `art/scenes/scenes.toml`, `src/cold_orbit/campaign/bots.py`, `src/cold_orbit/ui/campaign_cli.py`): added `corsair` ("Belt corsair", weight `1.5`) and `drone_skiff` ("Autonomous interceptor", encounter `picket`, weight `1.0`, `board_frames = true`) with scenes and Codex lore; added `lock_bias`, `preferred_target` and placeholder art hints (`silhouette`, `accent`, `weapon_style`); taught `enemy_plan`, `CampaignBot.fight` and `CampaignCLI` (`order` / `yield`) the new orders and targets.
  * Browser UI & graphics (`web/js/battle.js`, `web/js/{sfx,system}.js`, `web/index.html`, `web/style.css`): added 760×252 Canvas 2D tactical theatre with procedural placeholder ship silhouettes showing fitted upgrades, damage/heat state, thruster plumes, weapon styles, lock reticles, jam rings and brace shields; encounter scanner badge; in-place command deck updates; post-round ghost heat bar; three-case range/incoming forecast; scout tactical read; keyboard shortcuts; four-beat animated resolution; post-battle summary; synthesised battle cues and `extraction` battle music.
* Why: the first pass of B1–B12 had only four orders with no setup/counterplay loop, upgrades outside `drive2` did not affect battles, gunship fights ended in ~78–91% standoffs over 6 rounds, and the browser battle dialog was static text with full DOM redraws.
* Forced engagement runs compared (100 seeds per policy against stock *Kittiwake*):
  * `gunship`: `hold+fire` standoffs dropped 78% → 39% (wins 13% → 29%, escapes 9% → 32%); `close+fire` standoffs dropped 46% → 4% (wins 43% → 71%, escapes 13%, boards 12%); `break+jam` escapes rose 38% → 67%; `bot:trader` standoffs 91% → 78%; `bot:cautious` standoffs 90% → 83%; `bot:mercenary` standoff 39% (wins 27%, boards 28%, escapes 6%).
  * `raider_tugs`: `hold+fire` unchanged (89% board, 10% win, 1% escape); `close+fire` 100% board (1.11 rounds); `break+jam` 54% escape / 45% standoff; `bot:trader` 93% board / 6% win / 1% standoff; `bot:cautious` 66% board / 16% win / 14% standoff / 4% escape.
  * `corsair` (new): `hold+fire` 72% win / 15% escape / 11% standoff / 2% board; `close+fire` 97% board / 3% win; `break+jam` 34% escape / 63% standoff / 3% board; `bot:trader` 34% win / 46% standoff / 10% board / 10% escape.
  * `drone_skiff` (new): `hold+fire` 85% win / 15% standoff; `close+fire` 81% win / 18% board / 1% standoff; `break+jam` 94% escape / 6% standoff; `bot:trader` 41% win / 58% standoff / 1% board; `bot:mercenary` 52% board / 35% win / 13% standoff.
* `campaign-sim` runs compared (`--seed 1`, final weights `corsair = 1.5`, `picket = 1.0`):
  * `mercenary` (30 campaigns): campaign wins 4/30 (13.3%) → 4/30 (13.3%); engagements 1.37 → 1.57 per campaign (mean rounds 1.78 → 2.85, hull lost mean 5.1 → 7.5, battle losses 0%).
  * `cautious` (30 campaigns, and 60-campaign check): 30-campaign baseline 25/30 (83%) → 19/30 (63%, 0 battle losses, engagements 0.23 → 0.27, hull lost mean 21.7 → 9.4). The 60-campaign check (`--campaigns 60 --seed 1`) gives 38/60 (63% win rate, 0 battle losses, engagements 0.32/campaign with 26% battle wins and 15.3 mean hull lost; extra losses come from tactical crew wipes shifting from mission seed changes plus `corsair` tribute drains when encountered 19 times). Earlier weights `(2.0, 1.5)` gave 21/30 (70%).
* Decision: keep, numbers provisional. Next: run a 60-campaign baseline vs post-change batch across all four bot profiles, check whether `corsair` tribute should soften slightly (`250 → 200 cr`), and confirm via human browser playtest whether `Lock` / subsystem trade-offs read clearly during gunship and corsair fights.

