"""Hot-seat terminal play. One or two humans; any side can be a bot instead."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from .. import replay
from ..ai.paths import find_path
from ..ai.policy import Policy, make_policy
from ..config import Config
from ..engine.actions import (
    Action,
    Aim,
    Bank,
    Command,
    Interact,
    Listen,
    Move,
    Overwatch,
    Plan,
    PlantCharge,
    PlantDecoy,
    Shoot,
    Shove,
    Stance,
    SyncOrder,
    Tag,
    Throw,
    UseItem,
    Wait,
    gait_range,
    validate_plan,
)
from ..engine.events import Event
from ..engine.grid import DIRECTIONS, Pos, add
from ..engine.mission import new_game
from ..engine.resolve import iter_turn
from ..engine.state import CREW, GUARD, GameState, StaticMap, other
from ..engine.view import SideView, make_view
from ..game import GameRecord, TurnRecord
from .eventlog import side_text, visible_to
from .render import LEGEND, env_line, render, status_lines, unit_glyph

HELP = """Commands (beats are 1 to {beats}; squares are x,y):
  <unit> <beat> move x,y [gait]    run to a square up to 3 away (path found for you)
  <unit> <beat> move n e se [gait] walk by directions (n ne e se s sw w nw)
                                   gait: run (stand, 3, noisy), sneak (crouch, 2, silent),
                                   crawl (prone, 1, silent)
  <unit> <beat> stance <s>         stand, crouch or prone on the spot; crouched or prone
                                   behind a low wall you are hidden from that side
  <unit> <beat> shoot x,y          fire along the line to a square (a guard that moves dodges;
                                   each guard reached rolls to hit, worse at long range)
  <unit> <beat> aim                steady your next shot this turn (lost if you move first)
  <unit> <beat> watch x,y          overwatch: fire at the first guard that walks into the line
  <unit> <beat> bank wx,wy x,y     gunner: ricochet off wall square wx,wy towards x,y
  <unit> <beat> throw x,y [slow|flash]  throw a grenade (gunner: slow grenades go off a beat
                                   later; leader: a flashbang stuns everyone in sight for 2 beats)
  <unit> <beat> set <thing> <val>  D1 open|closed, gravity on|off, power:main on|off, drill start,
                                   cache1 take, transmitter plant
  <unit> <beat> shove <dir>        push whatever is in that direction
  <unit> <beat> listen | tag <id> | decoy x,y | charge x,y | item [x,y] | wait
  <unit> <beat> command <ally> <from> <to> <condition> [room]
                                   leader: if condition happens, move ally's action between beats
                                   conditions: enemy_seen, noise_in_area, ally_wounded
  <unit> <beat> clear              empty that slot
  clear <unit> | clear all         empty a unit's plan or everything
  auto                             let the greedy bot suggest a plan
  plan                             show the plan and any problems
  info x,y                         what is on a square
  map | legend | help              redraw, key, this help
  done                             commit the plan
  quit                             abandon the mission (the replay is still saved)"""


class Quit(Exception):
    pass


def parse_pos(tok: str) -> Pos:
    try:
        a, b = tok.replace("(", "").replace(")", "").split(",")
        return (int(a), int(b))
    except ValueError:
        raise ValueError(f"{tok!r} is not a square; write squares as x,y, for example 3,8") from None


# What each action needs, shown when arguments are missing.
USAGE = {
    "move": "move x,y [run|sneak|crawl]  or  move n e se [run|sneak|crawl]",
    "stance": "stance stand|crouch|prone",
    "shoot": "shoot x,y",
    "watch": "watch x,y  (overwatch the line to that square for this beat)",
    "bank": "bank wx,wy x,y  (wall square to bounce off, then the target)",
    "throw": "throw x,y [slow|flash]",
    "set": "set <thing> <value>, for example set D1 closed, set gravity off, set drill start, set cache1 take",
    "shove": "shove <direction> (n ne e se s sw w nw)",
    "tag": "tag <enemy id>",
    "decoy": "decoy x,y",
    "charge": "charge x,y (engineer: wall square straight next to you)",
    "command": "command <ally> <from beat> <to beat> <condition> [room]",
}
MIN_ARGS = {
    "move": 1,
    "stance": 1,
    "shoot": 1,
    "watch": 1,
    "bank": 2,
    "throw": 1,
    "set": 2,
    "shove": 1,
    "tag": 1,
    "decoy": 1,
    "charge": 1,
    "command": 4,
}


class HotSeat:
    def __init__(
        self,
        smap: StaticMap,
        cfg: Config,
        crew: str = "human",
        guard: str = "ai",
        seed: int = 0,
        replay_dir: str = "replays",
        colour: bool = True,
        reveal: bool = False,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
        clear: bool = True,
        pause: bool = True,
        crew_start: list | None = None,
    ) -> None:
        self.crew_start = crew_start  # C1: a campaign roster
        self.smap = smap
        self.cfg = cfg
        self.seed = seed
        self.colour = colour
        self.reveal = reveal
        self.input = input_fn
        self.out = output_fn
        self.clear_screen = clear
        self.pause = pause
        self.replay_dir = replay_dir
        self.players: dict[str, str] = {CREW: crew, GUARD: guard}
        self.bots: dict[str, Policy] = {}
        for side, who in self.players.items():
            if who != "human":
                self.bots[side] = make_policy(who, side, seed + (0 if side == CREW else 7919), cfg)

    # ----- helpers -----------------------------------------------------------
    def cls(self) -> None:
        if self.clear_screen:
            self.out("\x1b[2J\x1b[H")

    def wait(self, msg: str = "Press Enter to continue") -> None:
        if self.pause:
            r = self.input(f"{msg} ").strip().lower()
            if r in ("q", "quit"):
                raise Quit

    def humans(self) -> list[str]:
        return [s for s in (CREW, GUARD) if self.players[s] == "human"]

    # ----- main loop -------------------------------------------------------------
    def run(self) -> tuple[GameState, GameRecord, str]:
        state, setup = new_game(self.smap, self.cfg, self.seed, self.crew_start)
        rec = GameRecord(self.smap.name, self.smap.source, self.cfg, dict(self.players), self.seed, setup)
        rec.crew_start = self.crew_start
        rec.unit_sides = {u.id: u.side for u in state.units(alive=False) if u.side is not None}
        path = ""
        try:
            while not state.outcome:
                plans: dict[str, Plan] = {}
                meta: dict = {"plan_seconds": {}}
                # Plan bot sides first so human planners see telegraphed commitments (I8).
                order = [s for s in (GUARD, CREW) if s in self.bots] + [s for s in (CREW, GUARD) if s not in self.bots]
                for side in order:
                    enemy_plan = plans.get(other(side)) if self.cfg.rules.telegraph else None
                    view = make_view(state, side, self.cfg, enemy_plan=enemy_plan)
                    t0 = time.perf_counter()
                    if side in self.bots:
                        plans[side] = self.bots[side].plan(view)
                    else:
                        if len(self.humans()) > 1:
                            self.cls()
                            self.wait(f"Pass to the {side} player and press Enter")
                        plans[side] = self.plan_turn(view)
                    meta["plan_seconds"][side] = round(time.perf_counter() - t0, 1)
                turn = state.turn
                events_all = []
                snapshots = [(b, s.clone(), list(evs)) for b, s, evs in iter_turn(state, plans, self.cfg)]
                for _b, _s, evs in snapshots:
                    events_all.extend(evs)
                state = snapshots[-1][1]
                rec.turns.append(TurnRecord(turn, plans, events_all, meta))
                self.playback(turn, snapshots)
        except (Quit, EOFError, KeyboardInterrupt):
            self.out("\nMission abandoned.")
        rec.outcome = state.outcome
        rec.outcome_reason = state.outcome_reason
        if self.replay_dir:
            replay_dir = Path(self.replay_dir)
            replay_dir.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            path = str(replay.save(rec, replay_dir / f"{stamp}-{self.smap.name.lower()}-{self.seed}.json"))
            self.out(f"Replay saved to {path}")
        if state.outcome:
            self.out(f"Result: {state.outcome} ({state.outcome_reason}) after {len(rec.turns)} turns.")
        return state, rec, path

    # ----- planning ------------------------------------------------------------------
    def header(self, view: SideView, plan: Plan) -> None:
        s = view.state
        self.cls()
        self.out(f"=== {self.smap.name}: {view.side.upper()} planning, turn {view.turn} ===")
        self.out(env_line(s))
        marks = {}
        for slots in plan.values():
            for a in slots:
                if isinstance(a, Move) and a.path:
                    marks[a.path[-1]] = "·"
        self.out(render(s, view.side, view.visible, self.colour, marks))
        self.out("Your units:")
        for line in status_lines(s, view.side):
            self.out(line)
        k = view.knowledge
        enemies = list(s.units(other(view.side)))
        if enemies:
            self.out(
                "In sight or tagged: "
                + ", ".join(
                    f"{e.id}{f' [{e.role}]' if e.role else ''} at {e.pos} ({e.status})" for e in sorted(enemies, key=lambda e: e.id)
                )
            )
        if view.telegraphs:
            parts = []
            for tg in view.telegraphs:
                btxt = ",".join(str(b) for b in (tg.beats or (tg.beat,)))
                verb = {"overwatch": "overwatch", "aim": "aimed shot", "rush": "rushing", "throw": "grenade"}.get(tg.kind, tg.kind)
                parts.append(f"{tg.unit} ({tg.role or 'guard'}) {verb} → {tg.target} [beat {btxt}]")
            self.out("Telegraphed intent: " + "; ".join(parts))
        lkp = [(eid, v) for eid, v in sorted(k.last_known.items()) if eid not in s.entities]
        if lkp:
            self.out("Last known: " + ", ".join(f"{eid} at {p} (turn {t})" for eid, (p, t, _b) in lkp))
        if k.markers:
            self.out(
                "Heard last turn: "
                + ", ".join(
                    f"{m.noise} near ({m.area[0]},{m.area[1]})"
                    + (f"–({m.area[2]},{m.area[3]})" if m.area[:2] != m.area[2:] else "")
                    + f" beat {m.beat}"
                    for m in k.markers
                )
            )
        self.out(f"Enemies not known dead: {len(view.enemy_roster)}")
        self.out(self.plan_text(view, plan))

    def plan_text(self, view: SideView, plan: Plan) -> str:
        lines = ["Plan:          " + "  ".join(f"beat {b + 1:<22}" for b in range(self.cfg.rules.beats))]
        for uid in sorted(plan):
            u = view.state.entities[uid]
            cells = [_short(a) for a in plan[uid]]
            lines.append(f"  {unit_glyph(u)} {uid:<8}  " + "  ".join(f"{c:<27}" for c in cells))
        errs = validate_plan(view.state, view.side, plan, self.cfg)
        if errs:
            lines.append("Problems:")
            lines.extend(f"  ! {e}" for e in errs)
        return "\n".join(lines)

    def plan_turn(self, view: SideView) -> Plan:
        s = view.state
        beats = self.cfg.rules.beats
        plan: Plan = {u.id: (None,) * beats for u in s.units(view.side)}
        self.header(view, plan)
        while True:
            try:
                line = self.input(f"{view.side}> ").strip()
            except EOFError:
                raise Quit from None
            if not line:
                continue
            cmd = line.split()
            head = cmd[0].lower()
            if head in ("quit", "q"):
                raise Quit
            if head == "help":
                self.out(HELP.format(beats=self.cfg.rules.beats))
                continue
            if head == "legend":
                self.out(LEGEND)
                continue
            if head in ("map", "show"):
                self.header(view, plan)
                continue
            if head == "plan":
                self.out(self.plan_text(view, plan))
                continue
            if head == "info":
                try:
                    self.out(self.info(view, parse_pos(cmd[1] if len(cmd) > 1 else "")))
                except ValueError as e:
                    self.out(f"{e}. Usage: info x,y")
                continue
            if head == "auto":
                bot = make_policy("greedy", view.side, self.seed + view.turn, self.cfg)
                plan = bot.plan(view)
                self.header(view, plan)
                continue
            if head == "clear" and len(cmd) == 2:
                if cmd[1] == "all":
                    plan = dict.fromkeys(plan, (None,) * beats)
                else:
                    uid = self.unit_id(view, cmd[1])
                    if uid:
                        plan[uid] = (None,) * beats
                self.header(view, plan)
                continue
            if head == "done":
                errs = validate_plan(s, view.side, plan, self.cfg)
                if errs:
                    self.out("Fix these first (or clear the slots):")
                    for err in errs:
                        self.out(f"  ! {err}")
                    continue
                return plan
            try:
                uid, beat, action = self.parse_action(view, plan, cmd)
            except (ValueError, IndexError, KeyError) as e:
                self.out(f"Could not read that: {e}. Type help for commands.")
                continue
            slots = list(plan[uid])
            slots[beat - 1] = action
            plan[uid] = tuple(slots)
            self.header(view, plan)
            new_errs = [e for e in validate_plan(s, view.side, plan, self.cfg) if e.startswith(f"{uid} beat {beat}")]
            if new_errs:
                self.out("Warning, fix before done (it may depend on another beat): " + "; ".join(new_errs))

    def unit_id(self, view: SideView, tok: str) -> str | None:
        units = view.state.units(view.side)
        for u in units:
            if tok == u.id or tok.upper() == unit_glyph(u).upper():
                return u.id
        self.out(f"No unit called {tok!r}. Yours: " + ", ".join(u.id for u in units))
        return None

    def at_start_of(self, view: SideView, plan: Plan, uid: str, beat: int) -> Pos:
        """Where the unit will be at the start of `beat` if its earlier moves succeed."""
        s = view.state
        at = s.entities[uid].pos
        for a in plan[uid][: beat - 1]:
            if isinstance(a, Move) and a.path and (s.gravity or s.entities[uid].tether > 0):
                at = a.path[-1]
        return at

    def parse_action(self, view: SideView, plan: Plan, cmd: list[str]) -> tuple[str, int, Action | None]:
        s = view.state
        uid = self.unit_id(view, cmd[0])
        if uid is None:
            raise ValueError("unknown unit")
        if len(cmd) < 3:
            raise ValueError("write <unit> <beat> <action>, for example eng 1 move 3,8")
        beats = self.cfg.rules.beats
        if not cmd[1].isdigit() or not 1 <= int(cmd[1]) <= beats:
            raise ValueError(f"the beat comes second and must be 1 to {beats}, for example {cmd[0]} 1 {cmd[2]}")
        beat = int(cmd[1])
        verb = cmd[2].lower()
        args = cmd[3:]
        gait = "run"
        if verb == "move" and args and args[-1].lower() in ("run", "sneak", "crawl"):
            gait = args.pop().lower()
        if len(args) < MIN_ARGS.get(verb, 0):
            raise ValueError(f"{verb} needs more: {USAGE[verb]}")
        for d in args if verb in ("move", "shove") and not (args and "," in args[0]) else ():
            if d.lower() not in DIRECTIONS:
                raise ValueError(f"{d!r} is not a direction; use n ne e se s sw w nw, or a square x,y")
        at = self.at_start_of(view, plan, uid, beat)
        match verb:
            case "move":
                if len(args) == 1 and "," in args[0]:
                    goal = parse_pos(args[0])
                    blockers = {e.pos for e in s.entities.values() if e.solid and e.id != uid}
                    path = find_path(s, at, goal, frozenset(blockers))
                    if not path:
                        raise ValueError(f"no path from {at} to {goal}")
                    reach = gait_range(gait, self.cfg)
                    if len(path) > reach:
                        self.out(f"{goal} is {len(path)} squares away; {uid} moves {reach} towards it and stops at {path[reach - 1]}.")
                        path = path[:reach]
                    return uid, beat, Move(tuple(path), gait)
                path, p = [], at
                for d in args:
                    p = add(p, DIRECTIONS[d.lower()])
                    path.append(p)
                return uid, beat, Move(tuple(path), gait)
            case "stance":
                return uid, beat, Stance(args[0].lower())
            case "shoot":
                return uid, beat, Shoot(parse_pos(args[0]))
            case "aim":
                return uid, beat, Aim()
            case "watch" | "overwatch":
                return uid, beat, Overwatch(parse_pos(args[0]))
            case "bank":
                return uid, beat, Bank(parse_pos(args[0]), parse_pos(args[1]))
            case "throw":
                mod = args[1] if len(args) > 1 else ""
                return uid, beat, Throw(parse_pos(args[0]), slow=mod == "slow", flash=mod == "flash")
            case "set":
                return uid, beat, Interact(args[0], args[1])
            case "shove":
                return uid, beat, Shove(DIRECTIONS[args[0].lower()])
            case "listen":
                return uid, beat, Listen()
            case "tag":
                return uid, beat, Tag(args[0])
            case "decoy":
                return uid, beat, PlantDecoy(parse_pos(args[0]))
            case "charge":
                return uid, beat, PlantCharge(parse_pos(args[0]))
            case "item":
                return uid, beat, UseItem(parse_pos(args[0]) if args else None)
            case "wait":
                return uid, beat, Wait()
            case "clear":
                return uid, beat, None
            case "command":
                ally = self.unit_id(view, args[0])
                if ally is None:
                    raise ValueError("unknown ally")
                return uid, beat, Command(ally, int(args[1]), int(args[2]), args[3], args[4] if len(args) > 4 else None)
        raise ValueError(f"unknown action {verb!r}; actions are " + ", ".join(sorted(set(USAGE) | {"listen", "item", "wait", "clear"})))

    def info(self, view: SideView, p: Pos) -> str:
        s = view.state
        parts = [f"{p}: {s.map.char(p)!r} room {s.map.room_of.get(p)}"]
        if p in s.map.door_at:
            parts.append(f"door {s.map.door_at[p]}")
        if p in s.map.window_at:
            parts.append(f"window {s.map.window_at[p]} ({s.window_state_at(p)})")
        if p in s.map.pipe_at:
            parts.append(f"pipe {s.map.pipe_at[p]}")
        if p in s.map.console_at:
            parts.append(f"console {s.map.console_at[p].id}")
        parts.append(f"air {s.pressure.get(p, 0):.2f}")
        if p in s.fog:
            parts.append("fog")
        if p in s.ice:
            parts.append("ice")
        if p in s.dust:
            parts.append("ice dust")
        for e in s.entities_at(p):
            parts.append(f"{e.kind} {e.id} ({e.status}{', ' + e.stance if e.kind == 'unit' and e.stance != 'stand' else ''})")
        if p not in view.visible:
            parts.append("(out of sight)")
        return ", ".join(parts)

    # ----- playback --------------------------------------------------------------------
    def playback(self, turn: int, snapshots: list[tuple[int, GameState, list[Event]]]) -> None:
        viewers: list[str | None]
        viewers = [None] if self.reveal or not self.humans() else list(self.humans())
        for viewer in viewers:
            if viewer is not None and len(viewers) > 1:
                self.cls()
                self.wait(f"Turn {turn} resolution for the {viewer} player: press Enter")
            for beat, s, evs in snapshots:
                self.cls()
                who = viewer or "all"
                self.out(f"=== Turn {turn}, beat {beat} of {self.cfg.rules.beats} (view: {who}) ===")
                self.out(env_line(s, turn))
                if viewer:
                    v = make_view(s, viewer, self.cfg)
                    tiles = v.visible
                    self.out(render(v.state, viewer, tiles, self.colour))
                else:
                    tiles = None
                    self.out(render(s, None, None, self.colour))
                shown = [e for e in evs if visible_to(e, viewer, s, tiles or frozenset())]
                for e in shown:
                    self.out(f"  [{e.phase:<11}] {side_text(e, viewer)}")
                if not shown:
                    self.out("  (nothing you could see or hear)")
                if s.outcome:
                    self.out(f"\n*** {s.outcome.replace('_', ' ').upper()}: {s.outcome_reason} ***")
                self.wait()


def _short(a: Action | None) -> str:
    if a is None:
        return "-"
    n = type(a).__name__
    match a:
        case Move(path=p, gait=g):
            verb = "move" if g == "run" else g
            return f"{verb}→{p[-1][0]},{p[-1][1]}" if p else verb
        case Stance(stance=st):
            return {"stand": "stand up", "crouch": "crouch", "prone": "go prone"}.get(st, st)
        case Shoot(aim=x):
            return f"shoot {x[0]},{x[1]}"
        case Aim():
            return "aim"
        case Overwatch(aim=x):
            return f"watch {x[0]},{x[1]}"
        case Bank(bounce=b, aim=x):
            return f"bank {b[0]},{b[1]}→{x[0]},{x[1]}"
        case Throw(aim=x, flash=True):
            return f"flashbang {x[0]},{x[1]}"
        case Throw(aim=x, slow=sl):
            return f"{'slow ' if sl else ''}grenade {x[0]},{x[1]}"
        case Interact(feature=f, value=v):
            return f"set {f} {v}"
        case Shove(dir=d):
            return f"shove {next(k for k, v in DIRECTIONS.items() if v == d)}"
        case Tag(target=t):
            return f"tag {t}"
        case PlantDecoy(aim=x):
            return f"decoy {x[0]},{x[1]}"
        case PlantCharge(wall=x):
            return f"charge {x[0]},{x[1]}"
        case UseItem(aim=x):
            return "item" + (f" {x[0]},{x[1]}" if x else "")
        case Command(ally=al, from_beat=f, to_beat=t, condition=c):
            return f"cmd {al} {f}→{t} if {c}"
        case SyncOrder(cue=cue):
            return f"cue {cue}"
    return n.lower()
