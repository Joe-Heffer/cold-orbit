"""A step-driven, JSON-in JSON-out game session for the browser front end.

The page runs this module under Pyodide. The player takes the crew and the guard
AI plays the guards. Nothing here changes a rule: it only wraps `new_game`,
`make_view`, `validate_plan` and `iter_turn`, and it gives the page what a
`SideView` allows and no more.
"""

from __future__ import annotations

import json
import tomllib
from functools import lru_cache
from typing import TYPE_CHECKING, Any

from . import replay
from .ai.options import reachable
from .ai.paths import path_to
from .ai.policy import make_policy
from .config import ITEMS, KIT_FIELDS, Config
from .engine.abilities import BOND_ABILITIES, abilities_of
from .engine.actions import (
    Plan,
    charge_requirement,
    empty_plan,
    interact_requirement,
    plan_from_dict,
    plan_to_dict,
    unit_ap,
    validate_plan,
)
from .engine.combat import (
    bank_segments,
    blast_squares,
    cover_for,
    heavy_cover,
    hit_chance,
    lean_origin,
    pinned_down,
    role_aim_offset,
    trace_line,
)
from .engine.events import EK, dodged_shot_ids
from .engine.grid import DIRECTIONS, DIRS4, add, cheb, to_pos
from .engine.maploader import parse_map
from .engine.mission import new_game
from .engine.physics import aimed_throw
from .engine.resolve import iter_turn
from .engine.state import (
    CANISTER,
    CHARGE,
    CRATE,
    CREW,
    DECOY,
    GRENADE,
    GUARD,
    STANCES,
    UNIT,
    CrewStart,
    GameState,
    StaticMap,
)
from .engine.view import SideView, make_view
from .engine.vision import visible_tiles
from .engine.weapons import gun, gun_of, shot_range, weapon_catalogue, weapon_id
from .game import GameRecord, TurnRecord
from .ui.eventlog import side_text, visible_to
from .ui.render import tile_glyph, unit_glyph

if TYPE_CHECKING:
    from .campaign.config import CampaignConfig

GUARD_SEED_OFFSET = 7919  # same offset as the hot-seat game, so seeds match the terminal

# Motion events the plan ghost traces, and the cause each one shows as.
_MOTION_CAUSE = {
    EK.MOVED: None,
    EK.DRIFTED: "drift",
    EK.VENT_PULLED: "vent",
    EK.ICE_SLID: "ice",
    EK.SHOVED: "shove",
}


def _dumps(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"))


@lru_cache(maxsize=16)
def _parse_config(cfg_text: str) -> Config:
    return Config.model_validate(tomllib.loads(cfg_text))


@lru_cache(maxsize=16)
def _parse_map(map_text: str) -> StaticMap:
    return parse_map(map_text)


@lru_cache(maxsize=16)
def _parse_campaign(cfg_text: str, campaign_items: tuple[tuple[str, str], ...]) -> tuple[Config, CampaignConfig]:
    from .campaign.config import campaign_from_texts

    cfg = _parse_config(cfg_text)
    cc = campaign_from_texts(dict(campaign_items), cfg)
    return cfg, cc


def _pos(p) -> list[int]:
    return [p[0], p[1]]


def _rows(m: StaticMap, fn) -> list[str]:
    return ["".join(fn((x, y)) for x in range(m.width)) for y in range(m.height)]


class Session:
    """One mission with the crew played by a person."""

    def __init__(
        self,
        map_text: str,
        cfg_text: str,
        seed: int = 0,
        guard_policy: str = "ai",
        crew_start: list[CrewStart] | None = None,
        env: dict[str, Any] | None = None,
    ) -> None:
        self.cfg: Config = _parse_config(cfg_text)
        self.smap: StaticMap = _parse_map(map_text)
        self.seed = seed
        self.guard = make_policy(guard_policy, GUARD, seed + GUARD_SEED_OFFSET, self.cfg)
        self.auto = make_policy("greedy", CREW, seed, self.cfg)
        self.state, setup = new_game(self.smap, self.cfg, seed, crew_start, env=env)
        self.rec = GameRecord(self.smap.name, self.smap.source, self.cfg, {CREW: "human", GUARD: self.guard.name}, seed, setup)
        self.rec.crew_start = crew_start
        self.rec.unit_sides = {u.id: u.side for u in self.state.units(alive=False) if u.side is not None}
        self._guard_plan: Plan | None = None
        self._plan_guards()

    def _plan_guards(self) -> None:
        if self.state.outcome:
            self._guard_plan = None
            return
        gv = make_view(self.state, GUARD, self.cfg)
        gp = self.guard.plan(gv)
        self._drop_invalid(gv, GUARD, gp)
        self._guard_plan = gp

    # ----- what the page may know ---------------------------------------------------
    def info(self) -> dict[str, Any]:
        """Facts that never change during the mission (the briefing)."""
        m, r = self.smap, self.cfg.rules
        return {
            "name": m.name,
            "width": m.width,
            "height": m.height,
            "static": _rows(m, lambda p: m.char(p)),
            "rooms": sorted(m.rooms),
            "room_of": _rows(m, lambda p: "." if p not in m.room_of else "#"),
            "room_grid": [[m.room_of.get((x, y)) for x in range(m.width)] for y in range(m.height)],
            "pipes": {k: _pos(p) for k, p in m.pipes.items()},
            "extraction_room": m.extraction_room,
            "doors": {k: _pos(p) for k, p in m.doors.items()},
            "windows": {k: _pos(p) for k, p in m.windows.items()},
            "consoles": {k: {"kind": c.kind, "pos": _pos(c.pos)} for k, c in m.consoles.items()},
            "circuits": sorted(m.circuits),
            "crew_roles": {
                u.id: {"role": u.role, "abilities": abilities_of(u, self.cfg)}
                for u in self.state.units(CREW, alive=False)
                if u.role is not None
            },
            "rules": {
                "extraction": r.extraction,
                "beats": r.beats,
                "ap": r.ap,
                "wounded_ap": r.wounded_ap,
                "move_range": r.move_range,
                "run_threshold": r.run_threshold,
                "stance": r.stance,
                "sneak_range": r.sneak_range,
                "crawl_range": r.crawl_range,
                "prone_sight_range": r.prone_sight_range,
                "shot_range": r.shot_range,
                "throw_range": r.throw_range,
                "decoy_range": r.decoy_range,
                "blast_radius": r.blast_radius,
                "flashbang": r.flashbang,
                "flash_radius": r.flash_radius,
                "flash_beats": r.flash_beats,
                "charge_fuse": r.charge_fuse,
                "bond_sync": r.bond_sync,
                "bond_aim_bonus": r.bond_aim_bonus,
                "bond_pierce_cover": r.bond_pierce_cover,
                "overwatch": r.overwatch,
                "cover": r.cover,
                "cover_penalty": r.cover_penalty,
                "heavy_cover_penalty": r.heavy_cover_penalty,
                "flank_bonus": r.flank_bonus,
                "accuracy": r.accuracy,
                "lean": r.lean,
                "telegraph": r.telegraph,
                "pinned_ap_loss": r.pinned_ap_loss,
                "sight_range": r.sight_range,
                "max_turns": r.max_turns,
            },
            "weapons": weapon_catalogue(self.cfg),  # E3
            "kit_capacity": r.kit_capacity,  # E1
            "kit_size": r.kit_size.model_dump(),
            "conditions": ["enemy_seen", "noise_in_area", "ally_wounded"],
            "sync_cues": [
                {
                    "name": b.name,
                    "label": b.label or b.name,
                    "roles": list(b.roles),
                    "summary": b.summary,
                }
                for b in BOND_ABILITIES.values()
            ],
            "seed": self.seed,
        }

    def view_dict(self, state: GameState | None = None) -> dict[str, Any]:
        """The crew's view of `state` (default: now). Positional environment is
        masked on squares the crew cannot see; global switches are always shown."""
        planning = state is None
        state = state or self.state
        enemy_plan = self._guard_plan if planning and self.cfg.rules.telegraph and not state.outcome else None
        v = make_view(state, CREW, self.cfg, enemy_plan=enemy_plan)
        return self._view_dict_from(state, v)

    def _view_dict_from(self, state: GameState, v: SideView) -> dict[str, Any]:
        s, m = v.state, state.map
        k = v.knowledge
        vis = v.visible
        limit = state.turn_limit or self.cfg.rules.max_turns  # O7

        def glyph(p):
            if p in vis or p in s.holes:  # X7: every hole is known
                return tile_glyph(s, p)
            c = m.char(p)
            return {"+": "+", "W": "W"}.get(c, c)

        ents = []
        for e in s.entities.values():
            if not e.present:
                continue
            d: dict[str, Any] = {
                "id": e.id,
                "kind": e.kind,
                "pos": _pos(e.pos),
                "side": e.side,
                "glyph": unit_glyph(e)
                if e.kind == UNIT
                else {CRATE: "o", CANISTER: "*", GRENADE: "!", DECOY: "d", CHARGE: "c"}.get(e.kind, "?"),
                "status": e.status,
                "pinned": e.pinned,
                "stance": e.stance,
            }
            if e.kind == GRENADE and e.flash:
                d["flash"] = True
            if e.kind == UNIT:
                d["stunned"] = e.stunned  # F4: beats of stun left (between turns: beats 1 to N of the next turn)
                d["role"] = e.role
                d["hp"] = e.hp
                d["max_hp"] = e.max_hp
            if e.kind == CHARGE:
                d["blows"] = self._when(e.fuse)
                d["owner"] = e.owner
            if e.kind == UNIT and e.side != CREW:
                d["seen"] = e.id in k.visible
                d["tagged"] = e.id in k.tags
            ents.append(d)
        units = []
        for u in sorted(s.units(CREW, alive=False), key=lambda e: e.id):
            units.append(
                {
                    "id": u.id,
                    "role": u.role,
                    "glyph": unit_glyph(u),
                    "status": u.status,
                    "hp": u.hp,
                    "max_hp": u.max_hp,
                    "pinned": u.pinned,
                    "stance": u.stance,
                    "pos": _pos(u.pos),
                    "ap": unit_ap(u, self.cfg) if u.alive else 0,
                    "grenades": u.grenades,
                    "slow_grenades": u.slow_grenades,
                    "decoys": u.decoys,
                    "charges": u.charges,
                    "flashbangs": u.flashbangs,
                    "stunned": u.stunned,
                    "item": u.item,
                    "tether": u.tether,
                    "suit_air": max(0, self.cfg.rules.suit_air - u.vacuum_beats),
                    "suit_air_max": self.cfg.rules.suit_air,
                    "drifting": list(u.vel) if u.vel != (0, 0) else None,
                    "abilities": abilities_of(u, self.cfg) if u.role else [],
                    "weapon": weapon_id(u, self.cfg),  # E3
                    "shot_range": shot_range(u, self.cfg),
                }
            )
        doors = {d: {"pos": _pos(p), "open": s.doors[d] if p in vis else None} for d, p in m.doors.items()}
        windows = {w: {"pos": _pos(p), "state": s.windows[w] if p in vis else None} for w, p in m.windows.items()}
        pipes = {k: {"pos": _pos(p), "broken": s.pipes[k] if p in vis else None} for k, p in m.pipes.items()}
        return {
            "turn": state.turn,
            "turn_limit": limit,
            "turns_left": max(limit - state.turn, 0) if limit else None,
            "outcome": state.outcome,
            "outcome_reason": state.outcome_reason,
            "grid": _rows(m, glyph),
            "visible": _rows(m, lambda p: "1" if p in vis else "0"),
            "dark": _rows(m, lambda p: "0" if s.lit(p) else "1"),
            "noise": _rows(m, lambda p: "1" if any(mk.contains(p) for mk in k.markers) else "0"),
            "entities": ents,
            "units": units,
            "telegraphs": [t.to_dict() for t in v.telegraphs],
            "last_known": [
                {"id": eid, "pos": _pos(pos), "turn": t, "beat": b}
                for eid, (pos, t, b) in sorted(k.last_known.items())
                if eid not in k.visible
            ],
            "markers": [{"area": list(mk.area), "noise": mk.noise, "turn": mk.turn, "beat": mk.beat} for mk in k.markers],
            "tags": dict(k.tags),
            "enemy_roster": list(v.enemy_roster),
            "env": {
                "gravity": s.gravity,
                "power": dict(s.power),
                "doors": doors,
                "windows": windows,
                "pipes": pipes,
                "holes": [{"pos": _pos(h), "hull": m.is_hull(h)} for h in sorted(s.holes)],
                "objective_done": s.objective_done,
                # O8: a defence mission: the crew hold the helm (the C console) against boarders
                "defend": s.defend,
                "helm_taken": s.helm_taken,
                # O3, O4: side jobs
                "caches": [
                    {"id": c.id, "pos": _pos(c.pos), "taken_by": s.loot.get(c.id)} for c in m.consoles.values() if c.kind == "cache"
                ],
                "transmitter": (
                    {"pos": _pos(m.consoles["transmitter"].pos), "job": s.transmitter_job, "planted_by": s.transmitter}
                    if "transmitter" in m.consoles and s.transmitter_job
                    else None
                ),
            },
        }

    # ----- planning -----------------------------------------------------------------
    def options(self, uid: str, at: list[int] | None = None) -> dict[str, Any]:
        """What the unit can aim at from `at` (default: where it stands now)."""
        v = make_view(self.state, CREW, self.cfg)
        s = v.state
        e = s.entities[uid]
        here = to_pos(at) if at else e.pos
        parent = reachable(v, here)
        moves = {f"{p[0]},{p[1]}": [_pos(q) for q in path_to(parent, p)] for p in parent if p != here}
        reach = shot_range(e, self.cfg)  # E3
        banks = [_pos(p) for p in s.map.all_positions() if cheb(here, p) <= reach and s.blocks_effect(p) and s.map.char(p) != "+"]
        interacts: list[dict[str, Any]] = []
        blocked: list[dict[str, Any]] = []
        feats = [
            *s.map.doors,
            *(["gravity"] if "gravity" in s.map.consoles else []),
            *(c for c in s.map.consoles if c.startswith("power:")),
            *(["drill"] if "drill" in s.map.consoles else []),
            *(c for c, k in s.map.consoles.items() if k.kind in ("cache", "transmitter")),
        ]
        side_vals = {"cache": ("take",), "transmitter": ("plant",)}
        for f in feats:
            con = s.map.consoles.get(f)
            vals = (
                ("open", "closed")
                if f in s.map.doors
                else ("start",)
                if f == "drill"
                else side_vals[con.kind]
                if con is not None and con.kind in side_vals
                else ("on", "off")
            )
            for val in vals:
                why = interact_requirement(s, e, f, val, here, self.cfg)
                if why is None:
                    interacts.append({"feature": f, "value": val})
                elif con is not None and cheb(here, con.pos) <= 1:
                    # Next to a console this unit cannot work: say why, so "Use" never fails silently.
                    blocked.append({"feature": f, "value": val, "reason": why})
        allies = [u.id for u in s.units(CREW) if u.id != uid]
        charges = []
        if e.charges:
            for d in DIRS4:
                w = add(here, d)
                if charge_requirement(s, w, here) is None:
                    charges.append(self._charge_info(s, w, d))
        walks = self._charge_walks(s, e, here, parent, {tuple(c["wall"]) for c in charges})
        return {
            "charges": charges,
            "charge_walks": walks,
            "moves": moves,
            "banks": banks,
            "interacts": interacts,
            "blocked": blocked,
            "tags": sorted(v.knowledge.visible),
            "allies": allies,
            "dirs": {n: list(d) for n, d in DIRECTIONS.items()},
        }

    def preview_shot(
        self,
        uid: str,
        at: list[int],
        aim: list[int],
        bounce: list[int] | None = None,
        positions: dict[str, list[int]] | None = None,
        stances: dict[str, str] | None = None,
        allow_lean: bool = True,
    ) -> dict[str, Any]:
        """Where a shot from `at` would stop, given only what the crew know (hidden
        guards are not on the crew's board, so a shot may still hit one). `positions`
        places crew members where the plan puts them on that beat, so a shot through
        an ally's planned square shows as hitting that ally. `stances` does the same
        for the crew's planned stances (B5: a screened unit behind a low wall stops
        the shot on the wall). When `allow_lean` is true (plain Shoot, not Overwatch
        or Bank), lean (Y1 to Y3) applies."""
        v = make_view(self.state, CREW, self.cfg)
        s = v.state
        r = self.cfg.rules
        for cid, p in (positions or {}).items():
            e = s.entities.get(cid)
            if e is not None and e.side == CREW and e.alive:
                e.pos = (int(p[0]), int(p[1]))
        for cid, st in (stances or {}).items():
            e = s.entities.get(cid)
            if e is not None and e.side == CREW and st in STANCES:
                e.stance = st
        if uid in s.entities:
            s.entities[uid].pos = to_pos(at)
        here, a = to_pos(at), to_pos(aim)
        g = gun_of(s.entities[uid], self.cfg) if uid in s.entities else gun(self.cfg, None)  # E3
        lean = None
        if bounce:
            segs = bank_segments(s, here, to_pos(bounce), a) or [(here, to_pos(bounce))]
        else:
            if allow_lean and r.lean and uid in s.entities:
                lean = lean_origin(s, s.entities[uid], a, g.shot_range, r.stance)
            segs = [(lean or here, a)]
        squares, stop = trace_line(s, uid, segs, g.shot_range, screens=r.stance)
        cover = cover_for(s, r, segs, squares) if stop and stop[0] == "unit" else None
        target = s.entities.get(stop[1]) if cover is not None and stop else None
        wounds_through = target is not None and pinned_down(target)  # K4: cover saves a unit once
        reached = r.accuracy and stop is not None and stop[0] == "unit"
        flanked = bool(r.cover and stop and stop[0] == "unit" and cover is None)
        offset = role_aim_offset(self.cfg, s.entities.get(uid))
        return {
            "squares": [_pos(p) for p in squares],
            "end": _pos(squares[-1]) if squares else _pos(lean or here),
            "lean": _pos(lean) if lean else None,
            "stop": {"kind": stop[0], "ref": stop[1] if isinstance(stop[1], str) else _pos(stop[1])} if stop else None,
            "cover": _pos(cover) if cover else None,  # K4: the unit hit would be pinned, not wounded...
            "pinned_down": wounds_through,  # ...unless it is already pinned down: then it is wounded
            "flanked": flanked,
            # A2, A5: hit chance at the first unit on the line, plain and after Aim (A4).
            "chance": hit_chance(
                r, len(squares), covered=cover is not None, heavy=heavy_cover(s, r, cover), flanked=flanked, role_offset=offset, gun=g
            )
            if reached
            else None,
            "aimed_chance": hit_chance(
                r,
                len(squares),
                aimed=True,
                covered=cover is not None,
                heavy=heavy_cover(s, r, cover),
                flanked=flanked,
                role_offset=offset,
                gun=g,
            )
            if reached
            else None,
        }

    def preview_throw(self, at: list[int], aim: list[int]) -> dict[str, Any]:
        """Where a grenade would land, which squares its blast covers and which squares
        a flashbang landing there would stun (F2). A throw round a door jamb leans out
        (`lean`, Y5); one that cannot leave the thrower's square is `blocked` (G1)."""
        v = make_view(self.state, CREW, self.cfg)
        s = v.state
        path, lean, blocked = aimed_throw(s, to_pos(at), to_pos(aim), self.cfg.rules.lean)
        land = path[-1]
        return {
            "path": [_pos(p) for p in path],
            "land": _pos(land),
            "lean": _pos(lean) if lean else None,
            "blocked": blocked,
            "blast": [_pos(p) for p in blast_squares(s, land, self.cfg.rules.blast_radius)],
            "flash": [_pos(p) for p in blast_squares(s, land, self.cfg.rules.flash_radius)],
        }

    def _when(self, fuse: int) -> dict[str, int]:
        """Turn and beat of an absolute beat number (see `Ctx.abs_beat`)."""
        beats = self.cfg.rules.beats
        return {"turn": (fuse - 1) // beats, "beat": (fuse - 1) % beats + 1}

    def _charge_info(self, s: GameState, wall, d, probe: GameState | None = None) -> dict[str, Any]:
        """X4 to X6: what blowing `wall` would do, as far as the crew know. `d` points
        from the planter into the wall. `probe` is a scratch clone of `s` to reuse
        across many walls."""
        m = s.map
        hull = m.is_hull(wall)
        near = m.room_of.get((wall[0] - d[0], wall[1] - d[1]))
        far = None if hull else m.room_of.get(add(wall, d))
        probe = probe if probe is not None else s.clone()
        had = wall in probe.holes
        probe.holes.add(wall)
        blast = [_pos(p) for p in blast_squares(probe, wall, self.cfg.rules.blast_radius)]
        if not had:
            probe.holes.discard(wall)
        return {
            "wall": _pos(wall),
            "hull": hull,
            "room": near,
            "into": far,
            "blast": blast,
        }

    def _charge_walks(self, s: GameState, e, here, parent, skip: set) -> list[dict[str, Any]]:
        """X1 for the planner: plain walls this unit could walk up to in one run move and
        then charge on its next action. Each wall keeps the shortest walk; walls it can
        already reach from `here` (`skip`) are left out."""
        if not e.charges:
            return []
        best: dict[tuple[int, int], tuple[list, tuple, tuple]] = {}
        for stand in parent:
            if stand == here:
                continue
            path = path_to(parent, stand)
            if len(path) > self.cfg.rules.move_range:
                continue
            for d in DIRS4:
                w = add(stand, d)
                if w in skip or charge_requirement(s, w, stand) is not None:
                    continue
                if w not in best or len(path) < len(best[w][0]):
                    best[w] = (path, stand, d)
        out = []
        probe = s.clone()
        for w, (path, stand, d) in sorted(best.items()):
            info = self._charge_info(s, w, d, probe)
            info["stand"] = _pos(stand)
            info["path"] = [_pos(q) for q in path]
            out.append(info)
        return out

    def reach(self, pos: list[int]) -> list[list[int]]:
        """Squares a unit at `pos` could walk to in one action, as far as the crew know."""
        v = make_view(self.state, CREW, self.cfg)
        here = to_pos(pos)
        return [_pos(p) for p in reachable(v, here) if p != here]

    def blank_plan(self) -> Plan:
        return empty_plan(self.state, CREW, self.cfg)

    def validate(self, plan_d: dict[str, list]) -> list[str]:
        v = make_view(self.state, CREW, self.cfg)
        return validate_plan(v.state, CREW, self._full_plan(plan_d), self.cfg)

    def auto_plan(self) -> dict[str, list]:
        enemy_plan = self._guard_plan if self.cfg.rules.telegraph and not self.state.outcome else None
        v = make_view(self.state, CREW, self.cfg, enemy_plan=enemy_plan)
        plan = self.auto.plan(v)
        self._drop_invalid(v, CREW, plan)
        return plan_to_dict(plan)

    def _full_plan(self, plan_d: dict[str, list]) -> Plan:
        plan = self.blank_plan()
        plan.update(plan_from_dict(plan_d))
        return plan

    def _drop_invalid(self, view: SideView, side: str, plan: Plan) -> list[str]:
        errs = validate_plan(view.state, side, plan, self.cfg)
        for uid in {e.split(":")[0].split(" ")[0] for e in errs}:
            if uid in plan:
                plan[uid] = (None,) * self.cfg.rules.beats
        return errs

    def project(self, plan_d: dict[str, list]) -> dict[str, Any]:
        """Project the crew's joint state beat by beat (1..beats) using only the
        crew's redacted SideView and no enemy plan. Never mutates `self.state`
        and never reveals hidden enemies."""
        if self.state.outcome:
            return {"beats": []}
        v = make_view(self.state, CREW, self.cfg)
        base_vis = v.visible
        base_holes = set(v.state.holes)
        base_doors = dict(v.state.doors)
        prev_pos = {u.id: u.pos for u in v.state.units(CREW, alive=False)}
        pending_slow: set[str] = {e.id for e in v.state.entities.values() if e.kind == GRENADE and e.present and not e.flash}
        start = v.state
        all_squares = list(start.map.all_positions())
        base_air = {p for p in all_squares if start.has_air(p)}
        base_dark = {p for p in all_squares if not start.lit(p)}
        base_power = dict(start.power)
        base_venting = self._venting(start)
        prev_venting, prev_power = base_venting, base_power
        others_pos = {e.id: e.pos for e in start.entities.values() if e.present and e.side != CREW}
        cp = self._full_plan(plan_d)
        beats_out: list[dict[str, Any]] = []
        r = self.cfg.rules
        for beat, s, evs in iter_turn(start, {CREW: cp, GUARD: {}}, self.cfg):
            proj_vis = visible_tiles(s, CREW, self.cfg.rules)
            opened_sight = sorted(p for p in proj_vis - base_vis if s.air_tile(p))
            crew_out: dict[str, dict[str, Any]] = {}
            summary: list[str] = []
            for u in sorted(s.units(CREW, alive=False), key=lambda e: e.id):
                walk_path: list[list[int]] = []
                drift_path: list[list[int]] = []
                slid = False
                bumped = False
                for ev in evs:
                    if ev.actor != u.id:
                        continue
                    if ev.kind == EK.MOVED and "path" in ev.data:
                        walk_path = [_pos(p) for p in ev.data["path"]]
                    elif ev.kind in (EK.DRIFTED, EK.VENT_PULLED) and ev.pos is not None:
                        frm = ev.data.get("from")
                        if frm is not None and not drift_path:
                            drift_path.append(_pos(frm))
                        drift_path.append(_pos(ev.pos))
                    elif ev.kind == EK.ICE_SLID:
                        slid = True
                    elif ev.kind == EK.BLOCKED:
                        bumped = True
                crew_out[u.id] = {
                    "pos": _pos(u.pos),
                    "from_pos": _pos(prev_pos.get(u.id, u.pos)),
                    "stance": u.stance,
                    "status": u.status,
                    "stunned": u.stunned,
                    "drifting": list(u.vel) if u.vel != (0, 0) else None,
                    "walk_path": walk_path,
                    "drift_path": drift_path,
                    "slid": slid,
                    "bumped": bumped,
                    "suit_air": max(0, r.suit_air - u.vacuum_beats),
                    "ejected": any(ev.kind == EK.EJECTED and ev.target == u.id for ev in evs),
                }
                if drift_path:
                    summary.append(f"{u.role or u.id} drifts → {u.pos[0]},{u.pos[1]}")
                elif slid:
                    summary.append(f"{u.role or u.id} slides on ice → {u.pos[0]},{u.pos[1]}")
                prev_pos[u.id] = u.pos

            detonations: list[dict[str, Any]] = []
            shots: list[dict[str, Any]] = []
            bonds: list[dict[str, Any]] = []
            for ev in evs:
                if ev.kind == EK.WALL_BREACHED and ev.pos is not None:
                    hull = bool(ev.data.get("hull"))
                    detonations.append(
                        {
                            "kind": "charge",
                            "pos": _pos(ev.pos),
                            "hull": hull,
                            "squares": [_pos(p) for p in blast_squares(s, ev.pos, r.blast_radius)],
                        }
                    )
                    summary.append(f"{'Hull' if hull else 'Breach'} blows ({ev.pos[0]},{ev.pos[1]})")
                elif ev.kind == EK.DETONATED and ev.pos is not None and not (ev.actor or "").startswith("charge."):
                    is_slow = (ev.actor or "") in pending_slow
                    detonations.append(
                        {
                            "kind": "slow_grenade" if is_slow else "grenade",
                            "pos": _pos(ev.pos),
                            "squares": [_pos(p) for p in blast_squares(s, ev.pos, r.blast_radius)],
                        }
                    )
                    summary.append(f"{'Slow grenade' if is_slow else 'Grenade'} blows ({ev.pos[0]},{ev.pos[1]})")
                elif ev.kind == EK.FLASHED and ev.pos is not None:
                    detonations.append(
                        {
                            "kind": "flashbang",
                            "pos": _pos(ev.pos),
                            "squares": [_pos(p) for p in blast_squares(s, ev.pos, r.flash_radius)],
                        }
                    )
                    summary.append(f"Flashbang ({ev.pos[0]},{ev.pos[1]})")
                elif ev.kind in (EK.SHOT, EK.BANK_SHOT) and ev.actor in crew_out:
                    shots.append(
                        {
                            "uid": ev.actor,
                            "kind": ev.kind.value,
                            "from": _pos(ev.pos),
                            "lean": _pos(ev.data["lean"]) if ev.data.get("lean") is not None else None,
                            "bounce": _pos(ev.data["bounce"]) if ev.data.get("bounce") is not None else None,
                            "aim": _pos(ev.data["aim"]),
                            "end": _pos(ev.data.get("end", ev.data["aim"])),
                            # A2, A5: hit chance at the first unit on the line. The
                            # projected roll itself means nothing (the view has no seed).
                            "chance": ev.data.get("chance"),
                            "target": ev.data.get("first"),
                        }
                    )
                    if ev.data.get("chance") is not None:
                        who = s.entities[ev.actor]
                        summary.append(f"{who.role or who.id} shot {round(ev.data['chance'] * 100)}%")
                elif ev.kind == EK.BOND_SYNC:
                    label = str(ev.data.get("label") or ev.data.get("bond", "Sync"))
                    bonds.append(
                        {
                            "bond": ev.data.get("bond"),
                            "label": label,
                            "actor": ev.actor,
                            "partner": ev.target,
                        }
                    )
                    summary.append(f"✦ {label}")
                elif ev.kind == EK.GRAVITY_CHANGED:
                    summary.append(f"Gravity {'on' if ev.data.get('on') else 'off'}")
                elif ev.kind == EK.DOOR_CHANGED:
                    summary.append(f"Door {ev.target} {ev.data.get('state')}")

            if opened_sight:
                summary.append(f"+{len(opened_sight)} sight")

            movers = self._project_movers(s, evs, others_pos)
            harm = self._project_harm(s, evs)
            venting_now = self._venting(s)
            venting = sorted(venting_now - base_venting)
            vented = sorted(p for p in base_air if not s.has_air(p))
            dark_now = {p for p in all_squares if not s.lit(p)}
            power = {c: on for c, on in s.power.items() if base_power.get(c) != on}
            alerts = [f"{h['name']} {h['text']}" for h in harm]
            alerts += [f"{'Vent pulls' if m['cause'] == 'vent' else 'Moves'} {m['name']} {len(m['path'])}" for m in movers]
            if venting_now - prev_venting:
                alerts.append(f"Venting ({len(venting_now - prev_venting)} squares)")
            alerts += [f"Power {c} {'on' if on else 'off'}" for c, on in sorted(s.power.items()) if prev_power.get(c) != on]
            prev_venting, prev_power = venting_now, dict(s.power)
            summary = alerts + summary

            # Track any grenades still live at the end of this beat (slow grenades)
            for e in s.entities.values():
                if e.kind == GRENADE and e.present and not e.flash:
                    pending_slow.add(e.id)

            new_holes = [_pos(h) for h in sorted(s.holes - base_holes)]
            changed_doors = {d: s.doors[d] for d in s.map.doors if d in s.doors and s.doors[d] != base_doors.get(d)}
            beats_out.append(
                {
                    "beat": beat,
                    "crew": crew_out,
                    "detonations": detonations,
                    "shots": shots,
                    "bonds": bonds,
                    "holes": new_holes,
                    "doors": changed_doors,
                    "gravity": s.gravity,
                    "opened_sight": [_pos(p) for p in opened_sight],
                    "movers": movers,
                    "harm": harm,
                    "venting": [_pos(p) for p in venting],
                    "vented": [_pos(p) for p in vented],
                    "darkened": [_pos(p) for p in sorted(dark_now - base_dark)],
                    "relit": [_pos(p) for p in sorted(base_dark - dark_now)],
                    "power": power,
                    "summary": summary[:5],
                }
            )
        return {"beats": beats_out}

    @staticmethod
    def _venting(s: GameState) -> set:
        """V1: air squares in a zone open to vacuum (losing air through a breach)."""
        if s.exterior != "vacuum":
            return set()
        return {p for zone, breaches in s.air_zones() if breaches for p in zone}

    @staticmethod
    def _name(e) -> str:
        return e.role or e.id if e.side == CREW else e.id

    def _project_movers(self, s: GameState, evs, last_pos: dict) -> list[dict[str, Any]]:
        """Things other than the crew (seen guards, crates, canisters) that this beat's
        physics moved: vent pull, drift, ice or a shove. Their own walking is never
        shown: guards get no plan in the projection. Updates `last_pos`."""
        out: dict[str, dict[str, Any]] = {}
        for ev in evs:
            if ev.kind not in _MOTION_CAUSE or ev.kind == EK.MOVED:
                continue
            eid = ev.target if ev.kind == EK.SHOVED else ev.actor
            e = s.entities.get(eid or "")
            if e is None or e.side == CREW or ev.pos is None:
                continue
            m = out.setdefault(
                eid,
                {
                    "id": eid,
                    "kind": e.kind,
                    "side": e.side,
                    "name": self._name(e),
                    "from": _pos(last_pos.get(eid, ev.pos)),
                    "path": [],
                    "cause": _MOTION_CAUSE[ev.kind],
                },
            )
            if ev.kind == EK.VENT_PULLED:
                m["cause"] = "vent"
            if ev.kind != EK.SHOVED:
                m["path"].append(_pos(ev.pos))
        for eid, m in out.items():
            e = s.entities[eid]
            m["pos"] = _pos(e.pos)
            m["ejected"] = not e.present or any(ev.kind == EK.EJECTED and ev.target == eid for ev in evs)
            if not m["path"] and e.pos != tuple(m["from"]):
                m["path"] = [m["pos"]]
            last_pos[eid] = e.pos
        return [m for m in out.values() if m["path"] or m["ejected"]]

    def _project_harm(self, s: GameState, evs) -> list[dict[str, Any]]:
        """Environmental harm this beat (V2 ejection, V3 suit air and vacuum). Shot
        hits are left out: the crew's view has no seed, so a projected roll is noise."""
        out = []
        for ev in evs:
            if ev.kind not in (EK.EJECTED, EK.VACUUM, EK.SUIT_AIR) or ev.target is None:
                continue
            e = s.entities.get(ev.target)
            if e is None:
                continue
            h: dict[str, Any] = {
                "id": e.id,
                "kind": ev.kind.value,
                "side": e.side,
                "name": self._name(e),
                "pos": _pos(ev.pos) if ev.pos is not None else _pos(e.pos),
            }
            if ev.kind == EK.EJECTED:
                h["text"] = "spaced"
            elif ev.kind == EK.VACUUM:
                h["text"] = "hurt by vacuum"
            else:
                h["remaining"] = ev.data.get("remaining")
                h["text"] = f"suit air {h['remaining']}"
            out.append(h)
        return out

    # ----- resolution ---------------------------------------------------------------
    def resolve(self, plan_d: dict[str, list], plan_seconds: float | None = None) -> dict[str, Any]:
        """Resolve one turn. `plan_seconds` is how long the person spent planning it,
        as the page measured it; it goes into the replay like the terminal's timing."""
        if self.state.outcome:
            return {"error": "the mission is over"}
        cv = make_view(self.state, CREW, self.cfg)
        cp = self._full_plan(plan_d)
        errs = self._drop_invalid(cv, CREW, cp)
        if self._guard_plan is None:
            self._plan_guards()
        gp = self._guard_plan or {}
        turn = self.state.turn
        beats, events_all, last = [], [], self.state
        seen_before = cv.visible
        for beat, s, evs in iter_turn(self.state, {CREW: cp, GUARD: gp}, self.cfg):
            snap = s.clone()
            view = make_view(snap, CREW, self.cfg)
            # S2: a crew shot at a square a guard walked off this beat. Flagged only when
            # the crew could see that square at the start of the beat, so nothing leaks.
            dodged = {i for i, side in dodged_shot_ids(evs, self.rec.unit_sides).items() if side == CREW}
            shown = [{**e.to_dict(), "text": side_text(e, CREW)} for e in evs if visible_to(e, CREW, snap, view.visible)]
            for d in shown:
                if d["id"] in dodged and tuple(d["data"]["aim"]) in seen_before:
                    d["data"]["dodged"] = True
            seen_before = view.visible
            for d in shown:
                # A guard walking into view: animate only the squares the crew could see.
                if d["kind"] == "moved" and "data" in d and self.rec.unit_sides.get(d.get("actor", "")) != CREW:
                    path = [p for p in d["data"].get("path", []) if tuple(p) in view.visible]
                    d["data"]["path"] = path
            beats.append({"beat": beat, "view": self._view_dict_from(snap, view), "events": shown})
            events_all.extend(evs)
            last = snap
        self.state = last
        self._plan_guards()
        meta: dict[str, Any] = {}
        if plan_seconds is not None:
            meta["plan_seconds"] = {CREW: round(float(plan_seconds), 1)}
        self.rec.turns.append(TurnRecord(turn, {CREW: cp, GUARD: gp}, events_all, meta))
        self.rec.outcome, self.rec.outcome_reason = last.outcome, last.outcome_reason
        return {"turn": turn, "dropped": errs, "beats": beats, "view": self.view_dict()}

    def replay_json(self) -> str:
        return _dumps(replay.record_to_dict(self.rec))


# ----- module-level entry points for the worker (strings in, strings out) ---------------
_session: Session | None = None


def _need() -> Session:
    if _session is None:
        raise RuntimeError("no game started")
    return _session


def start(map_text: str, cfg_text: str, seed: int = 0, crew_json: str = "") -> str:
    """A skirmish. `crew_json` (optional) is the skirmish loadout screen's choice:
    [{id, weapon, item, kit: {grenades, ...}}] for the config's crew (E1 to E3)."""
    global _session
    cfg = _parse_config(cfg_text)
    crew = skirmish_crew(cfg, json.loads(crew_json)) if crew_json else None
    _session = Session(map_text, cfg_text, int(seed), crew_start=crew)
    return _dumps({"info": _session.info(), "view": _session.view_dict()})


def loadout_options(cfg_text: str) -> str:
    """What the skirmish loadout screen offers: the config's crew with their default
    loadouts, the weapons, the escape items and the kit capacity (E1 to E3)."""
    cfg = _parse_config(cfg_text)
    crew = [
        {
            "id": m.id,
            "role": m.role,
            "weapon": m.weapon or cfg.roles[m.role].weapon,
            "item": m.item,
            "kit": cfg.crew_kit(m),
        }
        for m in cfg.crew
    ]
    return _dumps(
        {
            "crew": crew,
            "weapons": weapon_catalogue(cfg),
            "items": list(ITEMS),
            "kit_size": cfg.rules.kit_size.model_dump(),
            "kit_capacity": cfg.rules.kit_capacity,
        }
    )


def skirmish_crew(cfg: Config, picks: list[dict[str, Any]]) -> list[CrewStart]:
    """The config's crew with the loadouts picked for them; refuses one that breaks E1 or E3."""
    by_id = {p.get("id"): p for p in picks}
    out = []
    for m in cfg.crew:
        p = by_id.get(m.id) or {}
        kit: dict[str, int] = {**cfg.crew_kit(m), **{k: int(v) for k, v in (p.get("kit") or {}).items() if k in KIT_FIELDS}}
        if any(n < 0 for n in kit.values()):
            raise ValueError(f"{m.id}: kit cannot be negative")
        if cfg.rules.kit_load(kit) > cfg.rules.kit_capacity:
            raise ValueError(f"{m.id}: kit over capacity {cfg.rules.kit_capacity}")
        weapon = p.get("weapon") or m.weapon or cfg.roles[m.role].weapon
        if weapon not in cfg.weapons:
            raise ValueError(f"{m.id}: unknown weapon {weapon!r}")
        item = p.get("item", m.item)
        if item is not None and item not in ITEMS:
            raise ValueError(f"{m.id}: unknown escape item {item!r}")
        out.append(CrewStart(m.id, m.role, item, augments=tuple(m.augments), weapon=weapon, **kit))  # type: ignore[arg-type]
    return out


def view() -> str:
    return _dumps(_need().view_dict())


def options(uid: str, at_json: str = "null") -> str:
    return _dumps(_need().options(uid, json.loads(at_json)))


def validate(plan_json: str) -> str:
    return _dumps(_need().validate(json.loads(plan_json)))


def project(plan_json: str) -> str:
    return _dumps(_need().project(json.loads(plan_json)))


def auto_plan() -> str:
    return _dumps(_need().auto_plan())


def resolve(plan_json: str, plan_seconds: float | None = None) -> str:
    return _dumps(_need().resolve(json.loads(plan_json), plan_seconds))


def preview_shot(
    uid: str,
    at_json: str,
    aim_json: str,
    bounce_json: str = "null",
    positions_json: str = "null",
    stances_json: str = "null",
    allow_lean: bool = True,
) -> str:
    s = _need()
    return _dumps(
        s.preview_shot(
            uid,
            json.loads(at_json),
            json.loads(aim_json),
            json.loads(bounce_json),
            json.loads(positions_json),
            json.loads(stances_json),
            bool(allow_lean),
        )
    )


def preview_throw(at_json: str, aim_json: str) -> str:
    return _dumps(_need().preview_throw(json.loads(at_json), json.loads(aim_json)))


def reach(pos_json: str) -> str:
    return _dumps(_need().reach(json.loads(pos_json)))


def replay_json() -> str:
    return _need().replay_json()


# ----- the campaign (docs/campaign-rules.md) ----------------------------------------------
class CampaignSession:
    """The campaign map for the page. Wraps `campaign.apply` and launches each mission
    as a tactical `Session` with the roster. Changes no rules; crew view only."""

    def __init__(
        self,
        data: dict[str, Any],
        seed: int = 0,
        save: dict[str, Any] | None = None,
        identity: dict[str, Any] | None = None,
    ) -> None:
        from .campaign.apply import new_campaign
        from .campaign.state import CampaignState

        self.data = data
        self.cfg, self.cc = _parse_campaign(data["config"], tuple(sorted(data["campaign"].items())))
        if save is not None:
            save = dict(save)
            self.log: list[dict[str, Any]] = list(save.pop("_log", []))
            self.state = CampaignState.from_dict(save)
        else:
            self.state, evs = new_campaign(self.cc, seed, identity)
            self.log = [e.to_dict() for e in evs]
        self.mission: Session | None = None

    def info(self) -> dict[str, Any]:
        from .campaign.view import static_info

        return static_info(self.cc)

    def save(self) -> dict[str, Any]:
        return {**self.state.to_dict(), "_log": self.log[-200:]}

    def view(self) -> dict[str, Any]:
        from .campaign.traffic import world_view
        from .campaign.view import make_view, routes

        return {
            "view": make_view(self.state, self.cc),
            "routes": routes(self.state, self.cc),
            "log": self.log[-60:],
            "world": world_view(self.state, self.cc),  # W5, W6: presentation only
        }

    def plot(self, dest: str, throttle: str) -> dict[str, Any]:
        from .campaign.apply import Travel, plot, validate

        p = plot(self.state, dest, throttle, self.cc)
        p["problems"] = validate(self.state, Travel(dest, throttle), self.cc)
        return p

    def act(self, action: dict[str, Any]) -> dict[str, Any]:
        from .campaign.actions import action_from_dict
        from .campaign.apply import CampaignError, apply

        before = self.state.day
        try:
            self.state, evs = apply(self.state, action_from_dict(action), self.cc)
        except (CampaignError, TypeError, KeyError) as e:
            return {"error": str(e)}
        new = [e.to_dict() for e in evs]
        self._append_log(new)
        return {"events": new, "from_day": before, **self.view(), "save": self.save()}

    def _append_log(self, events: list[dict[str, Any]]) -> None:
        """Append events to the UI log, merging consecutive waits at the same station
        so running the campaign clock does not flood the log."""
        for ev in events:
            if ev.get("kind") == "waited" and self.log and self.log[-1].get("kind") == "waited":
                prev = self.log[-1]
                _, sep, place = ev.get("text", "").partition(" at ")
                if sep and prev.get("text", "").partition(" at ")[2] == place:
                    days = int(prev.get("data", {}).get("days", 0)) + int(ev.get("data", {}).get("days", 0))
                    self.log[-1] = {
                        **prev,
                        "day": ev["day"],
                        "text": f"Waited {days} {'day' if days == 1 else 'days'} at {place}",
                        "data": {**prev.get("data", {}), "days": days},
                    }
                    continue
            self.log.append(ev)

    def base(self) -> dict[str, Any]:
        """The docked station's walkable colony base (presentation only)."""
        from .campaign.bases import base_info

        try:
            return base_info(self.state, self.cc)
        except ValueError as e:
            return {"error": str(e)}

    def launch(self) -> dict[str, Any]:
        """Start the pending mission as a tactical session the page plays as usual."""
        global _session
        m = self.state.mission
        if m is None:
            return {"error": "no mission waiting"}
        self.mission = Session(self.data["maps"][m.map], self.data["config"], m.seed, m.guards, list(m.crew), env=m.env or None)
        _session = self.mission
        crew = {c.id: {"name": c.name, "look": dict(c.look), "bio": c.bio} for c in self.state.crew}
        return {"info": self.mission.info(), "view": self.mission.view_dict(), "title": m.title, "crew": crew}

    def debrief(self) -> dict[str, Any]:
        """Send the tactical result back. A mission that is not over is a withdrawal (C8)."""
        from .campaign.missions import withdraw
        from .engine.mission import debrief

        if self.state.mission is None or self.mission is None:
            return {"error": "no mission in progress"}
        st = self.mission.state
        res = (debrief(st) if st.outcome else withdraw(st)).to_dict()
        self.mission = None
        return self.act({"type": "Debrief", "result": res})


_campaign: CampaignSession | None = None
_data: dict[str, Any] = {}


def set_data(data_json: str) -> str:
    """The worker hands over every data file once: config, maps by name, campaign files."""
    global _data
    _data = json.loads(data_json)
    return "{}"


def _need_campaign() -> CampaignSession:
    if _campaign is None:
        raise RuntimeError("no campaign started")
    return _campaign


def campaign_new(seed: int = 0, identity_json: str = "") -> str:
    """A fresh campaign; `identity_json` is the crew manifest (names, portraits, ship name)."""
    global _campaign
    identity = json.loads(identity_json) if identity_json else None
    _campaign = CampaignSession(_data, int(seed), identity=identity)
    return _dumps({"info": _campaign.info(), **_campaign.view(), "save": _campaign.save()})


def campaign_defaults() -> str:
    """What the crew manifest starts from: the default ship name, the crew posts and the name pools."""
    _, cc = _parse_campaign(_data["config"], tuple(sorted(_data["campaign"].items())))
    r = cc.rules
    return _dumps(
        {
            "ship_name": r.ship_name,
            "crew": [{"id": m.id, "role": m.role, "name": r.crew_names[m.role][0]} for m in cc.start_crew],
            "crew_names": {k: list(v) for k, v in r.crew_names.items()},
        }
    )


def campaign_load(save_json: str) -> str:
    global _campaign
    _campaign = CampaignSession(_data, 0, json.loads(save_json))
    return _dumps({"info": _campaign.info(), **_campaign.view(), "save": _campaign.save()})


def campaign_view() -> str:
    return _dumps(_need_campaign().view())


def campaign_plot(dest: str, throttle: str = "cruise") -> str:
    return _dumps(_need_campaign().plot(dest, throttle))


def campaign_act(action_json: str) -> str:
    return _dumps(_need_campaign().act(json.loads(action_json)))


def campaign_base() -> str:
    return _dumps(_need_campaign().base())


def campaign_launch() -> str:
    return _dumps(_need_campaign().launch())


def campaign_debrief() -> str:
    return _dumps(_need_campaign().debrief())


# ----- player feedback (feedback.py) ----------------------------------------------------------
def feedback_questions() -> str:
    from . import feedback

    return _dumps(feedback.questions_dict())


def feedback_issue(repo: str, bundle_json: str, filename: str = "") -> str:
    """The prefilled GitHub issue link for a feedback bundle the page built."""
    from . import feedback

    try:
        return _dumps(feedback.issue_url(repo, json.loads(bundle_json), filename))
    except (ValueError, TypeError, KeyError) as e:
        return _dumps({"error": str(e)})
