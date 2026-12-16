"""Scripted guards. Deterministic given the guard side's view and a seed.

Three readable archetypes (falling back to Patroller for legacy `guard` roles):
- Patroller (`patroller`, `guard`): standard tactics. Aims before long shots
  (A4), fires follow-up shots, seeks cover (K2) when closing in, and ducks
  behind low walls (B5).
- Suppressor (`suppressor`): lane denial. Sets visible Overwatch lanes (W1 to
  W5) down corridors and approaches towards crew or clues, backing Beat 1
  overwatch with a Beat 2 shot against targets that stand still in sight.
- Breacher (`breacher`): aggressive rusher. Charges at full speed when alerted,
  flushes covered targets with a grenade when safe, and presses close-range
  follow-ups instead of stopping to aim.

In a defence mission (O8) the guards are boarders: a guard next to the helm
takes it, and a guard with no crew in sight runs for the helm (opening closed
doors on the way) instead of chasing clues or walking its patrol.

Every guard still seals containment doors beside a breach and flees venting
rooms first.
"""

from __future__ import annotations

import random
from collections import deque
from collections.abc import Sequence
from typing import Any

from ..config import Config
from ..engine.actions import (
    Aim,
    Interact,
    Move,
    Overwatch,
    Plan,
    Shoot,
    Shove,
    Stance,
    Throw,
    unit_ap,
)
from ..engine.cover import covered
from ..engine.grid import DIRS8, Pos, add, cheb, line
from ..engine.physics import aimed_throw
from ..engine.state import CREW, DOOR, Entity, GameState
from ..engine.view import SideView
from ..engine.vision import screen_square, unit_sees_unit
from ..engine.weapons import gun_of
from .crew_random import random_plan
from .options import reachable
from .paths import distance_field, find_path, goal_squares, path_to


class GuardAI:
    name = "ai"

    def __init__(self, seed: int, cfg: Config, alert: bool = False) -> None:
        self.rng = random.Random(seed)
        self.cfg = cfg
        self.patrol_index: dict[str, int] = {}
        # Alert guards remember clues for longer and take their follow-up shot a beat
        # earlier. A second opponent, so difficulty checks do not rest on one script.
        self.alert = alert
        if alert:
            self.name = "ai:alert"

    def plan(self, view: SideView) -> Plan:
        s = view.state
        r = self.cfg.rules
        beats = r.beats
        crew = sorted(s.units(CREW), key=lambda e: e.id)
        guards = sorted(s.units("guard"), key=lambda e: e.id)
        out: Plan = {}
        claimed: set[Pos] = set()
        breached = breached_rooms(s)
        doors_to_seal = containment_doors(s, breached)
        sealing: set[str] = set()
        for g in guards:
            slots: list = [None] * beats
            ap = unit_ap(g, self.cfg)
            if ap <= 0:
                out[g.id] = tuple(slots)
                continue
            in_sight = [c for c in crew if cheb(g.pos, c.pos) <= gun_of(g, self.cfg).shot_range and unit_sees_unit(s, g, c, r)]
            venting = _venting(s, g.pos)
            my_room = s.map.room_of.get(g.pos)
            door = next(
                (d for d in doors_to_seal if d not in sealing and cheb(g.pos, s.map.doors[d]) <= 1 and my_room not in breached),
                None,
            )
            if door is not None:
                # Contain the breach: seal the door between us and the vacuum.
                slots[0] = Interact(door, "closed")
                sealing.add(door)
                if ap > 1 and in_sight:
                    t = min(in_sight, key=lambda c: (cheb(g.pos, c.pos), c.id))
                    slots[1] = Shoot(t.pos)
            elif venting:
                away = _flee(view, g.pos, claimed)
                if away:
                    slots[0] = Move(tuple(away))
                    claimed.add(away[-1])
            elif _beside_helm(s, g.pos):
                # O8: a boarder next to the helm takes it; that wins the mission at the end of the turn.
                slots[0] = Interact("drill", "start")
            elif s.defend and not in_sight and "drill" in s.map.consoles:
                # O8: boarders do not hunt for the crew; with nobody to shoot they make for the helm.
                self._advance_on_helm(s, g, ap, slots, claimed)
            else:
                role = g.role or self.cfg.guard_role
                if role == "suppressor":
                    self._plan_suppressor(view, g, ap, in_sight, crew, slots, claimed)
                elif role == "breacher":
                    self._plan_breacher(view, g, ap, in_sight, crew, guards, slots, claimed)
                else:
                    self._plan_patroller(view, g, ap, in_sight, crew, slots, claimed)
            out[g.id] = tuple(slots)
        return _hold_fire(s, out, beats)

    def _plan_patroller(self, view: SideView, g: Entity, ap: int, in_sight: list, crew: list, slots: list, claimed: set[Pos]) -> None:
        s, r = view.state, self.cfg.rules
        beats = r.beats
        if in_sight:
            t = min(in_sight, key=lambda c: (r.cover and covered(s, g.pos, c.pos) is not None, cheb(g.pos, c.pos), c.id))
            if r.accuracy and ap > 1 and cheb(g.pos, t.pos) > gun_of(g, self.cfg).aim_short_range:
                slots[0] = Aim()
                slots[1] = Shoot(t.pos)
                return
            slots[0] = Shoot(t.pos)
            if ap > 1:
                nxt = _predict(s, t.pos)
                slots[1 if self.alert else min(2, beats - 1)] = Shoot(nxt if nxt != g.pos else t.pos)
            if r.stance and ap > 1 and _low_wall_facing(s, g, t.pos):
                # B5: fire standing, then duck behind the low wall for the crew's reply.
                slots[min(2, beats - 1)] = Stance("crouch")
        elif crew:
            t = min(crew, key=lambda c: (cheb(g.pos, c.pos), c.id))
            path = find_path(s, g.pos, t.pos, near=True)[: r.move_range]
            path = _avoid(path, claimed)
            if r.cover:
                path = _cover_path(view, g.pos, t.pos, path, claimed) or path
            if path:
                slots[0] = Move(tuple(path))
                claimed.add(path[-1])
            if ap > 1 and cheb(path[-1] if path else g.pos, t.pos) <= gun_of(g, self.cfg).shot_range:
                slots[1] = Shoot(t.pos)
        else:
            clue = _clue(view, g.pos, 6 if self.alert else 3)
            if clue is not None:
                path = find_path(s, g.pos, clue, near=True)
                p1 = _avoid(path[: r.move_range], claimed)
                if p1:
                    slots[0] = Move(tuple(p1))
                    rest = path[len(p1) : len(p1) + r.move_range]
                    if ap > 1 and rest:
                        slots[1] = Move(tuple(rest))
                        claimed.add(rest[-1])
                    else:
                        claimed.add(p1[-1])
            else:
                step = self._patrol(s, g)
                if step:
                    slots[0] = Move(tuple(step))

    def _plan_suppressor(self, view: SideView, g: Entity, ap: int, in_sight: list, crew: list, slots: list, claimed: set[Pos]) -> None:
        """Heavy / Suppressor: locks down corridors with Overwatch lanes."""
        s, r = view.state, self.cfg.rules
        if in_sight:
            t = min(in_sight, key=lambda c: (r.cover and covered(s, g.pos, c.pos) is not None, cheb(g.pos, c.pos), c.id))
            lane = _overwatch_aim(s, g.pos, t.pos, gun_of(g, self.cfg).shot_range)
            if r.overwatch and lane is not None:
                # Lock down the lane on beat 1 (catches movers); punish standing still on beat 2.
                slots[0] = Overwatch(lane)
                if ap > 1:
                    slots[1] = Shoot(t.pos)
            else:
                slots[0] = Shoot(t.pos)
                if ap > 1:
                    slots[1] = Shoot(t.pos)
            return
        target = min(crew, key=lambda c: (cheb(g.pos, c.pos), c.id)).pos if crew else _clue(view, g.pos, 6 if self.alert else 4)
        if target is not None:
            path = find_path(s, g.pos, target, near=True)
            watch_sq = _vantage_target(s, g.pos, path, target, gun_of(g, self.cfg).shot_range)
            if r.overwatch and watch_sq is not None:
                lane = _overwatch_aim(s, g.pos, watch_sq, gun_of(g, self.cfg).shot_range)
                if lane is not None:
                    slots[0] = Overwatch(lane)
                    if ap > 1:
                        slots[1] = Overwatch(lane)
                    return
            p1 = _avoid(path[: r.move_range], claimed)
            if p1:
                slots[0] = Move(tuple(p1))
                at = p1[-1]
                claimed.add(at)
                if ap > 1 and r.overwatch:
                    watch_sq = _vantage_target(s, at, path[len(p1) :], target, gun_of(g, self.cfg).shot_range)
                    lane = _overwatch_aim(s, at, watch_sq, gun_of(g, self.cfg).shot_range) if watch_sq is not None else None
                    if lane is not None:
                        slots[1] = Overwatch(lane)
                        return
                rest = _avoid(path[len(p1) : len(p1) + r.move_range], claimed)
                if ap > 1 and rest:
                    slots[1] = Move(tuple(rest))
                    claimed.add(rest[-1])
        else:
            step = self._patrol(s, g)
            if step:
                slots[0] = Move(tuple(step))

    def _plan_breacher(
        self, view: SideView, g: Entity, ap: int, in_sight: list, crew: list, guards: list, slots: list, claimed: set[Pos]
    ) -> None:
        """Breacher: rushes aggressively when alerted and flushes cover with a grenade."""
        s, r = view.state, self.cfg.rules
        can_throw = g.grenades > 0
        if in_sight:
            t = min(in_sight, key=lambda c: (cheb(g.pos, c.pos), c.id))
            dist = cheb(g.pos, t.pos)
            # Flush a covered target with a grenade if the blast reaches them and spares allies.
            if can_throw and r.cover and covered(s, g.pos, t.pos) is not None and 1 < dist <= r.throw_range:
                path, _lean, blocked = aimed_throw(s, g.pos, t.pos, r.lean)
                land = path[-1]
                if not blocked and cheb(land, t.pos) <= r.blast_radius and _safe_blast(s, land, r.blast_radius, guards):
                    slots[0] = Throw(t.pos, slow=False)
                    if ap > 1:
                        path = _avoid(find_path(s, g.pos, t.pos, near=True)[: r.move_range], claimed)
                        if path:
                            slots[1] = Move(tuple(path), "run")
                            claimed.add(path[-1])
                    return
            if dist > gun_of(g, self.cfg).aim_short_range:
                path = _avoid(find_path(s, g.pos, t.pos, near=True)[: r.move_range], claimed)
                if path:
                    slots[0] = Move(tuple(path), "run")
                    claimed.add(path[-1])
                    if ap > 1 and cheb(path[-1], t.pos) <= gun_of(g, self.cfg).shot_range:
                        slots[1] = Shoot(t.pos)
                    return
            slots[0] = Shoot(t.pos)
            if ap > 1:
                if dist == 1 and not s.gravity:
                    slots[1] = Shove((t.pos[0] - g.pos[0], t.pos[1] - g.pos[1]))
                else:
                    nxt = _predict(s, t.pos)
                    slots[1] = Shoot(nxt if nxt != g.pos else t.pos)
            return
        if crew:
            t = min(crew, key=lambda c: (cheb(g.pos, c.pos), c.id))
            path = find_path(s, g.pos, t.pos, near=True)
            p1 = _avoid(path[: r.move_range], claimed)
            if p1:
                slots[0] = Move(tuple(p1), "run")
                at = p1[-1]
                if ap > 1:
                    if cheb(at, t.pos) <= gun_of(g, self.cfg).aim_short_range:
                        slots[1] = Shoot(t.pos)
                        claimed.add(at)
                    else:
                        p2 = _avoid(path[len(p1) : len(p1) + r.move_range], claimed)
                        if p2:
                            slots[1] = Move(tuple(p2), "run")
                            claimed.add(p2[-1])
                        elif cheb(at, t.pos) <= gun_of(g, self.cfg).shot_range:
                            slots[1] = Shoot(t.pos)
                            claimed.add(at)
                        else:
                            claimed.add(at)
                else:
                    claimed.add(at)
            elif ap > 0 and cheb(g.pos, t.pos) <= gun_of(g, self.cfg).shot_range:
                slots[0] = Shoot(t.pos)
            return
        clue = _clue(view, g.pos, 6 if self.alert else 5)
        if clue is not None:
            path = find_path(s, g.pos, clue, near=True)
            p1 = _avoid(path[: r.move_range], claimed)
            if p1:
                slots[0] = Move(tuple(p1), "run")
                rest = _avoid(path[len(p1) : len(p1) + r.move_range], claimed)
                if ap > 1 and rest:
                    slots[1] = Move(tuple(rest), "run")
                    claimed.add(rest[-1])
                else:
                    claimed.add(p1[-1])
        else:
            step = self._patrol(s, g)
            if step:
                slots[0] = Move(tuple(step))

    def _advance_on_helm(self, s: GameState, g: Entity, ap: int, slots: list, claimed: set[Pos]) -> None:
        """O8: run for the helm, opening any closed door on the way, so sealing the bridge
        only slows the boarders down."""
        path = _helm_route(s, g.pos)
        opened: set[Pos] = set()
        at = g.pos
        for beat in range(min(ap, len(slots))):
            if not path:
                break
            nxt = path[0]
            if s.char(nxt) == DOOR and not s.doors[s.map.door_at[nxt]] and nxt not in opened:
                slots[beat] = Interact(s.map.door_at[nxt], "open")
                opened.add(nxt)
            else:
                seg: list[Pos] = []
                for p in path[: self.cfg.rules.move_range]:
                    if s.char(p) == DOOR and not s.doors[s.map.door_at[p]] and p not in opened:
                        break
                    seg.append(p)
                seg = _avoid(seg, claimed)
                if not seg:
                    break
                slots[beat] = Move(tuple(seg))
                path = path[len(seg) :]
                at = seg[-1]
        if at != g.pos:
            claimed.add(at)

    def _patrol(self, s: GameState, g: Entity) -> list[Pos]:
        if not g.patrol:
            return []
        i = self.patrol_index.get(g.id, 0) % len(g.patrol)
        if g.pos == g.patrol[i]:
            i = (i + 1) % len(g.patrol)
            self.patrol_index[g.id] = i
        path = find_path(s, g.pos, g.patrol[i])
        return path[: max(1, self.cfg.rules.run_threshold - 1)]


def _helm_route(s: GameState, start: Pos) -> list[Pos]:
    """O8: the shortest walk from `start` to a square beside the helm, treating closed doors as
    open (a boarder opens them on the way). Empty when there is no way at all."""
    helm = s.map.consoles["drill"].pos

    def open_(p: Pos) -> bool:
        return s.char(p) == DOOR or not s.blocks_move(p)

    def step(a: Pos, b: Pos) -> bool:
        if not open_(b):
            return False
        dx, dy = b[0] - a[0], b[1] - a[1]
        return not (dx and dy) or (open_((a[0] + dx, a[1])) and open_((a[0], a[1] + dy)))

    parent: dict[Pos, Pos | None] = {start: None}
    q = deque([start])
    while q:
        c = q.popleft()
        if cheb(c, helm) <= 1 and c != start:
            return path_to(parent, c)
        for d in DIRS8:
            n = add(c, d)
            if n not in parent and step(c, n):
                parent[n] = c
                q.append(n)
    return []


def _beside_helm(s: GameState, p: Pos) -> bool:
    """O8: whether a guard at `p` can work the helm in a defence mission."""
    c = s.map.consoles.get("drill")
    return s.defend and not s.helm_taken and c is not None and cheb(p, c.pos) <= 1


def _low_wall_facing(s: GameState, g: Entity, threat: Pos) -> bool:
    """B5: is there a low wall next to `g` that would screen it from `threat` if it crouched?"""
    probe = type(g)(g.id, g.kind, g.pos, stance="crouch")
    return screen_square(s, probe, threat) is not None


def _cover_path(view: SideView, at: Pos, threat: Pos, default: list[Pos], claimed: set[Pos]) -> list[Pos]:
    """K2: a path to a reachable square with cover facing `threat` that is no further
    from it than where the default path ends. Empty if there is none."""
    s = view.state
    end = default[-1] if default else at
    limit = cheb(end, threat)
    parent = reachable(view, at)
    best = None
    for q in parent:
        if q in claimed or cheb(q, threat) > limit or covered(s, threat, q) is None:
            continue
        key = (cheb(q, threat), q)
        if best is None or key < best[0]:
            best = (key, q)
    if best is None or best[1] == at:
        return []
    return path_to(parent, best[1])


def _where(start: Pos, slots: Sequence[Any], beat: int) -> Pos:
    at = start
    for a in slots[: beat + 1]:
        if isinstance(a, Move) and a.path:
            at = a.path[-1]
    return at


def _hold_fire(s: GameState, plan: Plan, beats: int) -> Plan:
    """Drop shots whose line passes an ally's planned square on that beat. Guards
    know where their own side will be, as any player would."""
    out = dict(plan)
    for gid, slots in plan.items():
        g = s.entities[gid]
        new = list(slots)
        for b, a in enumerate(slots):
            if not isinstance(a, Shoot):
                continue
            me = _where(g.pos, slots, b)
            allies = {_where(s.entities[o].pos, os, b) for o, os in plan.items() if o != gid}
            pts = s.fire_line(me, a.aim)[1:]
            if any(p in allies for p in pts):
                new[b] = None
        out[gid] = tuple(new)
    return out


def _predict(s: GameState, p: Pos) -> Pos:
    """The square a crew member at p is most likely to step into next."""
    field = distance_field(s, goal_squares(s))
    here = field.get(p)
    if here is None:
        return p
    best = p
    for d in DIRS8:
        n = add(p, d)
        if field.get(n, 999) < field.get(best, 999) and s.can_step(p, n):
            best = n
    return best


def _avoid(path: list[Pos], claimed: set[Pos]) -> list[Pos]:
    while path and path[-1] in claimed:
        path = path[:-1]
    return path


def _clue(view: SideView, at: Pos, memory: int = 3) -> Pos | None:
    k = view.knowledge
    if k.markers:
        m = max(k.markers, key=lambda m: (m.turn, m.beat, -cheb(at, m.centre())))
        return m.centre()
    recent = [(t, b, pos) for eid, (pos, t, b) in k.last_known.items() if view.turn - t <= memory]
    if recent:
        return max(recent)[2]
    return None


def breached_rooms(s: GameState) -> set[str]:
    """Rooms next to an open breach whose air has not yet run out."""
    out = set()
    breaches = [p for w, p in s.map.windows.items() if s.windows[w] == "broken"]
    breaches += sorted(h for h in s.holes if s.hull_hole(h))  # X6
    for wp in breaches:
        for d in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            n = (wp[0] + d[0], wp[1] + d[1])
            room = s.map.room_of.get(n)
            if room and s.pressure.get(n, 0) > 0:
                out.add(room)
    return out


def containment_doors(s: GameState, rooms: set[str]) -> list[str]:
    """Open doors that join a breached room to a room with air."""
    out = []
    for did, dp in sorted(s.map.doors.items()):
        if not s.doors[did]:
            continue
        sides = {s.map.room_of.get((dp[0] + dx, dp[1] + dy)) for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0))}
        sides.discard(None)
        if sides & rooms and sides - rooms:
            out.append(did)
    return out


def _venting(s: GameState, p: Pos) -> bool:
    return any(breaches and p in zone and s.pressure.get(p, 0) > 0 for zone, breaches in s.air_zones())


def _flee(view: SideView, at: Pos, claimed: set[Pos]) -> list[Pos]:
    s = view.state
    parent = reachable(view, at)
    best = None
    for p in parent:
        if p == at or p in claimed:
            continue
        safe = not _venting(s, p) and s.map.room_of.get(p) not in breached_rooms(s)
        score = (safe, -cheb(p, at))
        if best is None or score > best[0]:
            best = (score, p)
    return path_to(parent, best[1]) if best else []


def _overwatch_aim(s: GameState, origin: Pos, target: Pos, shot_range: int) -> Pos | None:
    """Extend the line from `origin` through `target` as far as `shot_range` before a wall,
    so a Suppressor's Overwatch lane covers the corridor through the target."""
    if origin == target or not s.map.in_bounds(target):
        return None
    dx, dy = target[0] - origin[0], target[1] - origin[1]
    span = max(abs(dx), abs(dy))
    if span == 0:
        return None
    scale = shot_range / span
    far = (
        max(0, min(s.map.width - 1, origin[0] + round(dx * scale))),
        max(0, min(s.map.height - 1, origin[1] + round(dy * scale))),
    )
    pts = line(origin, far)[1:]
    best: Pos | None = None
    for p in pts:
        if cheb(origin, p) > shot_range or not s.map.in_bounds(p) or s.blocks_effect(p):
            break
        best = p
    if best is not None:
        return best
    if cheb(origin, target) <= shot_range:
        return target
    return None


def _clear_lane(s: GameState, a: Pos, b: Pos) -> bool:
    """True when no wall or closed door blocks the shot line from `a` to `b`."""
    if a == b:
        return False
    return not any(s.blocks_effect(p) for p in s.fire_line(a, b)[1:])


def _vantage_target(s: GameState, origin: Pos, path: list[Pos], fallback: Pos, shot_range: int) -> Pos | None:
    """Furthest square along `path` (at least 2 away, within `shot_range`) that `origin`
    has a clear shot line to, for a Suppressor watching an approach lane."""
    best: Pos | None = None
    for p in path:
        d = cheb(origin, p)
        if 2 <= d <= shot_range and _clear_lane(s, origin, p):
            best = p
    if best is not None:
        return best
    if 2 <= cheb(origin, fallback) <= shot_range and _clear_lane(s, origin, fallback):
        return fallback
    return None


def _safe_blast(s: GameState, centre: Pos, radius: int, guards: list) -> bool:
    """True when no living guard stands within `radius` of `centre`."""
    return all(cheb(g.pos, centre) > radius for g in guards if g.alive)


class RandomGuard:
    """Guards that pick random legal actions. A baseline."""

    name = "random"

    def __init__(self, seed: int, cfg: Config) -> None:
        self.rng = random.Random(seed)
        self.cfg = cfg

    def plan(self, view: SideView) -> Plan:
        return random_plan(view, self.rng)
