# Design brief

This is the brief the sandbox was built from, kept up to date as decisions are made. Every number is provisional and lives in `config/default.toml`.

## Purpose

A mechanics sandbox for Cold Orbit, a turn-based tactics game. Its main job is to let us design, test and tune the core gameplay loop until we are confident it is fun. It is not the game: the art is placeholder and there is no final engine here. A first campaign layer (flying the Solar System between missions) is in scope so that we can test whether missions hold up when their results carry over.

## The game in brief

Cold Orbit is a tactics game set in a colonised Solar System. The player commands a crew of four mercenaries. The hook is that the environment is a weapon: vent a room by breaking a window, cut the power, switch off spin gravity so grenades drift. The signature moment is a plan paying off, with four crew moves clicking together. Skill should come from planning and timing, not reflexes or luck.

Core loop for one turn:

1. **Listen:** read noise markers and last known positions
2. **Plan:** give all four crew their actions
3. **Commit:** both sides act at once
4. **Watch:** the chain resolves
5. **Adapt:** deal with damage, new openings and new clues

## Setting

A post-Singularity Solar System, about a century after machine minds woke up. Nobody agrees on what happened then, and the minds still run the reactors, the banks and the trade lanes without explaining themselves. People kept up by augmenting: bionic limbs, wired reflexes, neural lattices. Upgrades are common and almost always bought on credit, so debt is the system’s real currency. The tone is cyberpunk in cold, dark places: chrome and old money, worn-out ships, people a long way from help.

* **Inner Compact** (Earth, Luna, Venus): old money run by minds older than any human board; holds most of the system’s debt.
* **Ares Directorate** (Mars, Mercury): builds the ships everyone flies; secretive about its fleet.
* **Belt Free Ports** (Ceres, Vesta, the Jovian stations): trade with anyone, including black-market chrome and pirated minds.
* **Ring Miners’ Union** (Callisto, Titan, Saturn’s rings): cuts the system’s ice; poor, proud, tired of being bought.
* **The *Long Patience***: a colony ship with eleven thousand sleepers and a mind to watch them, silent for forty years.

The prologue narration ([`intro-narration.md`](intro-narration.md)) is the player’s first sight of this. Chrome is now in the rules: clinics fit augments (mag-boots, sub-dermal air tanks, optic links, wired reflexes) that bend the tactical rules (U1 to U4 in [`resolution-rules.md`](resolution-rules.md)), and the campaign lets the player finance them through a faction, which then collects whether or not the crew can pay (U5 to U9 in [`campaign-rules.md`](campaign-rules.md)). The aim is the setting’s hook as a choice: chrome now, debt later, and a reason to take the dangerous alert-guard jobs that pay more.

## Rules (version 0.1, all provisional)

### Turns and timing

* A turn has three beats, resolved in order
* Each unit has two action points (AP)
* Actions: move (run 3 squares standing, sneak 2 crouched, crawl 1 prone), change stance, use kit, shoot, interact, wait
* Stance trades speed for stealth: sneaking and crawling are silent, a crouched or prone unit behind a low wall is hidden from that side, a prone unit is only seen up close and shrugs off blasts
* The player places each action on a beat, so timing is the main skill
* Both sides plan secretly, then all actions on the same beat resolve simultaneously
* One source of chance: shots at units roll to hit, worse at long range and better after aiming. Everything else is deterministic, and the same plans from the same state always give the same result (the dice come from a hidden game seed)

The detailed order of resolution and every conflict rule is in [`resolution-rules.md`](resolution-rules.md).

### Information

* Each side sees only what its units can see (line of sight on the grid)
* Running, drilling, doors and shots create noise markers that show a rough area, not an exact square
* An enemy that drops out of sight leaves a last known position
* The scout can listen (reveal noise in a wider radius) or plant a decoy (a fake noise source)

### Environment

These rules apply to crew, guards and loose objects alike. Unplanned combinations depend on that.

| Change | Effect | Should combine with |
|---|---|---|
| Gravity off | Units and objects keep moving until they hit something | Shoves, grenades, venting |
| Window broken | Loose things are pulled towards the breach; the room loses air | Gravity off, sealed doors |
| Door sealed | Blocks movement and air | Trapping, protecting from a breach |
| Power cut | Darkness cuts sight range, so sound matters more | Torches, decoys |
| Coolant pipe broken | Fog blocks sight, ice makes floors slide | Heat, shoves |
| Ice dust released | Hides movement, ignites if the air allows | Sparks, grenades |

### Crew

| Role | Abilities |
|---|---|
| Engineer | Switch gravity, power and doors at a control point; one breach charge that blows a hole in a wall a beat after it is planted (a gap between rooms, or a hull breach that vents the room) |
| Gunner | Banked shots (ricochet off walls), slow grenades (detonate a beat later) |
| Scout | Listen, tag an enemy, plant decoy |
| Leader | Conditional command: shift one ally’s action to another beat if a condition is met during the turn; two flashbangs that stun everyone in sight of the flash for two beats, so the crew can storm a room (rules F1 to F7) |

Decision record: the leader’s ability was ambiguous in the original brief (“move one ally’s action to a different beat”). We chose a conditional trigger set at plan time (rules L1 to L4), which keeps resolution a pure function of the two plans, alongside paired heist cues (`SyncOrder`, rules L5 to L7) that grant aim and cover-piercing bonuses when allied roles coordinate in sequence.

### Harm

* Every role starts with a hit-point pool (`hp` in `[roles.*]`; default 3 for crew, 1 for patrollers and breachers, 2 for suppressors): each uncovered hit removes 1 HP, wounding the unit at 1 HP (−1 AP from the next turn) and killing it at 0 HP
* A unit next to cover facing the shooter is pinned instead (one AP fewer next turn) and loses hit chance; flank it, bank a shot, use a grenade or exploit a heist cue to wear it down
* Each crew member carries one escape item: breach seal, tether, smoke or medical foam

### Test mission: Repossession

A mining station in Saturn’s rings.

* 20 × 14 grid
* Rooms: dock, corridor, crew quarters, drill control, airlock
* Objective: start the drill console in drill control (by default, completing the objective wins at the end of the turn; switching `extraction = true` also requires returning survivors to the dock)
* Four crew against six guards
* Drill control opens only off the crew quarters, so the crew must cross a guarded room
* One gravity switch, three windows, five sealable doors
* Target length: 10 to 15 minutes of human play

The map is defined in `maps/repossession.toml`.

## Campaign layer

Between missions the crew fly their ship, the Kittiwake, around the Solar System. The detailed rules are in [`campaign-rules.md`](campaign-rules.md); every number is in `config/campaign/`.

* **The system map:** real planets, moons and the asteroid belt, moving on their orbits day by day. Eleven faction stations belong to four factions—the Inner Compact (Earth, Luna, Venus), the Ares Directorate (Mars, Mercury), the Belt Free Ports (Ceres, Vesta, Ganymede) and the Ring Miners’ Union (Callisto, Titan, Saturn’s rings)—plus one derelict ship nobody owns (twelve stations in all).
* **Flying:** the player plots a straight intercept course to where a station will be on arrival. Cruise is cheap; a hard burn is about twice as fast and burns more than twice the fuel. Planets keep moving while the ship flies.
* **Encounters:** every few days in flight something may happen, more often in the belt and near patrolled stations. Each encounter is a card with choices (fight, run, pay, help, board) and shows the chance of anything left to luck. Some choices board a ship and start a tactical mission.
* **Ship engagements:** choosing to fight raiders or a gunship starts a short battle (rules B1 to B12). Each round both ships secretly pick a manoeuvre (close, hold, break away) and an order (fire, jam, brace, vent). Range decides who boards whom and who gets away; reactor heat forces a rhythm of firing and venting, and a venting ship cannot burn, which is the opening to catch or lose it. The crew man the helm, guns, engines and sensors, so a wounded gunner shoots worse and a dead scout leaves you blind to the enemy's heat.
* **Reach:** the crew start around Earth and Luna. Nothing is locked, but the belt’s debris, Jupiter’s radiation and the cold past the belt wear down an unprepared ship (rules R1 to R6). The upgrades that keep them out are sold at shipyards further out each step, so the ship is fitted out on the way to Saturn and beyond, and the course preview shows what each leg will cost. Jump gates left by the machine minds link Gateway Ring to Jupiter and Saturn and open as the story moves on (rules G1 to G4), so the long haul becomes optional once the arc reaches the outer planets.
* **Trade and upkeep:** stations buy and sell four goods at drifting prices, sell fuel, repairs, kit, escape items and ship upgrades, and treat or replace crew. Wages are due every ten days.
* **Reputation:** each faction remembers what you did. Good standing lowers prices; bad standing brings gunships and, eventually, closed ports.
* **Contracts:** stations offer jobs at other factions’ stations, played as tactical missions on the existing maps. Pay grows with distance and with alert guards.
* **Carry-over:** wounds, deaths, grenades, flashbangs, charges, decoys, escape items, augments and veteran standing carry over between missions. The player chooses who goes, can withdraw, and can heal, hire and re-equip at ports.
* **A living system:** named freighters, haulers, liners, couriers and patrols fly between the stations voyage after voyage, tugs circle the ports, station boards list who is due, crews from docked ships wander the colony bases and a news feed reports arrivals and price moves (rules W1 to W6). For now this is scenery: it is worked out from the seed and the day and no rule reads it.
* **A short story:** four story jobs (“The Long Patience”) lead from a debt-collecting errand at Gateway Ring over Earth to a fight for a drill station in Saturn’s rings.

Decision record:

* Ship-to-ship fights stay out of the tactical engine. They began as a single check on the encounter card; they are now short engagements of a few rounds (B1 to B12) with simultaneous plans, range, heat and crew stations, so they keep the game's plan-then-commit identity without a grid mode. Grappling hands over to the tactical engine as a boarding action, on the derelict-ship map. When the enemy boards the player's ship instead, the tactical mission is played in defence on the Kittiwake map: the crew hold the helm against boarders until the clock runs out or every boarder is down (O8, O9), so being boarded feels different from boarding.
* Each crew post is tied to a role, so the tactical game always sees at most one engineer, gunner, scout and leader. A dead crew member is replaced by a new hire in the same post.
* World traffic is presentation only for now, so adding it moved no tuning result. Tying encounters to real nearby ships, or prices to deliveries, would be later rule changes, each made and measured on its own.
* The campaign uses the same purity and determinism rules as the tactical engine: one seeded hash for all chance, every effect an event, a bot and a batch command (`cold-orbit campaign-sim`) to measure it.

## What the sketch has to prove

* Players invent combinations we did not plan
* A success feels earned and a failure can be explained
* Planning a turn takes under two minutes
* Players want another go
* No single trick wins every time

## Decisions taken so far

* Shots aim at a square, not at a unit. A moving target can dodge; timing and prediction are the skill.
* Shots at units roll to hit (rules A1 to A8). Close shots are reliable; long shots need an Aim action, which costs the turn’s other AP.
* With gravity off, a move is a push-off and the unit drifts until it hits something. The same rule applies to guards and objects.
* The leader’s ability is a conditional trigger (see above).
* Missions offer optional side jobs (rules O3 to O5): salvage caches in dangerous rooms and the transmitter job, which only one crew member can do. They pay only if whoever did them gets out alive, so a wounded crew with the drill started has to choose between leaving now and pushing one more room for the payday.
* The story opens on a small, forgiving map (Hollow Vault: three guards, a coolant pipe in sight of the spawn) so players meet the environment early.

## Out of scope for now

* Production art polish and final engine VFX (existing Forma sprites, walkable colony bases, parallax scenes, the 3D ship preview and generated audio are presentation-only)
* Player-owned bases and fleets, ship-to-ship combat on a grid and a longer campaign than the four-job arc
* Dialogue and the traitor mechanic. The transmitter job (O4) is a plain side job that one crew member offers; it has no hidden loyalty or betrayal yet. The story is limited to the arc’s short briefings
* Multiple decks and destructible stations
* Guard augments and neural upgrades beyond the first four crew augments (U1 to U4) plus salvaged vacuum chassis (S10)
