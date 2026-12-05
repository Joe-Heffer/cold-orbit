# Design brief

This is the brief the sandbox was built from, kept up to date as decisions are made. Every number is provisional and lives in `config/default.toml`.

## Purpose

A mechanics sandbox for Cold Orbit, a turn-based tactics game. Its only job is to let us design, test and tune the core gameplay loop until we are confident it is fun. It is not the game: there is no art, no campaign and no final engine here.

## The game in brief

Cold Orbit is a tactics game set in a colonised Solar System. The player commands a crew of four mercenaries. The hook is that the environment is a weapon: vent a room by breaking a window, cut the power, switch off spin gravity so grenades drift. The signature moment is a plan paying off, with four crew moves clicking together. Skill should come from planning and timing, not reflexes or luck.

Core loop for one turn:

1. **Listen:** read noise markers and last known positions
2. **Plan:** give all four crew their actions
3. **Commit:** both sides act at once
4. **Watch:** the chain resolves
5. **Adapt:** deal with damage, new openings and new clues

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
| Leader | Conditional command: shift one ally’s action to another beat if a condition is met during the turn |

Decision record: the leader’s ability was ambiguous in the original brief (“move one ally’s action to a different beat”). We chose a conditional trigger set at plan time (rules L1 to L4), which keeps resolution a pure function of the two plans.

Bond abilities (paired crew abilities) are out of scope for now. The ability registry has an extension point for them.

### Harm

* First serious hit wounds: the unit loses one AP until treated
* A second hit before treatment kills
* A unit next to cover facing the shooter is pinned instead (one AP fewer next turn); flank it, bank a shot or use a grenade to wound it
* Each crew member carries one escape item: breach seal, tether, smoke or medical foam

### Test mission: Repossession

A mining station in Saturn’s rings.

* 20 × 14 grid
* Rooms: dock, corridor, crew quarters, drill control, airlock
* Objective: reach drill control, then leave via the dock
* Four crew against six guards
* One gravity switch, three windows, four sealable doors
* Target length: 10 to 15 minutes of human play

The map is defined in `maps/repossession.toml`.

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

## Out of scope for now

* Art, sound, animation and polish
* The strategic layer (Solar System map, factions, economy, bases)
* Story, dialogue and the traitor mechanic, except a stub for the optional transmitter job, which one crew member can offer during the mission
* Bond abilities, multiple decks and destructible stations
