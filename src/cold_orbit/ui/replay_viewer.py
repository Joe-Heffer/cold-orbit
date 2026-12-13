"""Step through a replay beat by beat, from either side's view or everyone's."""

from __future__ import annotations

from collections.abc import Callable

from .. import replay
from ..engine.view import make_view
from .eventlog import side_text, visible_to
from .render import env_line, render


def view_replay(
    data: dict,
    side: str | None = None,
    colour: bool = True,
    step: bool = True,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    start_turn: int = 1,
) -> None:
    cfg = replay.replay_config(data)
    output_fn(
        f"Replay: {data['map_name']}, crew {data['policies'].get('crew')} vs guards {data['policies'].get('guard')}, "
        f"seed {data['seed']}, config {data['config_hash']}, outcome {data['outcome']} ({data['outcome_reason']})"
    )
    crew = crew_line(data)
    if crew:
        output_fn(crew)
    for turn, beat, s, evs in replay.iter_beats(data):
        if turn < start_turn:
            continue
        if step:
            output_fn("\x1b[2J\x1b[H")
        output_fn(f"=== Turn {turn}, beat {beat} (view: {side or 'all'}) ===")
        output_fn(env_line(s, turn))
        if side:
            v = make_view(s, side, cfg)
            tiles = v.visible
            output_fn(render(v.state, side, tiles, colour))
        else:
            tiles = None
            output_fn(render(s, None, None, colour))
        for e in evs:
            if visible_to(e, side, s, tiles or frozenset()):
                output_fn(f"  [{e.phase:<11}] {side_text(e, side)}")
        if step:
            r = input_fn("Enter: next beat, q: quit ").strip().lower()
            if r == "q":
                return


def crew_line(data: dict) -> str:
    """C1: the campaign crew a replay started with, by name; empty for a skirmish."""
    named = [c for c in data.get("crew_start") or [] if c.get("name")]
    if not named:
        return ""
    return "Crew: " + ", ".join(f"{c['name']} ({c['role']}, {c['id']})" for c in named)
