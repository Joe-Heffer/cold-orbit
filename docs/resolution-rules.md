# Resolution rules (provisional, v0.1)

All rules are provisional. The guiding principle: a player looking at the plan screen should be able to predict the outcome of every conflict without knowing hidden enemy plans, given where enemies turn out to be.

## Turn structure

* T1. A turn has 3 beats. Each unit has 2 AP (1 if wounded, and `pinned_ap_loss` fewer if pinned, never below 0; K4). Every action costs 1 AP and occupies one beat. A unit has at most one action per beat.
* T2. Both sides submit plans secretly. Plans are validated against the submitting side’s view only.
* T3. Wounds, pins and AP changes take effect from the next turn. The current plan stands, except that dead units do nothing and stunned units do nothing while stunned (F4).

## Phase order within a beat

Every beat runs these phases in order. Within a phase, everything happens simultaneously against the state at the start of that phase.

1. **Interact and kit**: doors, switches (gravity-on clears velocity, P7), power (D3), escape items, listen, tag, decoy placement, breach charges (X2), conditional commands (L1), heist cues (L5, L6), grenade and flashbang throws (launch), then stance changes (B3), aiming (A4) and setting overwatch (W1).
2. **Movement**: movers take their gait’s stance (B2), then walkers advance one square per sub-step, up to `move_range` sub-steps (plus `reflex_squares` with wired reflexes, U4); ally pass-through (M9), ice slides (M8) and overwatch triggers (W2) happen here.
3. **Shots**: all shots and banked shots, traced from post-movement positions; each unit reached rolls to hit (A1).
4. **Shoves**.
5. **Physics**: drift, venting pull and thrown objects in flight, in sub-steps.
6. **Detonations and ignition**: grenades, flashbangs and breach charges due this beat (X3, X4, F2), ice dust ignition.
7. **Environment update**: air zones and pressure, suit air and vacuum harm (V3), dense-exterior breach flooding (V6), fog and dust decay (C1, C2), tether countdowns and decoy ticks (I5).
8. **Senses**: vision, noise markers, last known positions.
9. **Mission check**: objectives, deaths, win or loss.

Harm is applied at the end of the phase in which it is dealt. A unit killed in a phase does nothing in later phases of that beat or later beats, but its action in the same phase still happens (two gunners can kill each other).

## Movement

* M1. Paths are fixed at plan time. A mover stops at the last square it reached if the next square is blocked.
* M2. Two or more units entering the same empty square on the same sub-step are all blocked and stay where they were. Each emits a bump noise.
* M3. Two units swapping squares on the same sub-step are both blocked, unless they are on the same side (M9).
* M4. A unit may enter a square that another unit leaves on the same sub-step. Resolved to a fixed point: if the leader is blocked, the follower is too.
* M5. Rotations of three or more units, each moving into the next one’s square, all succeed.
* M6. Moving into a square occupied by a unit that is not leaving blocks the mover (including enemies the mover could not see). Bump noise.
* M7. A door sealed in phase 1 blocks movement in phase 2 of the same beat. A door opened in phase 1 can be passed in phase 2.
* M8. A unit that runs onto ice loses the rest of its path and slides one further square in the same direction, as an extra sub-step, subject to M2 to M6. Sneaking and crawling (B2) cross ice without sliding, so a crew can pick its way through ice while running guards are caught by it. A unit in mag boots does not slide (U1). With stances switched off every move counts as a run.
* M9. **Allies do not block movement.** Units of the same side swap squares freely (M3). A unit whose next square holds an ally that is not stepping on that sub-step walks through it in the same sub-step, landing on the first square of its path beyond that holds no such ally (a row of allies is crossed at once); the landing is then resolved under M2 to M6. A unit cannot finish its path on an ally: if the last square of its path, or the landing after a pass, cannot be reached, it stops on the square it started the sub-step from. Stopping for an ally makes no bump noise; the `blocked` event has reason `ally`. Two allies entering the same empty square are still both blocked (M2), and drift, venting and shoves (P1 to P8) are unchanged. Squares passed through count towards run noise (B4) but not overwatch (W1) or ice (M8). Switch: `ally_pass`.

## Doors, switches and power

* D1. Interactions set a state (`closed`, `open`, `gravity off`), they do not toggle. Two interactions setting different states on the same feature in the same beat cancel: nothing changes, a `contested` event is emitted. Identical settings apply once.
* D2. A door cannot seal while a unit or object stands in its square: it jams, stays open, and emits noise.
* D3. Power cuts take effect in phase 1, so the same beat’s shots and senses use dark sight ranges.
* D4. When `remote_control` is enabled, an engineer can trigger a gravity switch, power panel or door control either from an adjacent square or from any square with line of sight to that console (I1). The drill console still requires standing next to it (O1).

## Shooting

* S1. A shot aims at a square. The line is traced from the shooter’s position after phase 2. The first unit, canister, closed door, window or pipe on the line is hit; a unit must first be hit by a roll (A1 to A3). Friendly fire applies. Waist-high objects (low walls, crates and consoles) do not stop shots passing over them, except that low cover can take a shot meant for a unit keeping low behind it (B5); that unit can shoot over its own cover.
* S1a. Line of fire is symmetric, like sight (I1): there are two grid lines between two squares (traced from each end), and a shot takes the one from the shooter unless a wall, pipe, window or closed door stands strictly between the ends on it while the other line is clear. So if a unit can shoot you, you can shoot it back from the same square. Units on the line never change which one is taken.
* S2. A target that moves away in phase 2 is not hit. A unit is only hit where it stands after movement, never mid-path.
* S3. Shots between shooters on the same beat all resolve, so mutual kills are possible.
* S4. A door sealed in phase 1 blocks a shot in phase 3.
* S5. Fog and darkness block sight, not shots. You can fire blind into fog.
* S6. A banked shot names a wall square to bounce off; the line reflects once off that wall face and continues with S1. Only the gunner may bank.
* S7. Hitting a window breaks it. Hitting a pipe breaks it. Hitting an ice-dust canister releases it.
* S8. Every shot creates loud noise at the shooter’s square, heard as far as the shooter’s weapon’s `noise` (E3).

## Accuracy

Added because a shot at a still, visible, uncovered unit always wounded, so firefights felt automatic. This is the only randomness in the rules. Rolls come from a hidden seed, so the same state and plans still give the same result and replays re-run exactly. Switch: `accuracy` in `[rules]`.

* A1. When a shot’s line reaches a unit, the shot rolls to hit. Windows, pipes, canisters, doors, walls and objects are hit without a roll. Blasts, collisions, ignition and vacuum never roll.
* A2. Hit chance is `aim_base` − `aim_falloff` × max(0, d − `aim_short_range`) + role `aim_offset` (the first three are the shooter’s weapon’s, E3), where d is the squares the shot has travelled (a banked shot counts both legs). Add `aim_bonus` for an aimed shot (A4); take off `overwatch_penalty` for an overwatch shot; take off `cover_penalty` when the target is in cover (K1 to K3), or add `flank_bonus` when flanking an uncovered target. The result is clamped to [`aim_min`, `aim_max`].
* A3. A miss passes through the unit and carries on along the line to its aim square, so it can hit what lies behind (S1, S7). Each unit it reaches rolls separately.
* A4. Aim costs 1 AP and names no target. The unit’s next Shoot, Bank or Overwatch later in the same turn adds `aim_bonus`, if the unit stands on the square where it aimed. Any other AP action first drops the aim, and it does not carry into the next turn.
* A5. A shot that hits then applies cover as before (K1 to K4): pin or wound. Cover lowers the hit chance by `cover_penalty`, while flanking an uncovered target adds `flank_bonus` (A2).
* A6. Overwatch triggers as in W2, then rolls. A miss does not stop the mover, and the watcher has still fired for the beat (W4).
* A7. The roll is a hash of the game seed, turn, beat, phase and the squares of shooter and target. It does not use unit ids, so swapping which side owns a body does not change its rolls.
* A8. The seed is hidden from both sides: views carry no seed, and bots that simulate a turn roll their own dice.

## Overwatch

Added after the first browser playtest: under S2 a new player could not hit a patrolling guard and could not see why. Overwatch gives a reliable answer to a mover while S2 keeps plain shots about prediction. Switch: `overwatch` in `[rules]`.

* W1. Overwatch names a square within `shot_range` and costs 1 AP on its beat. It covers the shot line from the watcher to that square for that beat only.
* W2. After each movement sub-step in phase 2, each watcher traces its line (S1) against the state at that moment. If the first thing on the line is an enemy unit that entered a square during that sub-step, the watcher fires at it at once. The target is hit where it stands and the rest of its path is lost. This is the only exception to S2.
* W3. Units that do not move in phase 2 never trigger overwatch, even if they stand on the line. A plain shot handles those, so the choice is: shoot the still, cover the mover.
* W4. Each watcher fires at most once a beat. Watchers that trigger on the same sub-step fire simultaneously. The shot is a normal shot for S7, S8 and harm (H1, H2), and its harm is applied at the end of phase 2. An enemy behind a friendly unit on the line does not trigger it.
* W5. No trigger: no shot and no noise. Drift and venting in phase 5 are not walking and do not trigger overwatch.
* W6. A mover screened by a low wall from the watcher (B5) does not trigger it: the low wall is the first thing on the line.

## Lean

Added so a unit beside a doorway or wall end can lean out and shoot round the corner, as in X-COM, instead of having to step into the open. Switch: `lean` in `[rules]`.

* Y1. A Shoot or Overwatch whose direct line from the shooter is stopped by a wall, pipe or window short of the aim square leans out, if a wall (`#`), pipe or window is orthogonally next to the shooter. Aiming at a pipe or window square itself never leans, so it can still be broken on purpose (S7); a shot meant for something beyond it no longer breaks it by accident. Banked shots do not lean (thrown objects do, Y5).
* Y2. The shot is traced from the lean square: an open square orthogonally next to the shooter, free of solid units and objects. The first in (x, y) order whose line to the aim is not stopped by a wall, pipe or window short of the aim is used. If none qualifies, the shot is traced from the shooter and stops (or breaks the pipe or window) as before.
* Y3. Leaning does not move the unit, and it needs no AP. The shot or overwatch event carries a `lean` square. Range, hit chance (A2) and cover (K3) count from the lean square. The shot noise (S8) is at the shooter. A unit beside a wall also peeks from its open lean squares (within normal sight and prone-detection ranges from its own square), so it can spot enemies round corners and through doorways without stepping out of cover.
* Y4. A wall square orthogonally next to a door square (open or closed) is a door frame. When the cover that protects a unit (K2, K3) is a door frame, it is heavy cover: a covered hit still pins (K4), and the hit chance falls by a further `heavy_cover_penalty` (default 15%) on top of `cover_penalty` (A2). A unit tucked beside a doorway therefore sees round it and shoots round it (Y1 to Y3) behind its best cover. Switch: `doorway_cover` in `[rules]`. When a unit has both a frame and an ordinary wall in cone, the frame is the cover reported.
* Y5. A throw (grenade, flashbang, decoy or smoke) leans like a shot. When the direct throw from the thrower’s square lands short of the aim, a thrower with a wall orthogonally next to it throws from the lean square (Y2) whose throw lands nearest the aim (the first in (x, y) order on a tie), if it lands nearer than the direct throw, so a grenade can go through or round a doorway from beside the frame. The thrower does not move; the `thrown` event carries a `lean` square and the grenade starts there. Telegraphs (I8), the throw preview and the guard bots use the same origin. A grenade, flashbang or decoy that still could not leave the thrower’s own square is not thrown: a `blocked` event (reason `no throw line`) is emitted and nothing is spent. Switch: `lean`.

## Cover

Added so units can hide behind low walls, consoles and corners, as in X-COM. Cover both lowers a shot’s hit chance (`cover_penalty`, with door frames giving `heavy_cover_penalty` on top; A2, A5, Y4) and pins on a first covered hit instead of wounding. Shooting covered targets still pays (the target loses AP), while flanking, grenades and synced cues bypass it. Switch: `cover` in `[rules]`.

* K1. Cover squares: low walls (`_`), consoles, standing crates and canisters, walls, pipes, windows and closed doors. Door frames (Y4) give heavy cover, lowering hit chance further.
* K2. A cover square orthogonally next to a unit protects it from a shooter inside the 90° cone that cover faces. With v = shooter − unit and d the direction to the cover: v·d > 0 and v·d ≥ |v × d|. The 45° diagonals count as inside. Two covers at a corner face two cones. A shooter outside every cone is flanking.
* K3. Cover is judged from the start of the shot’s last segment: the shooter’s square, or the bounce square of a banked shot (S6), so a bank can flank. It uses the state when the shot is traced: after movement for phase 3, at the sub-step for overwatch (W2). An overwatch shot that pins still stops the mover.
* K4. A covered hit pins: no wound, and the unit has `pinned_ap_loss` fewer AP next turn (T1, T3). Several covered hits in one phase give one pin, and they do not count towards H2. Cover saves a unit once: a unit stays pinned down for the rest of the turn it was pinned and all of its next turn, and a covered hit on a unit that is pinned down wounds it as if uncovered (the `hit` event carries `cover` and `pinned`). So a unit that sits behind the same cover under fire is worn down; moving or flanking is still the quicker way. Blasts (G rules), collisions (H3) and vacuum (V3) ignore cover.
* K5. A low wall blocks movement and thrown objects, like a console. It does not block sight, shots or air, and belongs to its room.

## Stance

Added so units can trade speed for stealth and protection: stand and run, crouch and sneak, go prone and crawl. Switch: `stance` in `[rules]`. Stance belongs to the body, never to a side.

* B1. Every unit has a stance: `stand` (at spawn), `crouch` or `prone`. It lasts until changed, across beats and turns.
* B2. A move has a gait: `run` (stand, up to `move_range`), `sneak` (crouch, up to `sneak_range`) or `crawl` (prone, up to `crawl_range`). The mover takes the gait’s stance at the start of phase 2, before the first sub-step, so it holds for the whole move and for overwatch checks (W2). A gravity-off push-off (P5) also takes it.
* B3. A Stance action (1 AP) sets the stance in phase 1 without moving, so the same beat’s shots use it. Like D1 it sets, never toggles.
* B4. Only a run makes running noise (I3, `run_threshold`). Sneaking and crawling are silent; bumps (M2, M6) still make noise.
* B5. Screening: a crouched or prone unit with waist-high cover (a low wall, standing crate or console) orthogonally next to it, in the K2 cone facing a square at least 2 away, is screened from that square. Observers cannot see it, and a shot whose last segment ends there stops on the low cover (nothing breaks; a `screened` event is emitted). Sight is one way: the screened unit sees out normally and can shoot over its own cover without standing.
* B6. A prone unit is seen only within `prone_sight_range` (and never beyond the normal or dark range). It sees normally, so for units I1 is no longer symmetric; squares still are.
* B7. Blasts (G3) and ignition (C2) pin a prone unit (K4) instead of hitting it, unless it is on the blast’s centre square. Collisions (H3) and vacuum (V3) are unchanged.

## Harm

* H1. Every role has a starting hit-point pool (`hp` in `[roles.*]`; default 3 for crew, 1 for patrollers and breachers, 2 for suppressors). Each uncovered hit removes 1 HP: at 1 HP the unit becomes wounded (−1 AP from the next turn), and at 0 HP it is killed.
* H2. Multiple uncovered hits in the same phase each remove 1 HP in order.
* H3. A collision at speed at or above `impact_threshold` counts as a hit, for every entity involved that can be harmed.
* H4. Medical foam restores a hurt or wounded unit to full HP and clears its wound in phase 1.

## Shoves and physics

* P1. A shove pushes an adjacent entity one square (gravity on) or gives it velocity in that direction (gravity off). It resolves in phase 4 against post-movement positions. If the target is no longer adjacent in the named direction, the shove misses.
* P2. Several shoves on one target add their direction vectors. A zero sum means no movement.
* P3. Mutual shoves (A shoves B while B shoves A) push both apart.
* P4. A shoved entity that would enter an occupied or solid square stays put. With gravity off it transfers its velocity to the entity it hits and stops (Newton’s cradle). Impact harm follows H3.
* P5. With gravity off, a move action is a push-off: the unit needs a wall, closed door or anchored object adjacent, and gains velocity along the first step of its path. Drift advances `drift_speed` squares per beat in phase 5 until it hits something.
* P6. Two drifting entities entering the same square both stop in their previous squares. Velocities do not merge.
* P7. Switching gravity on clears all velocities immediately in phase 1. Switching it off leaves everything at rest until pushed, shoved, thrown or pulled.
* P8. Tethered entities ignore drift and venting pull, and cannot push off.
* P9. A unit in mag boots (U1) walks with gravity off and never drifts; see U1 for shoves and venting.

## Grenades

* G1. A throw targets a square within range. Gravity on: the grenade lands at the first obstacle or the target square in phase 5. A unit standing on the target square does not stop it: it lands at that unit's feet. A throw is judged after the doors and switches of its interact phase, so a door opened on the same beat lets it through. Gravity off: it keeps moving in the throw direction until it hits something.
* G2. Normal grenades detonate in phase 6 of the beat thrown; slow grenades in phase 6 of the next beat (carrying over into the next turn if thrown on beat 3).
* G3. Blasts hit every entity within `blast_radius` with line of effect from the grenade, using positions at detonation. Blasts break windows, pipes and canisters in range and ignite ice dust if air is present.
* G4. Grenades are objects: they can be shoved, pulled by venting and blown out of a breach before detonating.

## Breach charges

Added at the designer’s request: the engineer can blow a hole in a wall. Config: `charges` per role (engineer 1) and `charge_fuse`. Anyone carrying a charge may plant it (E2).

* X1. `PlantCharge(wall)` costs 1 AP and needs a charge left. The target is a plain wall square (`#`, not a door, window, pipe, console or low wall) straight next to the unit, not diagonal, that is not already blown open or carrying a charge. Validated against the side’s view.
* X2. The charge is planted in phase 1 and sits on the wall square. It is never shoved, pulled by venting or moved by drift.
* X3. It blows in phase 6, `charge_fuse` beats after the beat it was planted (default 1, so a charge planted on beat 3 blows on beat 1 of the next turn). It blows even if the planter is dead.
* X4. When it blows, the wall square becomes a hole first, then a blast of `blast_radius` centred on that square hits both sides of the wall as G3 (prone units next to it are pinned, B7; windows, pipes and canisters break; dust ignites). A grenade blast or another charge that reaches a planted charge sets it off at once. The blast is loud (`blast` noise, heard from the air beside it).
* X5. A hole in an interior wall is floor from then on: units walk through it, air zones join, and sight, shots and sound pass. It takes the highest pressure of the air squares beside it and phase 7 equalises.
* X6. A hole in a wall on the map edge is a hull breach and behaves as a broken window: it vents the zone (V2, V3), ejects whatever reaches it, blocks sight and shots and gives cover. It cannot be sealed: the breach seal fits only a window frame. (Flagged for playtest.)
* X7. Holes are structural and loud, so both sides know every hole wherever it is.

## Flashbangs

Added at the designer’s request so a crew can storm a defended room, as in Counter-Strike: stun the occupants, then go through the door before they recover. Switch: `flashbang` in `[rules]`. Config: `flash_radius`, `flash_beats` and `flashbangs` per role (leader 2). Anyone carrying a flashbang may throw it (E2).

* F1. `Throw(aim, flash)` costs 1 AP and needs a flashbang left. It cannot also be slow. Range is `throw_range`. It flies and lands as a grenade (G1) and is an object until it goes off (G4). It goes off in phase 6 of the beat it is thrown.
* F2. It stuns every living unit within `flash_radius` (default 2) of where it goes off with line of effect (G3’s test), on either side, the thrower included. Walls, closed doors and door jambs stop it, so the stack waits round the corner of the doorway, not in it.
* F3. It does no harm, breaks nothing, ignites nothing and sets nothing off. A grenade blast or breach charge that reaches it sets it off at once (G3, X4). It makes `flash` noise, heard through air only (I3).
* F4. A stunned unit is stunned for the rest of the beat and the next `flash_beats` beats (default 2), carrying into the next turn when needed: an exception to T3. Its planned actions on those beats are dropped (a `stun_dropped` event for each), so it fires no shot or overwatch, and its aim is lost (A4). A second flash restarts the count if that runs longer; stuns do not add up. A unit stunned at the end of a turn shows how many beats of the next turn it will lose.
* F5. A stunned unit sees and hears nothing: it gives its side no sight (I1, Y3) and no noise markers (I3). A unit that comes round at the end of a turn looks again before planning.
* F6. A stunned unit gets no cover (K1 to K4) and no screening (B5): a hit wounds, and a shooter gets the flank bonus (A2).
* F7. Stun belongs to the body, never to a side: guards and crew are stunned alike (`tests/test_properties.py`). A primed flashbang throw is telegraphed (I8) like a grenade.

Storming, for example: on beat 1 the engineer opens the door (phase 1) and the leader throws a flashbang through it (it flies in phase 5, after the door is open, and goes off in phase 6). On beat 2 the crew go in past the guards’ overwatch lanes, which are dropped; on beat 3 they shoot guards who cannot shoot back and have no cover. A hole blown by a breach charge (X5) works the same way a beat later.

## Air and venting

* V1. An air zone is the set of squares connected through open doors. Zones are recomputed in phase 1 after door changes and again in phase 7.
* V2. A broken window in a zone with air vents it. In phase 5 every untethered entity in the zone within `vent_reach` path squares of a breach moves `vent_pull` squares along the shortest path towards the nearest breach, gravity or not. Entities reaching a breach square are ejected (units killed, objects removed).
* V3. Pressure falls each beat by `vent_rate` × breaches ÷ squares in the zone, so a sealed-off small room empties fast and a whole open station slowly. At zero the zone is a vacuum: the pull stops, sound does not carry, and nothing ignites. Each living unit’s suit holds `suit_air` beats of air (default 2): each beat spent in vacuum uses one beat of suit air (`suit_air` event) without harm, and only later beats in vacuum wound the unit (`vacuum_harm`). Stepping back into pressurised air refills the suit’s air immediately.
* V4. Sealing a door splits the zone immediately; the side without a breach keeps its air.
* V5. A breach seal used in phase 1 on an unbroken window does nothing. A window broken later in that beat stays broken. (Harsh; flagged for playtest.)
* V6. **Sealed units and non-vacuum exteriors:** a unit carrying the `sealed` ability (`frame` / `frame_breacher` roles) or `Entity.sealed = True` (a salvaged Sealed Vacuum Chassis) does not breathe and never suffers V3 vacuum asphyxiation; decompression pull (V2), hull ejection, zero-G drift, cover and blasts apply to it identically to any other unit. On worlds with a dense exterior (`GameState.exterior` of `"dust"` or `"fog"`, e.g. Titan, Europa or Venus), breaking an outer window or hull wall does not vent pressure or pull entities; instead it floods squares within `dust_radius` / `fog_radius` of the breach with flammable dust or opaque fog each beat.

## Coolant and ice dust

* C1. A broken pipe fills squares within `fog_radius` with fog (blocks sight) and makes floor squares within `ice_radius` icy (see M8: runners slide, sneaking and crawling units do not). Ice does not melt. Fog is placed when the pipe breaks and decays each beat in phase 7 after `fog_beats`.
* C2. Released ice dust fills an area that blocks sight like fog and suppresses movement noise inside it. Any spark (shot passing through, blast, power switched on in that room) in a zone with air ignites it: every entity in the cloud is hit once and the cloud is removed.

## Senses and information

* I1. Line of sight between squares is symmetric: if A can see B’s square, B can see A’s (except for an optic link, U3). Walls, closed doors, fog and dust block it. Sight range is `sight_range` in lit rooms and `dark_sight_range` in unlit rooms. Stance can hide a unit on a square that is in sight (B5, B6).
* I2. Views update in phase 8 of each beat and are recorded for the replay. Planning uses the view at the end of the previous turn.
* I3. Noise creates a marker covering the coarse `noise_cell` block (for example 3 × 3, aligned to a fixed grid) containing the source. Deterministic, never the exact square. A side receives the marker if any of its units is within `hearing_radius` path distance through air. Vacuum carries no sound.
* I4. Listen multiplies the unit’s hearing radius by `listen_multiplier` (default 2) for that beat and uses `listen_noise_cell` (default 1, exact square) for markers it hears.
* I5. A decoy is an object that emits a running-strength noise each beat for `decoy_beats` beats. Markers from decoys look identical to real ones.
* I6. Tag marks a visible enemy; its exact square is shown to the tagging side for `tag_turns` turns.
* I7. When an enemy leaves sight, its last known position is the last square seen, stamped with the turn and beat.
* I8. Telegraphed intent (switch `telegraph`): before planning, each enemy unit currently in direct sight reveals its key commitments for the coming turn on the viewer’s `SideView`: Overwatch lanes (beat and covered squares), aimed shots (`Aim` followed by `Shoot` or `Bank`, firing beat and target), aggressive rushes (a `run` move of at least `run_threshold` squares, or any `run` by a breacher), and primed grenade throws (`Throw`, landing square and blast area). Hidden enemies, tagged enemies out of sight, quiet patrols, plain snap shots, stances and interactions are never telegraphed.
* I9. **Emptied cache.** In phase 8, a side that can see the square of a salvage cache (O3) emptied by a unit of the other side notices it once: it gets a suspicion marker covering the aligned `cache_alert_cell` block (default 3 × 3) containing the cache, as if it had heard a noise there (I3), and a `cache_noticed` event links to the `loot_taken` event. The marker is laid again at the start of each turn until it has been in `cache_alert_turns` plannings (default 2; 1 is exactly like a heard noise). It is read from the loot state and sight only, so it works the same whichever side took the cache and whichever side sees it: a side never notices a cache its own unit emptied. Stunned units see nothing (F5). Switch: `cache_alert`.

## Augments

Added for the campaign’s chrome (campaign rules U5 to U9): a crew member can carry up to two augments for good. They are never used up and cost no AP. An augment belongs to the entity, never to a side: a guard fitted with one behaves the same. Config: `air_tank_beats`, `reflex_squares`, `reflex_beats`. Outside a campaign nobody has any unless the config’s crew lists them (`augments` on a crew member).

* U1. **Mag-boots.** With gravity off the unit walks like a tethered one (P8): no push-off, no velocity and no drift. A shove moves it one square, as with gravity on. It does not slide on ice (M8). Venting still pulls it (V2): boots do not hold against a decompression. A tether is still the answer to venting.
* U2. **Sub-dermal air tank.** The unit has `suit_air + air_tank_beats` beats of air in vacuum (V3) instead of `suit_air`.
* U3. **Optic link.** The unit’s own sight ignores fog, smoke and ice dust (C1, C2). Walls, closed doors, darkness and range still block it. Sight is then one-way: a unit with an optic link inside smoke sees out, and nobody without one sees in. It changes only what the side knows; shots never needed sight and are unchanged.
* U4. **Wired reflexes.** A move resolved on beats 1 to `reflex_beats` (default beat 1) may cover `reflex_squares` more squares (default 1) whatever the gait: run 4, sneak 3, crawl 2. A move a leader command retimes to a later beat keeps only its gait’s normal range.

## Leader command (conditional trigger & heist cues)

* L1. The leader spends 1 AP on beat b to attach a trigger to one ally’s action planned on a later beat y. The trigger names a condition and a destination beat z (z must be after b and free for that ally).
* L2. Conditions in v0.1: an enemy becomes visible to the crew; a noise marker appears in a named area; an ally is wounded.
* L3. The condition is checked in phase 8 of each beat from b up to the beat before the earlier of y and z. If it fires, the action moves from y to z. If it never fires, the action stays on y.
* L4. A leader killed before the condition fires cancels the trigger. Wounding does not.
* L5. **Heist cues (Bond/Sync orders, switch `bond_sync`).** Instead of a conditional re-timing trigger, the leader may spend 1 AP on beat b to call a paired heist cue (`SyncOrder`, registered in `BOND_ABILITIES`). Both paired roles must have a living ally on the leader’s side.
* L6. In phase 1 of beat b and each later beat of the turn, every registered `BondAbility` checks its living role pair on that side. When the setup role has completed its half, the payoff role’s shot (`Shoot`, `Bank` or `Overwatch`) gains `+bond_aim_bonus` (default 20%) hit chance and, if `bond_pierce_cover` is on, wounds through cover instead of pinning (emitting `BOND_SYNC`). Current cues:
  * **Breach & Clear** (`engineer` → `gunner`): the engineer blows open a wall (`WALL_BREACHED`) or opens a door (`DOOR_CHANGED` to open) this turn; the gunner’s follow-up shot is synced.
  * **Pin & Flank** (`gunner` → `scout`): the gunner fires, overwatches or throws/detonates a grenade this turn (or fires/overwatches on the same beat); the scout’s follow-up shot is synced.
  * **Mark & Bank** (`scout` → `gunner`): the scout tags an enemy (or a tag is already active); the gunner’s shot or bank shot at a tagged enemy is synced.
* L7. Like L4, a leader killed before the payoff beat cancels active heist cues; wounding does not.

## Mission

* O1. Interacting with the drill console in drill control completes the objective. A unit killed in the same beat it interacts still completes it (phase 1 precedes harm), which is deliberate.
* O2. The crew win at the end of the turn in which the objective is complete, if any crew member is still alive; nobody has to walk back to the dock. They lose if all crew are dead or a mission turn limit (O7) passes. Missions have no turn limit by default (`max_turns = 0`, O7); if a ruleset sets `max_turns` above 0, completing the objective on the final turn still wins. With the switch `extraction` on (off by default), the win also needs every surviving crew member on a dock square at the end of a turn, and a loss on time says which half was missing: the objective console never started, or survivors not back in the dock. Bot-driven simulations stop after 200 turns as a safety measure only. Reaching a side-job point (O3, O4) never counts towards O2.

### Side jobs

Optional work inside a mission. Neither is needed to win, and neither changes O2. They exist to make the crew choose between starting the drill now and pushing one more room for the payday first: once the objective is complete the mission ends (O2), so a side job left undone is lost. Config: the `cache` noise radius, `transmitter_job` and the emptied-cache suspicion (I9: `cache_alert`, `cache_alert_cell`, `cache_alert_turns`).

* O3. **Salvage cache** (`$` on a map, ids `cache1`, `cache2`, … in reading order). A crew unit next to it (diagonals count) spends 1 AP on Interact `take` in phase 1. The cache is empty from then on and that unit carries the salvage. Breaking it open makes `cache` noise. Guards cannot take salvage. A cache is a console: it blocks movement like any other.
* O4. **Transmitter job.** The crew member named by `transmitter_job` (default the scout) offers the job at the start of the mission (`job_offered`), if the map has a transmitter point (`T`) and that crew member is on the mission. Only they can plant it: 1 AP on Interact `plant` from next to the point, quietly, once a mission.
* O5. A side job counts only if the crew member responsible gets out alive (ok or wounded at the debrief), whether the mission is won or lost. Salvage is lost with its carrier: a dead or ejected carrier, or one left outside the dock on a withdrawal (campaign rule C8), carries nothing out. Nobody else can pick it up. What a side job pays is campaign rule J7.
* O6. Side jobs are not shown to the guards as objectives and change no guard behaviour of their own. What draws guards is the noise of breaking a cache open (O3) and, once they see it, the emptied cache itself (I9).

* O7. **Turn limit.** The limit is set per mission when it starts: the walk from the nearest crew member to a square next to the drill console, then (with `extraction` on) on to the dock, divided by `turn_pace` (squares a turn) and rounded up, plus `turn_slack` turns for fighting and detours. It never exceeds `max_turns` or falls below `min_turns`. A map with no drill, or a route that cannot be walked, gets `max_turns`. The mission environment can set its own figure with `turn_limit` (still capped by `max_turns`). The player sees the limit on the turn counter (with `extraction` on, the number of crew in the dock beside it) and from 6 turns left a warning that names what is missing for O2. The route is measured once, with every door open, so doors that later close or holes that open do not move the limit.

### Defence

A defence mission is the enemy boarding the crew's own ship. The campaign starts one (campaign rule E7, `board_defend`) on the `kittiwake` map; the mission environment marks it with `defend`. Config: `defend_turns`.

* O8. **Defence.** The console `C` is the ship's helm instead of a drill. Only guards (the boarders) can work it: a guard next to it spends 1 AP on Interact `start` in phase 1, which emits `helm_taken` and makes `drill` noise. The crew cannot work it. At the end of each turn, in this order: all crew dead loses (as O2); a boarder has taken the helm loses; every boarder down wins; reaching the turn limit wins. A boarder killed in the beat it takes the helm still takes it (as O1). The turn limit is `defend_turns`, or the environment's `turn_limit`, and is not capped by `max_turns` or floored by `min_turns`, since the clock is the crew's way to win. O1, O2 and O7's route measure do not apply; side jobs work as usual if the map has any.
* O9. **Boarders.** In a defence mission a guard next to the helm takes it before anything else except sealing a breach or fleeing a venting room. A guard with no crew in sight runs for the helm by the shortest walk, opening any closed door on the way (1 AP an Interact `open`), instead of chasing clues or walking a patrol. With crew in sight, each archetype fights as usual.

## Loadout

Added at the designer’s request so the player can choose what each crew member takes into a mission. Config: `kit_capacity` and `[rules.kit_size]` in `[rules]`, `[weapons.*]`, and a role’s `weapon`; a `[[crew]]` entry may give its own `weapon` and kit counts.

* E1. Each crew member carries a loadout: grenades, slow grenades, decoys, breach charges and flashbangs, plus one escape item. The kit must fit in `kit_capacity` (default 4), where each piece takes its `kit_size` (a breach charge 2, anything else 1). Each role has a default loadout (its counts in `[roles.*]`), which a `[[crew]]` entry or a campaign roster can replace. The engine trusts the loadout it is given: capacity is checked where the loadout is chosen (config load, campaign outfitter, skirmish setup), not in the middle of a mission.
* E2. Kit is not tied to a role. Anyone carrying a grenade, slow grenade, decoy, breach charge or flashbang may use it (G1, X1, F1, decoy placement); a unit with none left cannot. A role keeps only its signature abilities: control (engineer), bank shot (gunner), listen and tag (scout), command and heist cues (leader), and a sealed frame. Guards follow the same rule, so a guard role throws grenades only if it carries some.

* E3. Each unit carries one weapon (`[weapons.*]`), its role’s `weapon` unless its loadout names another. A weapon sets the shot range (S1, the length of an overwatch lane W1 and of a banked shot S6), the accuracy curve (`aim_base`, `aim_short_range`, `aim_falloff`, A2) and how far a shot is heard (`noise`, S8). A value the weapon leaves out is the `[rules]` one, so the carbine, which sets none, is the rules’ own gun. Weapons belong to the body, not the side: guards carry their role’s weapon and follow the same rules (`tests/test_properties.py`). A seen enemy’s weapon is visible. Starting weapons (all provisional):

  | Weapon | Range | `aim_base` | `aim_short_range` | `aim_falloff` | Noise |
  |---|---|---|---|---|---|
  | Carbine | 10 | 0.85 | 3 | 0.06 | 10 |
  | Shotgun | 5 | 0.95 | 2 | 0.15 | 12 |
  | Marksman rifle | 14 | 0.75 | 6 | 0.03 | 12 |
  | Sidearm | 7 | 0.80 | 3 | 0.08 | 5 |

## Starting from a campaign roster

These apply only when a campaign starts the mission (see [`campaign-rules.md`](campaign-rules.md)). A mission started any other way uses the config's crew, unhurt, with the loadout each `[[crew]]` entry gives or their role's kit (E1), or, in the browser, the loadout chosen on the skirmish setup screen.

* C1. The mission's crew is the roster members sent (C3 in the campaign rules), each in their own post, taking the map's crew spawns in order.
* C2. A member sent wounded starts wounded (`wounded_ap`, a second hit kills). The weapon (E3), grenades, slow grenades, flashbangs, decoys, breach charges, the escape item, augments (U1 to U4) and any `sealed` chassis (V6, S10) are what the roster carries, not the role's defaults.
* C3. Dead members are never placed. Guards and every other rule are unchanged.
* C4. When the mission ends, the debrief reads each crew unit's status (a unit that is gone counts as dead), remaining kit and escape item. Replays keep the roster, so `replay verify` re-runs them.

## Environment combinations

A check that each pairing in the “Should combine with” column of the environment table in [`design-brief.md`](design-brief.md) pays off when the crew set it up on purpose. Each runs from a fresh start with default rules (shots always hit, 2-HP units, as in every scenario test), using only planned actions, and has a control run without the setup. Tests and replays: `tests/test_env_combos.py` (set `COLD_ORBIT_COMBO_REPLAYS=DIR` to save the replays). Setup counts the beats from the crew’s first to last setup action, the AP those actions cost and the crew who took part; payoff is the beat it lands, counted from beat 1 of turn 1.

| Pairing | Setup (beats, AP, crew) | Payoff | Control without the setup | Verdict |
|---|---|---|---|---|
| Gravity off + shove | 2, 2, engineer and leader | Guard drifts into the far wall and is wounded on beat 4 | Guard moves one square, unhurt | Pays off |
| Gravity off + grenade | 2, 2, engineer and gunner | Grenade flies to a guard 10 squares off (twice `throw_range`) and wounds it on beat 2 | Grenade goes off 5 squares short | Pays off |
| Gravity off + window broken | 2, 3, engineer and gunner | Guard ejected on beat 3 | Air runs out with the guard a square from the breach; it lives | Narrow: needs the guard near the edge of `vent_reach` in a room that drains within about two beats; otherwise gravity changes nothing |
| Window broken + door sealed (protecting) | 2, 2, gunner | Guard suffocates on beat 6; crew keep their air | Whole station vents; crew and guard all die | Pays off; the door is what makes venting usable |
| Door sealed + trapping | 2, 3, engineer and gunner | Guard cannot reach the side room and suffocates on beat 5 | Scripted guard runs to the side room, shuts it and lives | Pays off against a scripted guard only: the guard bot never flees vacuum |
| Power cut + decoy | 2, 2, engineer and scout | Guard bot follows the decoy for two turns and fires no shot | Power cut alone: it walks to the crew’s last known squares and shoots them. Decoy alone: it still sees the crew and shoots them | Pays off |
| Power cut + torches | none | none | | No torch mechanic |
| Coolant pipe broken + shove | 2, 2, gunner and leader | None: a guard shoved onto ice moves one square and stops | | Does not combine: ice slides runners only (M8) |
| Coolant pipe broken + heat | none | none | | No heat mechanic; ice never melts (C1) |
| Ice dust + spark | 2, 2, gunner | One ignition on beat 2 kills the guard in sight and wounds one round the corner | Second guard untouched | Pays off |
| Ice dust + grenade | 2, 2, gunner | Grenade short of both guards ignites the cloud; both wounded on beat 2 | Grenade alone hurts neither | Pays off |

Every working pairing costs two beats and two or three AP, with the payoff landing between beat 2 and beat 6. None costs far more than it returns, but three rows of the brief have no working mechanic (torches, heat, shove onto ice); see the open questions below.

## Open questions for playtest

* Turn limit (O7): whether `turn_pace` 3 and `turn_slack` 10 leave a human enough time on a long map and whether the warning from 6 turns left is early enough; watch out-of-time losses and the `timeouts` finding per map. `min_turns` is 18 so a short map still leaves room for a firefight (hollow-vault: 18; it was 15, and a playtest lost on time one turn after the last guard fell).
* Whether overwatch (W1 to W6) makes moving through sight lines too punishing; watch its usage and share of wins.
* Accuracy (A1 to A8): whether misses read as fair or as bad luck, and whether Aim is worth its AP.
* Cover (K1 to K5): pins made firefights stall (a 1-HP guard took nine covered hits in a Hollow Vault playtest), so a pinned-down unit is now wounded through cover; watch whether cover is now too weak, whether flanking is readable on the plan screen, and whether a wounded unit that is pinned (0 AP for a turn) is too harsh. Grenades cannot be lobbed over a low wall (K5); X-COM players may expect it.
* Whether V2’s pull under gravity makes venting dominant; watch usage and win-rate share.
* V5 harshness.
* Environment pairings the brief promises but the rules lack (see Environment combinations): shoving onto ice does nothing extra, and there are no torches or heat. Whether to add them (for example, a shoved unit slides on ice as a runner does) is a rule change for its own round.
* Flashbangs (F1 to F7): whether 2 beats of stun is too strong (a stunned room is close to a free kill), and whether line of effect is readable on the plan screen. Crew bots throw flashbangs (`storm_candidates`), while guard bots never do yet.
* Breach charges (X1 to X7): whether a hull breach that cannot be sealed is too strong against guard rooms, and whether one charge per mission is right.
* Augments (U1 to U4): whether mag boots make cutting gravity and breaking pipes a crew-only weapon (guards have none), whether one-way sight through smoke (U3) is readable on the plan screen, and whether a fourth square on beat 1 lets a unit cross an overwatch lane too cheaply. Crew bots never plan the extra reflex square.
* Stance (B1 to B7): whether prone is too strong at range (seen only within 3 squares, shrugs off blasts) given that crawling covers one square.
* Whether coarse noise cells give too much or too little information; the predictability metric should tell.
