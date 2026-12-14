# Campaign rules (version 0.1, all provisional)

The campaign joins missions together: the crew fly their ship around the Solar System, take jobs, trade and deal with whatever they meet on the way, and the roster carries its wounds, deaths and kit from one mission to the next.

Every number lives in `config/campaign/rules.toml` (pydantic model `CampaignRules` in `src/cold_orbit/campaign/config.py`). Bodies and stations are in `system.toml`, colony bases in `bases.toml`, exploration sites and delves in `exploration.toml`, Codex lore in `lore.toml`, factions in `factions.toml`, world traffic in `traffic.toml`, goods in `goods.toml`, encounter cards in `encounters.toml`, enemy ships in `battle.toml` and the story jobs in `arc.toml`. Roles and the founding crew come from the tactical config (`config/default.toml`), so they are defined once.

Like the tactical engine, the campaign is a pure function: `apply(state, action, cc)` clones the state, never mutates its input, and reports every effect as a `CampaignEvent` with `caused_by` links. The only chance is a hash of the hidden campaign seed with named keys (`campaign/rng.py`), so the same choices from the same state always give the same result. The player and the bots see only `campaign/view.py`, which leaves out the seed.

## Travel (T)

* **T1** Every body moves on a Keplerian elliptical orbit around its parent (the Sun if it has none), defined by semi-major axis `orbit` (AU), `eccentricity`, longitude of `periapsis`, `period` (days), initial mean anomaly `phase`, and optional `retrograde` direction. Planet, dwarf planet and comet orbits and periods are real; moon distances are stretched so short hops take a day or two.
* **T2** A course is a straight line from where the ship is to where the destination's body **will be** on arrival, found by fixed-point iteration (`intercept_steps`).
* **T3** Each throttle has a speed in AU per day. A leg takes whole days, at least `min_leg_days`. A hard burn is about twice as fast as cruising.
* **T4** Fuel is `ceil(AU × fuel_per_au)` for the throttle and is paid on departure. No leg can be started without the fuel for it.
* **T5** Days pass one at a time in flight (healing, wages and expiry happen each day, see C5, M7 and J6).
* **T6** The player may disengage autopilot (`Undock`) to leave the current station into free orbital flight, starting at the station's position with its root body's heliocentric Keplerian velocity. Autopilot can be re-engaged from free space (`Travel`) to plot an intercept to any station.
* **T7** In manual flight (`FlyStep`, up to `fly_step_max_days` per step), the ship moves under Newtonian gravity from the Sun (`solar_mu`) and massive planets (`mass_solar`, softened by `gravity_softening`), integrated with symplectic Velocity Verlet (`fly_substeps` substeps per day).
* **T8** Manual thrust accelerates the ship up to `manual_thrust` AU/day² (multiplied by `manual_burn_mult` on a hard burn and by drive upgrades), burning `manual_fuel_per_dv` fuel per AU/day of delta-v. When fuel reaches 0, the ship coasts ballistically.
* **T9** From manual flight, the ship may dock (`Dock`) at any station within `dock_range` AU whose relative speed is at most `dock_max_speed` AU/day, provided docking is not refused (F2).
* **T10** Whole days crossed in manual flight run daily ticks (T5) and roll encounters every `segment_days` days based on the ship's region (E1, E2). Flying within `sun_crash_au` AU of the Sun destroys the ship.

## Encounters (E)

* **E1** Every `segment_days` days of a leg (not on the arrival day), one roll decides whether something happens.
* **E2** The chance depends on where the ship is that day: `danger.faction` within `faction_space` AU of a body with a faction's station, `danger.belt` between `belt_inner` and `belt_outer` AU from the Sun, otherwise `danger.open`. Faction space wins over the belt. The course preview shows these numbers as an expected count of encounters.
* **E3** The card is picked by weight among those allowed in the region. Patrol cards depend on reputation with the region's faction: inspections at `hostile_rep` or above, gunships below. A choice can need credits, cargo or a fit crew member of a role.
* **E4** A checked choice succeeds with its base chance, plus `role_bonus` if a fit crew member of its role is aboard (and `veteran_check_bonus` if they are a veteran, C9), plus the ship's evade bonus if the check allows it. The chance is shown before choosing.
* **E5** Rolls hash the campaign seed with the leg, segment and choice, so a choice's result is fixed but unknown until made.
* **E6** An outcome can change credits, fuel, hull, cargo and reputation, cost days, or wound crew. A wound hits a fit crew member; with none fit, a wounded one dies. A hull at 0 loses the campaign.
* **E7** Some choices board a ship: a tactical mission starts with the roster, and a win pays the card's reward. The flight continues after the debrief. When the enemy boards the player's ship instead (`board_defend = true`: raider tugs grappling in an engagement, letting raiders dock, the beacon trap and grapples on the hull), the mission is a defence on the `kittiwake` map: the crew hold the helm (tactical rules O8 and O9). Boarding someone else's ship (the gunship, the silent freighter, the monolith) stays a normal mission on `derelict`.
* **E8** Some choices start a ship engagement (B1 to B14) instead of a single check. The flight continues when it ends.

## Ship engagements (B)

A fight with another ship is a short battle of a few rounds, planned like a tactical turn: both ships choose in secret, then both plans resolve at once. The skill is reading what the enemy wants (to grapple you, or to shoot you from range), breaking its target lock, picking off key systems, and timing your burns and shots around your reactor heat. Numbers are in `[battle]` in `rules.toml`; enemy ships are in `battle.toml` (`ShipProfile`). The code is `src/cold_orbit/campaign/battle.py`.

* **B1** An outcome with `battle` (a ship id) starts an engagement. While it is on, the only actions are `BattleOrder` and `Yield`.
Campaign bots decide whether to start an engagement from the campaign view only: each encounter choice that starts one exposes the enemy's hull, helm, guns, engines, sensors, starting range and preferred bands, and the ship view exposes the player's station ratings (B5). A bot scores the fight from its hull share, fuel and rating edge plus a taste for fighting that depends on its style, so mercenaries and prospectors often fight, traders sometimes do, and cautious bots mostly run or pay.

* **B2** Range has four bands: 0 Grapple, 1 Close, 2 Medium, 3 Long. The ship's profile sets the starting band. Both ships start cold (heat 0).
* **B3** Each round both sides choose one manoeuvre (`Close`, `Hold`, `Break`), one order (`Fire`, `Lock`, `Jam`, `Brace`, `Vent`), and—when firing—a target (`hull`, `drives`, `weapons`, `radiators`; default `hull`), in secret. Manoeuvres resolve first, then EW jamming breaks existing locks, then shots, new locks and reactor heat resolve.
* **B4** Range change: Close and Close −2; Close and Hold −1; Hold and Hold 0; Break and Hold +1; Break and Break +2. Close against Break is a helm contest: the higher helm rating moves the range one band its way, and a tie leaves it where it is. Range never goes below Grapple.
* **B5** The crew man four stations: Helm (leader), Guns (gunner), Engines (engineer) and Sensors (scout). A fit crew member rates `rating_fit`, a wounded one `rating_wounded`, and a dead one 0. A fit veteran adds `veteran_station_bonus` (C9). Augments in `[battle.augments]` add 1 to their wearer's station: wired reflexes for the helm, an optic link for sensors. Upgrades with `helm` (`drive2`), `guns` (`turret`), `engines` (`reactor`, `radiators`) or `sensors` (`array`) add to their stations even if a post is empty. Active `drives` or `weapons` disruptions subtract `disrupt_penalty` from `helm` or `guns` (clamped at 0). Enemy ships have fixed base ratings subject to the same disruptions.
* **B6** Shots only resolve at bands 1 to 3 (never at Grapple or beyond Long). `Fire` rolls once (`roll(seed, "battle", leg, segment, round, side)`). Its chance is `hit[band]` plus `guns_per` per guns point, minus the target's evade upgrades (E4), plus `lock_hit` if firing with an active lock, minus `subsystem_hit_penalty` when aiming at a subsystem instead of `hull`, minus `jam` and `sensors_per` per sensors point if the target jams, plus `vent_exposure` if the target vents, clamped between 0 and 1. Base damage is `damage[band]` plus `lock_damage` if locked; subsystem shots deal `subsystem_damage_mult` of that (rounded up), and `brace` halves the final damage (rounded up).
* **B7** Heat: `Fire` adds `fire_heat`, `Lock` adds `lock_heat`, `Jam` adds `jam_heat`, and `Close` or `Break` adds `burn_heat` and burns `burn_fuel` fuel. `Vent` removes `vent` plus the engines rating, and a ship that vents cannot burn: its manoeuvre is `Hold`. Every ship loses `passive_cool` each round. A ship with too little fuel for a burn can only hold.
* **B8** A ship above its `heat_max` ceiling at the end of a round scrams: it loses `scram_hull` hull, drops any active target lock, and its next round is `Hold` and `Vent` whatever it planned. The player's `radiators` upgrade adds `heat_max` to the *Kittiwake*'s scram ceiling.
* **B9** With a fit scout the player sees the enemy's exact heat and the order it gave last round; without one, its heat shows only as cool, warm (above `heat_warm`) or hot (above `heat_hot`). The enemy's last manoeuvre, hull, effective station ratings, active target locks, active disruptions and preferred range bands are always shown. Its coming plan never is.
* **B10** At the end of a round the engagement ends, checking in this order: the player's hull at 0 loses the campaign (E6); the enemy's hull at 0 gives the profile's `win` outcome; range past Long gives `escape`; range at Grapple gives `board` (usually a tactical mission, E7); after `max_rounds` (8) rounds, `standoff` (the enemy breaks off).
* **B11** Instead of giving orders the player may `Yield` and take the profile's `surrender` outcome.
* **B12** An enemy plans with a fixed, seeded policy (`enemy_plan`). It closes to the bands it prefers (`preferred`) and chases a ship breaking away at the edge of them, breaks away below `flee_below` of its hull, vents at `vent_at` heat, jams a player's active lock before it can land, locks on with `lock_bias` when at range or after enemy jamming, fires at `aggression` (and preferentially cashes in a lock or exploits a venting ship), aims at `preferred_target` when close, and braces or jams if fired upon. With chance `wander` it picks a different manoeuvre. It reads only what the player's ship shows: range, locks, venting, its own state and the player's last manoeuvre and order. Profiles in `battle.toml` include `raider_tugs`, `gunship`, `corsair` and `drone_skiff`.
* **B13** Target lock and EW (`Lock` / `Jam`): `Lock` acquires a target lock for the next `Fire`, unless the opponent jams on the same round (spoofed). Firing in range consumes the lock whether the shot hits or misses. If a ship already holds a lock when the opponent chooses `Jam`, the jammer breaks that lock *before* simultaneous shots resolve.
* **B14** Subsystem targeting: a hit aimed at `drives` or `weapons` disrupts that system (`helm` or `guns`, respectively) by `disrupt_penalty` for `disrupt_rounds` (resolved before decrementing old disruptions each round); a hit aimed at `radiators` adds `radiator_heat` to the target's heat before scram checks. `Brace` blocks subsystem disruption and radiator heat spikes on top of halving hull damage.

## Factions and reputation (F)

* **F1** Four factions each hold some stations. Reputation with each runs from `rep_min` to `rep_max` and starts at the faction's `start_rep`.
* **F2** Below `dock_rep`, a faction's stations refuse to deal: no course can be set to one, and a ship already docked gets no services there.
* **F3** Below `hostile_rep`, a faction's patrols are hostile (gunship cards replace inspections).
* **F4** Prices at a faction's stations change by `rep_price` for every 100 points of reputation: better standing, lower prices.
* **F5** Contracts raise reputation with the client and lower it with the target (J5).

## Money and the ship (M)

* **M1** The campaign starts with `start_credits` and `start_fuel` at `start_station`.
* **M2** A station with a market trades the goods it lists, at the good's base price times the station's multiplier. The multipliers are a published guide that every player can see.
* **M3** Each price drifts within ±`price_drift`, changing every `price_period` days. A station buys at `sell_spread` below its selling price.
* **M4** The hold carries `cargo_max` units of goods.
* **M5** Repairs cost `repair_price` per hull point; fuel costs the station's `fuel_price` per unit, with drift (M3) and reputation (F4).
* **M6** An outfitter sells grenades, slow grenades, decoys, breach charges and flashbangs (`kits`: price, most a crew member can carry of each), escape items (`item_price`, one per crew member) and weapons (`weapon_prices`: shotgun, marksman rifle and sidearm; tactical E3; the carbine is not sold). Any crew member may carry any kit, as long as it fits their kit capacity (tactical E1). A purchase goes either to a crew member or into the ship's locker (C10); a weapon bought for a crew member sends the one they carried to the locker.
* **M7** Every `wage_days` days, each living crew member is paid `wage`, in flight or docked.
* **M8** If cash debt passes `debt_limit`, the creditor takes it over (U10); after a skip (U11) nobody does, and the campaign is lost. The campaign is lost if the ship is docked where it cannot afford fuel to reach any other station and has no job to do there.
* **M8a** (preview, not a rule) Every course says whether the ship would still have a way out on arrival: the fuel left after the leg and its strains, and the credits left after the wages due on the way plus the pay of jobs held there, are put through the M8 check at the destination. The browser course card and the terminal route list warn of a one-way trip; nothing stops the player flying it. Campaign bots do not fly a one-way course (bot policy in `campaign/bots.py`).
* **M9** A shipyard fits the upgrades it lists: more hull (`plating`), fuel (`tanks` Mk I–III) or cargo (`pods`), faster drives (`drive` Mk I–II, adding helm in engagements), an evade jammer (`ecm`), a volatile-skimming scoop (`scoop`), a deep-space survey array (`array`, adding sensors in engagements), a fire-control turret (`turret`, adding guns), a radiator bank (`radiators`, adding engines cooling and raising battle `heat_max`), or protection from strains (`shielding` Mk I–II, `whipple`, `sunshade`, `reactor` Mk I–II; R3, with Mk I adding engines cooling). Some upgrades are a later tier of another and need it fitted first (R6).

In the browser, docked services can also be reached by walking the station's colony base (`bases.toml`, a station's `base` in `system.toml`). This is presentation only: each place opens the same dock panel and changes none of the rules above.

## Contracts (J)

* **J1** A station with contracts offers up to `contracts_per_station` jobs, renewed every `contract_period` days, at most one per site. A job's site is another station whose faction is not the client's, and its map is one of that station's maps.
* **J2** A job must be done by its deadline: the cruise time from offer to site plus `contract_days`. At most `max_jobs` are held at once.
* **J3** Pay is `contract_pay + AU × contract_pay_per_au`, rounded to 10.
* **J4** A share `alert_share` of jobs are guarded by alert guards (`ai:alert`) and pay `alert_pay` times more.
* **J5** A won job pays, adds `contract_rep_gain` with the client and takes `contract_rep_loss` from the target.
* **J6** A lost or expired job costs `contract_fail_rep` with the client.
* **J7** Side jobs (tactical rules O3 to O5) pay on top of the contract, won or lost, if the crew member responsible came back by themselves: `cache_pay` for each salvage cache carried out and `transmitter_pay` for the transmitter job. A crew member carried out under C7 brings nothing back. Boarding missions and contested exploration drops pay side jobs too.

## The crew (C)

* **C1** The roster has one post per role, filled at the start from the tactical config's crew with their loadout (their `[[crew]]` entry, or their role's weapon and kit). A post's id is the tactical unit id. The player may name the ship and each crew member and choose a portrait and a background line on the crew manifest; these are presentation only and change no rule. Blank or missing choices keep the defaults (the first name per role in `crew_names`, and `ship_name`), which is what bots and the terminal campaign use. A mission's crew carries each name (`CrewStart.name`) into the tactical game and its replay, where `cold-orbit replay view` lists the crew by name; no rule reads it.
* **C2** Wounded crew start a mission wounded (fewer AP, tactical rule T1); dead crew stay dead.
* **C3** The player chooses who goes on a mission. By default everyone alive goes.
* **C4** After a mission, each crew member who went keeps their status, weapon, kit and escape item as the mission left them. A unit ejected into space counts as dead, and a dead crew member's weapon and kit are lost with them.
* **C5** A wound heals after `heal_days`, or at once in a medbay for `medbay_price`.
* **C6** A dead crew member's post can be filled at a station that is hiring, for `hire_price`. The new crew member brings a `hire_weapon` (a sidearm) but no kit, no escape item and no augments (U5).
* **C7** If anyone who went on a mission comes back, each crew member killed in it is carried out alive with chance `recover_chance`, wounded and taking twice as long to heal.
* **C8** The player can withdraw from a campaign mission at any time. Crew in the extraction room get away as they are; anyone outside it is left behind and counts as dead. The mission is lost, and nobody is carried out (C7 does not apply).
* **C10** The ship has a locker for weapons, escape items and kit nobody is carrying. `Equip` sets one crew member's loadout (weapon, escape item and each kit count) by swapping with the locker. `EquipAll` does the same for several crew members at once, drawing on the locker and on what they give up, so two of them can swap weapons. Both are free and need no station: they are allowed in flight, docked, and while a mission waits to be played, when they change the loadout the waiting mission's crew go in with. A crew member always carries exactly one weapon, and their kit must fit their kit capacity (tactical E1) and each kit's `max`. In the browser, the loadout screen opens from the mission briefing (**Loadout…**) and from the crew tab; in the terminal, `equip` and `loadout`.
* **C9** A crew member who survives `veteran_missions` missions earns veteran standing. While fit, a veteran adds `veteran_check_bonus` to encounter and delve role checks for their role (E4) and `veteran_station_bonus` to their station rating in ship engagements (B5). A new hire in a dead crew member's post (C6) starts at zero missions.

## Reach (R)

The crew start in the Earth–Luna system, and the rest of the Solar System is open from day 0, but far places wear an unprepared ship down. Jump gates (G) shortcut the crossing to Jupiter and Saturn once the story opens them, but strains still apply around the outer planets themselves. Each region beyond the inner system has a strain, and the ship upgrades that cancel the strains are sold at shipyards further and further out, so the ship is fitted out step by step on the way to Saturn and beyond. Numbers are in `[strains.*]` and `[upgrades.*]` in `rules.toml`; which shipyard sells what is each station’s `upgrades` in `system.toml`. The code is `strains_at` (`orbits.py`), `strain_day` and `strain_preview` (`economy.py`) and `strain` (`travel.py`).

* **R1** A strain is the cost of a day spent in a region. Its region is any combination of: closer to the Sun than `inside_au`, at or beyond `outside_au` from the Sun, and within `radius_au` of the body `near_body` (moon distances are the stretched ones of T1). A point must pass every test given.
* **R2** At the end of every day spent outside a dock (autopilot or manual flight, local orbit, or days lost to an encounter), each strain whose region holds the ship’s position that day costs `hull_per_day` hull and `fuel_per_day` fuel. A docked ship is sheltered. Strains stack.
* **R3** Each strain names a `trait`. Every fitted upgrade with that trait multiplies the strain’s rates by its value: 0 cancels it, 0.5 halves it. A fractional rate is spread over days without chance: day *d* costs ⌊rate × (*d* + 1)⌋ − ⌊rate × *d*⌋, so a rate of 0.5 costs 1 every other day.
* **R4** A hull worn to 0 by a strain loses the campaign (E6). Fuel drained by a strain stops at an empty tank; an autopilot leg still arrives (its fuel was paid on departure, T4), but a ship in manual flight then coasts (T8).
* **R5** The course preview (T2 to T4) shows the strains on the way and the hull and fuel they will cost, sampled day by day along the straight course, and warns when the hull would not survive or the tank would run dry. The ship panel shows which strains the fitted upgrades cancel or ease.
* **R6** An upgrade with `requires` can only be fitted once that upgrade is fitted.

Starting strains (all provisional):

| Strain | Region | Cost a day | Eased by | Cancelled by |
|---|---|---|---|---|
| Solar heat | inside 0.45 AU | 3 hull | | Sunshade (Gateway) |
| Belt debris | 2.1 to 3.3 AU | 1 hull | | Whipple shield (Gateway, Phobos) |
| Jovian radiation | within 0.6 AU of Jupiter | 4 hull | Rad shielding Mk I (Phobos) | Rad shielding Mk II (Callisto, Titan) |
| Outer cold | beyond 4 AU | 1 fuel | | Fission reactor Mk I (Vesta, Callisto) |
| Deep cold | beyond 15 AU | 2 fuel | | Fission reactor Mk II (Titan) |
| Cosmic rays | beyond 15 AU | 2 hull | Rad shielding Mk I | Rad shielding Mk II |

The base tank holds `fuel_max` = 60 and the ship starts full (T4, M1), so the first legs fit the tank but the outer planets do not: a straight leg from Tycho to Drill 9 costs about 50 fuel before the outer cold takes its share. Longer range comes from Drop tanks Mk I to III, which add 60, 60 and 80 (Gateway and Phobos, Phobos and Vesta, Callisto) and more speed from Tuned drive Mk II (Vesta, Titan).

## Jump gates (G)

The outer planets are a long way off without warp technology: at cruise, Jupiter is about a month from Earth and Saturn two, before the strains take their share (R). The machine minds left jump gates from Gateway Ring to the outer planets, and they open them as the story moves on. A gate is a shortcut, never a wall: the slow way round stays open from day 0. Gates are `[gates.*]` in `system.toml`; the code is `campaign/gates.py`.

* **G1** A gate links two stations (`ends`) both ways. It is shut until `opens_after` arc stages have been won (Q2); winning that stage announces it (`gate_opened`).
* **G2** Docked at either end of an open gate, `Jump(gate)` pays the gate's `fuel` and its `toll` (moved by reputation with the station the ship leaves, F4), spends `days` days and docks at the other end. Those days tick as usual (T5: wages, healing, loans, Q4), but the ship is inside the gate, so no strain (R2) and no encounter (E1) reaches it.
* **G3** A jump is refused if this station will not deal with the ship, if the far end would refuse it (F2), or if the ship is short of the fuel or the toll. An open gate the ship can afford counts as a way out for the stranding check (M8).
* **G4** The dock view lists the gates at the station, open or shut, with what a jump costs today and the story job that opens a shut one.

Starting gates (all provisional):

| Gate | Ends | Opens after | Days | Fuel | Toll |
|---|---|---|---|---|---|
| Jovian | Gateway Ring, Callisto Ice Works | Cold Ledger | 3 | 6 | 300 cr |
| Saturnian | Gateway Ring, Titan Port | Static on the Line | 4 | 8 | 400 cr |

Campaign bots use a gate, or fly to its near end, when that route beats the cruise to their goal by at least `GATE_MARGIN_DAYS` (bot policy in `campaign/bots.py`, not a rule).

## Chrome and debt (U)

Augments are what the setting calls chrome: bionic and neural upgrades, almost always bought on credit. Cash debt past the limit also ends up with a creditor (U10), which a crew can skip out on at a Free Port (U11). What each one does in a mission is tactical rule U1 to U4 ([`resolution-rules.md`](resolution-rules.md#augments)). Numbers are in `rules.toml` (`augments`, `augment_slots`, `loan_*`, `debt_*`, `skip_*`); which clinic fits what is each station's `augments` list in `system.toml`.

* **U5** A station with a `clinic` fits the augments it lists, at the augment's `price` moved by reputation (F4). A crew member carries at most `augment_slots` augments, one of each, for good: they cannot be removed or sold. A dead crew member's augments are lost, and a new hire in the post (C6) has none.
* **U6** Instead of paying, the player can finance an augment through the station's faction: nothing is paid now and the faction is owed the price plus `loan_fee`. The faction lends only at reputation `loan_rep` or above, and never beyond `loan_cap` owed in all. Each faction keeps one balance.
* **U7** Every `loan_days` days from the first loan, the lender collects an instalment of `loan_instalment` (or what is left) from credits, wherever the ship is, docked or in flight. The player can also repay any amount early at any station that will deal with them. A paid-off loan is closed; the next loan starts a new schedule.
* **U8** If credits are below the instalment, it is missed: the balance grows by `loan_missed_fee` of itself, but never above `loan_missed_cap` (a balance already above it gets no fee), and reputation with the lender falls by `loan_missed_rep`. Enough misses take a faction below `hostile_rep` (F3: gunships) and then `dock_rep` (F2: no docking). Faction loans are separate from cash debt (M8) until the creditor takes it over (U10), and owing a faction never ends the campaign by itself.
* **U9** After `loan_repossess` misses in a row the lender's collectors take back the last augment it financed that a living crew member still carries, wherever the ship is. The wearer is wounded (C5), its price (without the fee) comes off the balance, and the count of misses starts again. With nothing left to take back, the debt just grows.
* **U10** When wages take cash debt past `debt_limit`, the `debt_creditor` faction clears it: credits go to 0 and the debt plus `debt_fee` of it is added to what the crew owe that faction, starting a schedule (U7) if none is running. The creditor ignores `loan_cap` and needs no reputation. From then on it is a loan like any other (U7 to U9), with nothing financed to take back. Without a `debt_creditor`, cash debt past the limit loses the campaign.
* **U11** Docked at a station of the `skip_faction` that will deal with them, a crew that owes the creditor anything can skip out on it, once a campaign. The creditor's balance is wiped, augments it financed stay where they are, and reputation with it is set to `skip_rep` (by default below `dock_rep`: its stations refuse the ship (F2) and its patrols are hostile (F3)). From then on the creditor covers no more cash debt (U10 no longer applies), so going past `debt_limit` again loses the campaign. Any cash debt (negative credits) is cleared as well, so credits start again at 0 or what the crew hold. The skip is refused while the next arc job (Q1) is offered at one of the creditor's stations and not yet taken, so a skip cannot cut the story off.

## The arc (Q)

* **Q1** The story is a list of jobs (`arc.toml`), each offered at one station once the previous one is done. It stays on offer until taken and has no deadline.
* **Q1a** The arc widens the crew's reach one region at a time: Cold Ledger is at Gateway Ring over Earth, a short hop from Tycho, so the opening needs no fuel for strains and meets no encounters. Later jobs lead out to Mars, the belt, Jupiter and Saturn.
* **Q2** Winning the current arc job moves the story on.
* **Q3** Losing an arc job puts it back on offer.
* **Q4** Finishing the last arc job wins the campaign. It is lost if the whole crew is dead, the hull breaks, the ship is stranded (M8), debt passes the limit after a skip (M8, U11), or `max_days` pass.

## Orbital survey and exploration (S)

* **S1** Any surveyable body (`surveyable = true` in `system.toml`; all rocky worlds, moons, dwarfs, rings, hulks and comets, excluding the Sun and gas/ice giant cores) may be targeted by `Orbit(body, throttle)` from a station, another orbit, or manual flight (`T9` capture). Entering orbit around the ship's current body costs 0 days and 0 fuel.
* **S2** Each surveyable body has `sectors` (6) longitude sectors and `site_slots` fixed sites procedurally generated once from `(seed, body_id)` via `config/campaign/exploration.toml`. Sites never respawn; once cleared they remain marked cleared for the entire campaign.
* **S3** Local orbit advances in **6-hour Watches** (`watches_per_day = 4`). Each watch advances the ship's sector by 1 and rotates any active `orbit_hazard` arc (`radiation`, `plume`, `solar`, `shear`, `patrol`) by 1 sector. Every fourth watch wraps to 0 and runs the daily tick (`T5`).
* **S4** `Survey("drift")` costs `drift_watches` (1 watch) and 0 fuel; it narrows hidden telemetry signatures (`THM`, `EM`, `MAS`) inside the ship's high-orbit sensor arc (`3 + sensor_arc` sectors) from a 2-sector blur to an exact sector.
* **S5** `Survey("skim", sector)` costs `skim_scan_watches` (1 watch) and `skim_scan_fuel` (2 fuel) to dip into low orbit, pinpointing sites in that sector (applying `hazard_hull × hazard_mult` if the sector is swept by an orbital hazard). `Survey("probe", sector)` spends 1 expendable survey probe (`probe_price`, up to `probe_max`) to pinpoint safely in 0 watches with zero hazard damage. A hazard-free skim or probe unlocks flank insertion (`entry = "flank"`).
* **S6** `SkimFuel(sector)` costs `refuel_watches` (2 watches) and 0 fuel over volatile-rich worlds (`skim_fuel > 0`), requiring either a fitted `scoop` upgrade (full yield) or a fit engineer (`engineer_skim_ratio` yield). Active hazards in the skimmed sector damage the hull.
* **S7** `ExploreSite(slot, entry, crew)` costs `excursion_watches` (2 watches) and `excursion_fuel` (2 fuel) on a pinpointed site. Uncontested sites open a multi-stage **Expedition Delve** card chain (`delves` in `exploration.toml`); contested sites launch a tactical mission with world-physics and orbital-recon overrides (`Mission.env`).
* **S8** Exploration leads (`BuyLead` at stations, delve discoveries, or tactical mission intel) reveal the body and exact sector of a real undiscovered site seeded in the campaign.
* **S9** Pinpointing or clearing every site on a body compiles an orbital survey chart (`charts`). `SellCharts` at any friendly station sells compiled charts for `chart_base_pay + AU × chart_au_pay` credits (rounded to 10) and `chart_rep` reputation per chart.
* **S10** Contested sites beyond `outer_frame_au` (15 AU) are guarded by **Machine-Mind Security Frames** (`frame` / `frame_breacher` roles, tactical rule V6). Salvaged pre-Singularity **Sealed Vacuum Chassis** bionics grant the same `sealed` trait to a living crew member.

## World traffic (W)

The Solar System is busy: freighters, ore haulers, liners, couriers and patrol cutters fly between the stations, tugs and shuttles circle them, and crews pass through the colony bases. Traffic is **presentation only**. It is a pure function of the hidden campaign seed and the day, nothing of it is stored in the campaign state, no action changes it and no rule reads it: encounters are still rolled by E1 to E3 and prices still drift by M3. Numbers and word lists are in `config/campaign/traffic.toml` (`Traffic` in `src/cold_orbit/campaign/config.py`); the code is `src/cold_orbit/campaign/traffic.py`.

* **W1** Lanes join every ordered pair of stations that sell fuel. A lane's weight is the two stations' `traffic` weights (`system.toml`, default 1), times the class's `same_faction` factor when both belong to one faction, divided by (gap + `distance_scale`) ^ `distance_power`, where gap is the difference between the two stations' heliocentric orbits in AU. A class with `needs` only uses stations offering one of those services, and a `same_faction_only` class (patrols) only lanes within one faction.
* **W2** Each lane class has a `fleet` of named craft. A craft starts `warmup_days` before the campaign at a port picked by the weight of the lanes out of it, and its faction is that port's. It then flies voyage after voyage: it picks a lane out of the port it is in by weight, lays over `layover_min` to `layover_max` days, and flies a straight intercept course (as T2) at its class speed times 1 ± `speed_spread`/2. A freighter or hauler carries the good it may carry whose price multiplier rises most from origin to destination; other classes carry their fixed `cargo`.
* **W3** Local classes put `per_station` craft round each port's body, circling it on the map.
* **W4** Between voyages a craft's crew are in port, and up to `crowd_max` of them walk round the station's colony base. Each craft keeps the same crew member from voyage to voyage. Residents of a base walk round their room, the whole base or stand still (`wander` in `bases.toml`).
* **W5** A station board lists arrivals and departures within `board_days` of today; the page is sent the flights up to `lookahead_days` ahead.
* **W6** The news holds the last `news_days`: arrivals and departures of the classes with `news_arrive` or `news_depart`, the largest price move at each market when prices change (M3) if it is at least `market_news_min`, and, in flight, chatter from craft within `chatter_au` of the ship.
