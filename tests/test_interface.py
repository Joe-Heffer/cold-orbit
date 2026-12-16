"""Scripted hot-seat session: malformed commands get a specific message, never a crash."""

from cold_orbit.config import default_config
from cold_orbit.engine.maploader import load_map
from cold_orbit.ui.hotseat import HotSeat

CASES = {
    "info 3": "write squares as x,y",
    "info": "Usage: info x,y",
    "eng 1 move q": "not a direction",
    "eng 1 set D1": "set needs more",
    "eng x move 2,2": "beat comes second",
    "eng 1": "<unit> <beat> <action>",
    "gun 1 shoot": "shoot needs more",
    "gun 1 shoot 3": "write squares as x,y",
    "eng 1 move 30,30": "no path",
    "eng 1 move 9,9": "moves 3 towards it",
    "eng 1 move 9,9 sneak": "moves 2 towards it",
    "eng 1 move 9,9 crawl": "moves 1 towards it",
    "eng 1 stance": "stance needs more",
    "eng 1 stance kneel": "stance must be one of",
    "eng 1 fly 2,2": "actions are",
    "bob 1 move 2,2": "No unit called",
    "eng 1 throw 3,3": "Warning, fix before done",
}


def _session(cmds):
    it = iter(cmds + ["quit"])
    out: list[str] = []
    hs = HotSeat(
        load_map("maps/repossession.toml"),
        default_config(),
        colour=False,
        clear=False,
        pause=False,
        input_fn=lambda _p: next(it),
        output_fn=out.append,
        replay_dir="",
    )
    hs.run()
    return "\n".join(out)


def test_malformed_commands_explain_themselves():
    for cmd, expect in CASES.items():
        text = _session([cmd])
        assert expect in text, (cmd, text[-400:])


def test_gait_and_stance_commands_go_into_the_plan():
    text = _session(["eng 1 move 9,9 sneak", "eng 2 stance prone", "plan"])
    assert "sneak→" in text and "go prone" in text
