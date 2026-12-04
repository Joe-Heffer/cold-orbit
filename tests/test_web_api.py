"""The browser session wrapper: JSON-safe, hides what the crew cannot see, deterministic."""

from __future__ import annotations

import json
from pathlib import Path

from perihelion import web_api
from perihelion.config import DEFAULT_CONFIG_PATH

ROOT = DEFAULT_CONFIG_PATH.parents[1]
MAP = (ROOT / "maps" / "repossession.toml").read_text()
CFG = DEFAULT_CONFIG_PATH.read_text()


def session(seed: int = 0) -> web_api.Session:
    return web_api.Session(MAP, CFG, seed)


def test_view_and_info_are_json_safe():
    s = session()
    json.dumps(s.info())
    v = s.view_dict()
    json.dumps(v)
    assert len(v["units"]) == 4
    assert len(v["grid"]) == s.smap.height


def test_view_hides_unseen_guards():
    s = session()
    v = s.view_dict()
    seen = {e["id"] for e in v["entities"] if e["kind"] == "unit" and e["side"] == "guard"}
    assert seen <= {u.id for u in s.state.units("guard")}
    assert len(seen) < len(s.state.units("guard"))


def test_resolve_leaves_session_consistent_and_is_deterministic():
    runs = []
    for _ in range(2):
        s = session(3)
        out = s.resolve(s.auto_plan())
        assert len(out["beats"]) == s.cfg.rules.beats or s.state.outcome
        json.dumps(out)
        runs.append([e["text"] for b in out["beats"] for e in b["events"]])
    assert runs[0] == runs[1]


def test_validate_matches_engine_errors():
    s = session()
    bad = {"eng": [{"type": "Move", "path": [[19, 0]]}, None, None]}
    errs = s.validate(bad)
    assert errs and all(isinstance(e, str) for e in errs)
    assert s.validate({}) == []


def test_replay_export_round_trips():
    s = session()
    s.resolve(s.auto_plan())
    data = json.loads(s.replay_json())
    assert data["format"] == 1 and len(data["turns"]) == 1


def test_module_entry_points():
    out = json.loads(web_api.start(MAP, CFG, 1))
    assert {"info", "view"} <= set(out)
    assert json.loads(web_api.options("eng"))["moves"]
    plan = json.loads(web_api.auto_plan())
    assert json.loads(web_api.validate(json.dumps(plan))) == []
    json.loads(web_api.resolve(json.dumps(plan)))
    assert Path(ROOT).exists()
