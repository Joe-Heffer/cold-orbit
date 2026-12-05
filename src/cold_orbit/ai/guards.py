"""Scripted guards. Deterministic given the guard side's view and a seed.

Behaviour per guard, in priority order:
1. Crew in sight: shoot where they stand now (beat 1), then where they are
   likely to be next, one step towards their goal (beat 3). Crew out of cover
   from this guard's square are preferred (K1 to K4). A guard beside a low wall
   facing them crouches on beat 3 instead of the follow-up shot (B5). A target
   beyond `aim_short_range` gets one steadier shot instead: aim (beat 1), then
   fire where it stood (beat 2) (A4).
2. Crew seen by another guard: close in (beat 1), ending in cover facing them
   if a covered square is no further away, then fire at their square (beat 2).
3. Clues (a recent last known position or noise marker): move to investigate.
4. Otherwise: walk the patrol route quietly.
A guard in a venting room moves away from the breach first.
"""

from __future__ import annotations

import random

from ..config import Config
from ..engine.actions import Aim, Interact, Move, Plan, Shoot, Stance, unit_ap
from ..engine.cover import covered
from ..engine.grid import Pos, cheb, line
from ..engine.stance import screen_square, unit_sees_unit
from ..engine.state import CREW, GameState
from ..engine.view import SideView
from .options import reachable
from .paths import distance_field, find_path, goal_squares, path_to


class GuardAI:
    name = "ai"

    def __init__(self, seed: int, cfg: Config, alert: bool = False):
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
        out: Plan = {}
        claimed: set[Pos] = set()
        breached = breached_rooms(s)
        doors_to_seal = containment_doors(s, breached)
        sealing: set[str] = set()
        for g in sorted(s.units("guard"), key=lambda e: e.id):
            slots: list = [None] * beats
            ap = unit_ap(g, self.cfg)
            if ap <= 0:
                out[g.id] = tuple(slots)
                continue
            in_sight = [c for c in crew if cheb(g.pos, c.pos) <= r.shot_range and unit_sees_unit(s, g, c, r)]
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
            elif in_sight:
                t = min(in_sight, key=lambda c: (r.cover and covered(s, g.pos, c.pos) is not None, cheb(g.pos, c.pos), c.id))
                if r.accuracy and ap > 1 and cheb(g.pos, t.pos) > r.aim_short_range:
                    slots[0] = Aim()
                    slots[1] = Shoot(t.pos)
                    out[g.id] = tuple(slots)
                    continue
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
                if ap > 1 and cheb(path[-1] if path else g.pos, t.pos) <= r.shot_range:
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
            out[g.id] = tuple(slots)
        return _hold_fire(s, out, beats)

    def _patrol(self, s: GameState, g) -> list[Pos]:
        if not g.patrol:
            return []
        i = self.patrol_index.get(g.id, 0) % len(g.patrol)
        if g.pos == g.patrol[i]:
            i = (i + 1) % len(g.patrol)
            self.patrol_index[g.id] = i
        path = find_path(s, g.pos, g.patrol[i])
        return path[: max(1, self.cfg.rules.run_threshold - 1)]


def _low_wall_facing(s: GameState, g, threat: Pos) -> bool:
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


def _where(start: Pos, slots, beat: int) -> Pos:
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
            pts = line(me, a.aim)[1:]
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
    from ..engine.grid import DIRS8, add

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
    for zone, breaches in s.air_zones():
        if breaches and p in zone and s.pressure.get(p, 0) > 0:
            return True
    return False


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


class RandomGuard:
    """Guards that pick random legal actions. A baseline."""

    name = "random"

    def __init__(self, seed: int, cfg: Config):
        self.rng = random.Random(seed)
        self.cfg = cfg

    def plan(self, view: SideView) -> Plan:
        from .crew_random import random_plan

        return random_plan(view, self.rng)
