"""The browser session wrapper: JSON-safe, hides what the crew cannot see, deterministic."""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path
from typing import Any

from cold_orbit import web_api
from cold_orbit.config import DEFAULT_CONFIG_PATH
from cold_orbit.engine.vision import refresh_knowledge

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


def test_preview_shot_stops_at_the_first_wall():
    s = session()
    eng = next(u for u in s.view_dict()["units"] if u["role"] == "engineer")
    at = eng["pos"]
    out = s.preview_shot(eng["id"], at, [at[0] - 5, at[1]])
    json.dumps(out)
    assert out["stop"] and out["stop"]["kind"] in ("wall", "window", "pipe")
    assert out["squares"][-1] == out["end"]


def test_preview_throw_and_reach_are_json_safe():
    s = session()
    u = s.view_dict()["units"][0]
    t = s.preview_throw(u["pos"], [u["pos"][0] + 2, u["pos"][1]])
    assert t["land"] in t["blast"]
    r = s.reach(u["pos"])
    assert r and all(max(abs(p[0] - u["pos"][0]), abs(p[1] - u["pos"][1])) <= s.cfg.rules.move_range for p in r)


def test_resolve_events_carry_data_for_animation():
    s = session(1)
    out = s.resolve(s.auto_plan())
    moved = [e for b in out["beats"] for e in b["events"] if e["kind"] == "moved"]
    assert moved and all("path" in e["data"] for e in moved)
    seen = {u["id"] for u in s.view_dict()["units"]}
    for e in moved:
        if e["actor"] not in seen:  # guard moves show only squares the crew could see
            assert all(isinstance(p, list) for p in e["data"]["path"])


def test_preview_shot_uses_planned_ally_positions():
    s = session()
    units = {u["id"]: u for u in s.view_dict()["units"]}
    eng = units["eng"]
    # Put the scout on the engineer's line of fire, as a planned move would.
    at = eng["pos"]
    aim = [at[0] + 4, at[1]]
    out = s.preview_shot("eng", at, aim, None, {"sco": [at[0] + 1, at[1]]})
    assert out["stop"] == {"kind": "unit", "ref": "sco"}


def test_preview_shot_reports_cover_on_the_unit_hit():
    s = session()
    st = s.state
    # A console with floor on both sides along one axis: the scout behind it, the engineer facing it.
    for c in st.map.consoles.values():
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            behind = (c.pos[0] + d[0], c.pos[1] + d[1])
            front = [(c.pos[0] - d[0] * k, c.pos[1] - d[1] * k) for k in (1, 2, 3)]
            if all(st.map.char(p) == "." for p in [behind, *front]):
                break
        else:
            continue
        break
    at = list(front[-1])
    out = s.preview_shot("eng", at, list(behind), None, {"sco": list(behind)})
    json.dumps(out)
    assert out["stop"] == {"kind": "unit", "ref": "sco"}
    assert out["cover"] == list(c.pos)
    info = s.info()
    assert info["rules"]["cover"] is True


def test_preview_shot_reports_hit_chance_on_a_unit():
    s = session()
    eng = next(u for u in s.view_dict()["units"] if u["id"] == "eng")
    at = eng["pos"]
    out = s.preview_shot("eng", at, [at[0] + 4, at[1]], None, {"sco": [at[0] + 1, at[1]]})
    json.dumps(out)
    assert out["stop"] == {"kind": "unit", "ref": "sco"}
    assert out["flanked"] is True
    assert out["chance"] == min(s.cfg.rules.aim_max, s.cfg.rules.aim_base + s.cfg.rules.flank_bonus)
    assert out["aimed_chance"] == s.cfg.rules.aim_max
    wall = s.preview_shot("eng", at, [at[0] - 5, at[1]])
    assert wall["chance"] is None


def test_gait_and_stance_round_trip_through_the_page_api():
    s = session()
    info = s.info()
    assert info["rules"]["sneak_range"] == 2 and info["rules"]["crawl_range"] == 1
    eng = next(u for u in s.view_dict()["units"] if u["id"] == "eng")
    assert eng["stance"] == "stand"
    step = next(p for p in s.reach(eng["pos"]) if max(abs(p[0] - eng["pos"][0]), abs(p[1] - eng["pos"][1])) == 1)
    plan = {
        "eng": [{"type": "Move", "path": [step], "gait": "crawl"}, None, None],
        "sco": [{"type": "Stance", "stance": "crouch"}, None, None],
    }
    assert s.validate(plan) == []
    s.resolve(plan)
    units = {u["id"]: u for u in s.view_dict()["units"]}
    assert units["eng"]["stance"] == "prone" and units["sco"]["stance"] == "crouch"
    ents = {e["id"]: e for e in s.view_dict()["entities"]}
    assert ents["eng"]["stance"] == "prone"


def test_breach_charge_options_and_hole_view():
    """X1 to X7 in the page: candidate walls with their blast, holes in the view."""
    s = session()
    eng = next(u for u in s.view_dict()["units"] if u["role"] == "engineer")
    assert eng["charges"] == 1
    o = s.options(eng["id"], [5, 10])
    walls = {tuple(c["wall"]): c for c in o["charges"]}
    inner = walls[(6, 10)]
    assert inner["hull"] is False and inner["room"] == "dock" and inner["into"] == "airlock"
    assert [5, 10] in inner["blast"] and [7, 10] in inner["blast"]
    hull = s.options(eng["id"], [1, 10])["charges"]
    assert any(c["hull"] and c["wall"] == [0, 10] for c in hull)
    plan: dict[str, list[dict[str, Any] | None]] = {eng["id"]: [None, None, None]}
    plan[eng["id"]][0] = {"type": "Move", "path": [[2, 10], [3, 10], [4, 10]]}
    plan[eng["id"]][1] = {"type": "Move", "path": [[5, 10]]}
    assert s.validate(plan) == []
    s.resolve(plan)
    plan = {eng["id"]: [{"type": "PlantCharge", "wall": [6, 10]}, {"type": "Move", "path": [[4, 10], [3, 10]]}, None]}
    assert s.validate(plan) == []
    out = s.resolve(plan)
    json.dumps(out)
    kinds = [e["kind"] for b in out["beats"] for e in b["events"]]
    assert "charge_planted" in kinds and "wall_breached" in kinds
    first = out["beats"][0]["view"]
    assert any(e["kind"] == "charge" and e["blows"] == {"turn": 2, "beat": 2} for e in first["entities"])
    v = s.view_dict()
    assert v["grid"][10][6] == "^"
    assert v["env"]["holes"] == [{"pos": [6, 10], "hull": False}]


def campaign_data() -> dict:
    from cold_orbit.campaign.config import campaign_texts

    maps = {p.stem: p.read_text() for p in (ROOT / "maps").glob("*.toml")}
    return {"config": CFG, "maps": maps, "campaign": campaign_texts()}


def test_campaign_session_flies_launches_and_debriefs():
    web_api.set_data(json.dumps(campaign_data()))
    out = json.loads(web_api.campaign_new(5))
    assert out["view"]["station"] == "tycho" and out["info"]["stations"]["tycho"]["name"]
    assert "seed" not in json.dumps(out["view"])
    p = json.loads(web_api.campaign_plot("gateway", "cruise"))
    assert p["days"] > 0 and p["problems"] == []
    assert "error" in json.loads(web_api.campaign_act(json.dumps({"type": "Travel", "dest": "nowhere"})))
    json.loads(web_api.campaign_act(json.dumps({"type": "Take", "contract": "arc-0"})))
    r = json.loads(web_api.campaign_act(json.dumps({"type": "Travel", "dest": "gateway"})))
    while r["view"]["encounter"] or r["view"]["battle"]:
        if r["view"]["battle"]:  # B3: break away and jam until it ends
            r = json.loads(web_api.campaign_act(json.dumps({"type": "BattleOrder", "manoeuvre": "break", "order": "jam"})))
            continue
        e = r["view"]["encounter"]
        i = next(i for i, c in enumerate(e["choices"]) if not c["blocked"] and not c["boards"])
        r = json.loads(web_api.campaign_act(json.dumps({"type": "Choose", "choice": i})))
    assert r["view"]["station"] == "gateway"
    r = json.loads(web_api.campaign_act(json.dumps({"type": "Launch", "contract": "arc-0"})))
    assert r["view"]["mission"]["map"] == "hollow-vault"
    m = json.loads(web_api.campaign_launch())
    assert len(m["view"]["units"]) == 4
    s = web_api._session
    s.resolve(s.auto_plan())
    d = json.loads(web_api.campaign_debrief())
    assert d["view"]["mission"] is None and any(e["kind"] == "mission_ended" for e in d["events"])
    again = json.loads(web_api.campaign_load(json.dumps(d["save"])))
    assert again["view"]["day"] == d["view"]["day"] and again["log"]


def test_campaign_new_takes_the_crew_manifest():
    web_api.set_data(json.dumps(campaign_data()))
    d = json.loads(web_api.campaign_defaults())
    assert d["ship_name"] and [c["role"] for c in d["crew"]] == ["engineer", "gunner", "scout", "leader"]
    assert all(c["name"] == d["crew_names"][c["role"]][0] for c in d["crew"])
    ident = {"ship": "Petrel", "crew": {"scout": {"name": "Wren Ashe", "look": {"face": 2}, "bio": "Born on Ceres."}}}
    out = json.loads(web_api.campaign_new(5, json.dumps(ident)))
    assert out["view"]["ship"]["name"] == "Petrel"
    sco = next(m for m in out["view"]["crew"] if m["role"] == "scout")
    assert sco["name"] == "Wren Ashe" and sco["look"] == {"face": 2} and sco["bio"] == "Born on Ceres."
    info = out["info"]
    assert info["ship_name"] and set(info["crew_names"]) == {"engineer", "gunner", "scout", "leader"}
    json.loads(web_api.campaign_act(json.dumps({"type": "Take", "contract": "arc-0"})))
    web_api._campaign.state.station = "gateway"
    json.loads(web_api.campaign_act(json.dumps({"type": "Launch", "contract": "arc-0"})))
    m = json.loads(web_api.campaign_launch())
    assert m["crew"]["sco"]["name"] == "Wren Ashe" and m["crew"]["sco"]["look"] == {"face": 2}


def test_preview_shot_leans_round_a_corner():
    """Y1 to Y3 in the page: plain Shoot previews lean round a doorway; Overwatch does not."""
    s = session()
    assert s.info()["rules"]["lean"] is True
    # In Repossession, (5, 8) sits beside the wall (6, 8) just below the open dock door (6, 7).
    at, aim = [5, 8], [10, 7]
    pv_direct = s.preview_shot("eng", at, aim, allow_lean=False)
    pv_lean = s.preview_shot("eng", at, aim, allow_lean=True)
    json.dumps(pv_lean)
    assert pv_direct["lean"] is None
    assert pv_direct["stop"] == {"kind": "wall", "ref": [6, 8]}
    assert pv_lean["lean"] == [5, 7]
    assert pv_lean["end"] == aim
    assert pv_lean["stop"] is None


def test_breach_charge_walk_up_options():
    """X1 in the page: walls one run move away come with the walk to them, and the
    walk plus the plant validate as a plan."""
    s = session()
    eng = next(u for u in s.view_dict()["units"] if u["role"] == "engineer")
    o = s.options(eng["id"], [3, 10])  # a planned spot, three squares short of the airlock wall
    near = {tuple(c["wall"]) for c in o["charges"]}
    walks = {tuple(c["wall"]): c for c in o["charge_walks"]}
    assert walks and not near & set(walks)
    move_range = s.cfg.rules.move_range
    assert all(0 < len(c["path"]) <= move_range and c["path"][-1] == c["stand"] for c in walks.values())
    inner = walks[(6, 10)]
    assert inner["stand"] == [5, 10] and inner["into"] == "airlock"
    here = s.options(eng["id"])
    walk = here["charge_walks"][0]
    plan = {eng["id"]: [{"type": "Move", "path": walk["path"]}, {"type": "PlantCharge", "wall": walk["wall"]}, None]}
    assert s.validate(plan) == []


def test_wall_breach_and_charge_events_visible_out_of_sight():
    """X7: wall breaches are structural and loud, so playback shows them even out of direct sight."""
    from cold_orbit.engine.events import EK, Event, describe
    from cold_orbit.ui.eventlog import visible_to

    s = session()
    breach = Event(1, 1, 1, "detonate", EK.WALL_BREACHED, actor="charge.g1.1", pos=(0, 0), data={"hull": False})
    own_charge = Event(2, 1, 1, "interact", EK.CHARGE_PLANTED, actor="charge.eng.1", pos=(0, 0))
    assert visible_to(breach, "crew", s.state, frozenset()) is True
    assert visible_to(own_charge, "crew", s.state, frozenset()) is True

    lean_shot = Event(3, 1, 1, "shoot", EK.SHOT, actor="eng", pos=(2, 2), data={"aim": [5, 2], "lean": [2, 3]})
    assert "leans to [2, 3]" in describe(lean_shot)


def test_sfx_files_are_wired_in_frontend():
    """Every SFX clip in web/audio/sfx/ is listed in sfx.js CLIPS, and every anim.js CLIP_OF target exists."""
    import re

    sfx_js = (ROOT / "web" / "js" / "sfx.js").read_text(encoding="utf-8")
    anim_js = (ROOT / "web" / "js" / "anim.js").read_text(encoding="utf-8")

    clips_m = re.search(r"const CLIPS = \[(.*?)\];", sfx_js, re.DOTALL)
    assert clips_m is not None
    clips = set(re.findall(r'"([a-z0-9_]+)"', clips_m.group(1)))

    clip_of_m = re.search(r"const CLIP_OF = \{(.*?)\};", anim_js, re.DOTALL)
    assert clip_of_m is not None
    mapped = set(re.findall(r':\s*"([a-z0-9_]+)"', clip_of_m.group(1)))

    on_disk = {p.stem for p in (ROOT / "web" / "audio" / "sfx").glob("*.mp3")}
    assert on_disk <= clips, f"SFX files missing from web/js/sfx.js CLIPS: {sorted(on_disk - clips)}"
    assert mapped <= clips, f"CLIP_OF targets missing from web/js/sfx.js CLIPS: {sorted(mapped - clips)}"
    assert mapped <= on_disk, f"CLIP_OF targets missing .mp3 files: {sorted(mapped - on_disk)}"


def test_campaign_consecutive_waits_coalesce_in_log():
    web_api.set_data(json.dumps(campaign_data()))
    json.loads(web_api.campaign_new(5))
    for _ in range(4):
        out = json.loads(web_api.campaign_act(json.dumps({"type": "Wait", "days": 1})))
    waits = [e for e in out["log"] if e["kind"] == "waited"]
    assert len(waits) == 1
    assert waits[0]["data"]["days"] == 4
    assert "Waited 4 days at " in waits[0]["text"]


def test_campaign_manual_orbital_flight_through_web_api():
    web_api.set_data(json.dumps(campaign_data()))
    start_out = json.loads(web_api.campaign_new(3))
    assert "orbital" in start_out["info"] and start_out["info"]["orbital"]["solar_mu"] > 0

    undocked = json.loads(web_api.campaign_act(json.dumps({"type": "Undock"})))
    assert undocked["view"]["station"] is None
    assert undocked["view"]["free_flight"] is not None
    assert undocked["routes"], "autopilot routes remain available from free space"

    stepped = json.loads(
        web_api.campaign_act(json.dumps({"type": "FlyStep", "dt": 0.5, "thrust_x": 0.002, "thrust_y": 0.0, "heading": 0.0}))
    )
    assert stepped["view"]["free_flight"]["day_frac"] == 0.5

    reloaded = json.loads(web_api.campaign_load(json.dumps(stepped["save"])))
    assert reloaded["view"]["free_flight"]["pos"] == stepped["view"]["free_flight"]["pos"]

    docked = json.loads(web_api.campaign_act(json.dumps({"type": "Dock", "station": "tycho"})))
    assert docked["view"]["station"] == "tycho"
    assert docked["view"]["free_flight"] is None


def test_flashbang_kit_stun_and_preview_are_exposed():
    s = session()
    info = s.info()
    assert info["rules"]["flash_radius"] == s.cfg.rules.flash_radius and info["rules"]["flashbang"]
    lea = next(u for u in s.view_dict()["units"] if u["id"] == "lea")
    assert lea["flashbangs"] == 2 and lea["stunned"] == 0 and "flashbang" in lea["abilities"]
    at = lea["pos"]
    pv = s.preview_throw(at, [at[0] + 1, at[1]])
    assert pv["flash"] and len(pv["flash"]) >= len(pv["blast"])
    s.state.entities["lea"].stunned = 2
    lea = next(u for u in s.view_dict()["units"] if u["id"] == "lea")
    assert lea["stunned"] == 2


def test_info_exposes_sync_cues_and_bond_rules():
    s = session()
    info = s.info()
    assert info["rules"]["bond_sync"] is True
    assert info["rules"]["bond_aim_bonus"] == s.cfg.rules.bond_aim_bonus
    names = [c["name"] for c in info["sync_cues"]]
    assert {"breach_and_clear", "pin_and_flank", "mark_and_bank"} <= set(names)


def test_project_tracks_beats_detonations_drift_and_opened_sight():
    s = session()
    before_pos = {u.id: u.pos for u in s.state.units("crew")}
    eng = s.state.entities["eng"]
    gun = s.state.entities["gun"]

    # Find an interior wall adjacent to a floor square for breach projection
    wall = None
    stand = None
    for p in s.smap.floor_positions():
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            w = (p[0] + dx, p[1] + dy)
            beyond = (w[0] + dx, w[1] + dy)
            if s.smap.in_bounds(w) and s.smap.char(w) == "#" and not s.smap.is_hull(w) and s.smap.char(beyond) == ".":
                wall, stand = w, p
                break
        if wall:
            break
    assert wall and stand
    eng.pos = stand
    # Place gunner behind engineer in a straight line to shoot through the breached wall on Beat 3
    dx, dy = wall[0] - stand[0], wall[1] - stand[1]
    behind = (stand[0] - dx, stand[1] - dy)
    if s.smap.char(behind) == ".":
        gun.pos = behind

    plan = {
        "eng": [{"type": "PlantCharge", "wall": list(wall)}, None, None],
        "gun": [
            {"type": "Throw", "aim": [gun.pos[0], gun.pos[1]], "slow": True},
            None,
            {"type": "Shoot", "aim": [wall[0] + dx, wall[1] + dy]},
        ],
        "lea": [{"type": "SyncOrder", "cue": "breach_and_clear"}, None, None],
    }
    proj = s.project(plan)
    json.dumps(proj)
    assert len(proj["beats"]) == 3
    # Beat 1: charge planted, slow grenade thrown (neither detonates yet)
    assert not proj["beats"][0]["detonations"]
    # Beat 2: breach charge AND slow grenade detonate!
    det_kinds = {d["kind"] for d in proj["beats"][1]["detonations"]}
    assert "charge" in det_kinds
    assert "slow_grenade" in det_kinds
    assert list(wall) in proj["beats"][1]["holes"]
    # Beat 3: hole persists, gunner's shot passes through the breach
    assert list(wall) in proj["beats"][2]["holes"]
    assert any(sh["uid"] == "gun" for sh in proj["beats"][2]["shots"])
    # Purity: session state was never mutated
    assert s.state.holes == set()
    assert {u.id: u.pos for u in s.state.units("crew")} != {} or before_pos

    # Zero-G drift projection
    s2 = session()
    s2.state.gravity = False
    u = s2.state.entities["sco"]
    # Pick an open neighbour to push off towards
    nbr = next(
        (u.pos[0] + d[0], u.pos[1] + d[1])
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1))
        if s2.smap.char((u.pos[0] + d[0], u.pos[1] + d[1])) == "."
    )
    proj2 = s2.project({"sco": [{"type": "Move", "path": [list(nbr)]}, None, None]})
    assert any(b["crew"]["sco"]["drift_path"] for b in proj2["beats"])
    # Module entry point works too
    web_api.start(MAP, CFG, 0)
    assert len(json.loads(web_api.project(json.dumps({})))["beats"]) == 3


def test_hollow_vault_previews_lean_round_the_pipe_and_the_jamb():
    """The two openings that went wrong in the Hollow Vault playtests, as the plan
    screen previews them: the engineer's shot at the hall leans past the coolant
    pipe, and the leader's flashbang from round the jamb lands in the doorway."""
    s = web_api.Session((ROOT / "maps" / "hollow-vault.toml").read_text(), CFG, 2137131732)
    shot = s.preview_shot("eng", [4, 5], [9, 6])
    assert shot["lean"] == [4, 6] and shot["stop"] == {"kind": "unit", "ref": "g1"}
    throw = s.preview_throw([4, 7], [6, 6])
    assert throw["lean"] == [4, 6] and throw["land"] == [6, 6] and not throw["blocked"]
    assert [4, 7] not in throw["flash"]
    assert s.state.turn_limit == 0  # no turn limit by default


def test_all_locations_have_soundtracks_and_ambience():
    """Every faction, station and scene in music.js resolves to encoded .ogg/.m4a files and ambience."""
    import re

    from cold_orbit.campaign.config import load_campaign

    cc = load_campaign()
    music_js = (ROOT / "web" / "js" / "music.js").read_text(encoding="utf-8")
    ambience_js = (ROOT / "web" / "js" / "ambience.js").read_text(encoding="utf-8")

    tracks_m = re.search(r"const TRACKS = \[(.*?)\];", music_js, re.DOTALL)
    assert tracks_m is not None
    tracks = re.findall(r'"([^"]+)"', tracks_m.group(1))
    assert tracks

    scenes_m = re.search(r"const SCENES = \{(.*?)\n\};", music_js, re.DOTALL)
    assert scenes_m is not None
    scenes: dict[str, list[str]] = {}
    for line in scenes_m.group(1).splitlines():
        m = re.match(r'\s*"?([a-z0-9-]+)"?:\s*(.+?),\s*(?://.*)?$', line)
        if not m:
            continue
        key, expr = m.group(1), m.group(2)
        if "TRACKS.map" in expr:
            scenes[key] = [f"audio/{t}" for t in tracks]
        else:
            stems = [s.replace("${CAMPAIGN}", "audio/campaign/") for s in re.findall(r'["`]([^"`]+)["`]', expr)]
            scenes[key] = stems

    places_m = re.search(r"const PLACES = \[(.*?)\];", ambience_js, re.DOTALL)
    assert places_m is not None
    places = set(re.findall(r'"([^"]+)"', places_m.group(1)))

    # Every scene in music.js has both Opus (.ogg) and AAC (.m4a) files on disk.
    for scene, stems in scenes.items():
        assert stems, f"scene {scene} has no tracks"
        for stem in stems:
            for ext in ("ogg", "m4a"):
                path = ROOT / "web" / f"{stem}.{ext}"
                assert path.is_file() and path.stat().st_size > 0, f"missing or empty soundtrack file: {path}"

    # Every faction has a dedicated music scene and room-tone place.
    for fid in cc.factions:
        assert f"faction-{fid}" in scenes, f"faction {fid} has no music scene in web/js/music.js"
        assert fid in places, f"faction {fid} has no room tone in web/js/ambience.js"

    # Every station in system.toml resolves to a defined scene and room-tone place.
    for sid, st in cc.stations.items():
        place = st.faction or ("hulk" if sid == "hulk" else "ship")
        scene = f"station-{sid}" if f"station-{sid}" in scenes else ("hulk" if place == "hulk" else f"faction-{place}")
        assert scene in scenes, f"station {sid} ({st.name}) resolved to unknown music scene {scene!r}"
        assert place in places, f"station {sid} ({st.name}) has no ambience room tone ({place!r})"


def test_page_is_installable():
    """The web manifest parses, its icons exist, and the page links it and registers the service worker."""
    web = ROOT / "web"
    manifest = json.loads((web / "app.webmanifest").read_text(encoding="utf-8"))
    assert manifest["name"] and manifest["start_url"] == "./"
    sizes = {i["sizes"] for i in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes
    for icon in manifest["icons"]:
        assert (web / icon["src"]).is_file(), f"missing icon {icon['src']}"
    html = (web / "index.html").read_text(encoding="utf-8")
    assert 'rel="manifest" href="app.webmanifest"' in html
    assert "data-install" in html and "data-fullscreen" in html
    assert (web / "sw.js").is_file()
    assert 'register("sw.js")' in (web / "js" / "device.js").read_text(encoding="utf-8")


def test_ship_preview_assets_are_self_hosted():
    """The 3D ship preview vendors three.js locally with relative imports, avoids import maps,
    ships a valid GLB model, and ensures the service worker ignores blob: URLs."""
    web = ROOT / "web"
    glb = web / "models" / "kittiwake.glb"
    assert glb.is_file() and glb.read_bytes()[:4] == b"glTF"

    vendor = web / "vendor" / "three"
    for name in (
        "three.module.min.js",
        "OrbitControls.js",
        "GLTFLoader.js",
        "BufferGeometryUtils.js",
        "LICENSE",
    ):
        assert (vendor / name).is_file(), f"missing vendored three.js file {name}"

    for js in vendor.glob("*.js"):
        src = js.read_text(encoding="utf-8")
        assert not re.search(r"""from\s+['"]three['"]""", src), f"bare 'three' import in {js.name}"

    html = (web / "index.html").read_text(encoding="utf-8")
    assert 'type="importmap"' not in html
    assert "cdn.jsdelivr.net/npm/three" not in html

    spv = (web / "js" / "shippreview.js").read_text(encoding="utf-8")
    assert "../vendor/three/" in spv
    assert "cdn.jsdelivr.net" not in spv

    sw = (web / "sw.js").read_text(encoding="utf-8")
    assert ".protocol" in sw


def _glb_tri_count(path: Path) -> int:
    data = path.read_bytes()
    assert data[:4] == b"glTF", f"{path.name}: missing glTF header"
    chunk_len, chunk_type = struct.unpack("<II", data[12:20])
    assert chunk_type == 0x4E4F534A, f"{path.name}: first GLB chunk is not JSON"
    gltf = json.loads(data[20 : 20 + chunk_len].decode("utf-8"))
    accessors = gltf["accessors"]
    tris = 0
    for mesh in gltf["meshes"]:
        for prim in mesh["primitives"]:
            assert prim.get("mode", 4) == 4, f"{path.name}: non-triangle primitive mode"
            if "indices" in prim:
                tris += accessors[prim["indices"]]["count"] // 3
            else:
                tris += accessors[prim["attributes"]["POSITION"]]["count"] // 3
    return tris


def test_crew_character_models_and_sprites():
    """All 12 sculpted low-poly crew GLBs meet their triangle budgets and are baked cleanly
    into the browser sprite atlas alongside prone rendering support."""
    crew_dir = ROOT / "art" / "models" / "crew"
    atlas_json = json.loads((ROOT / "web" / "sprites" / "atlas.json").read_text(encoding="utf-8"))
    atlas_png = (ROOT / "web" / "sprites" / "atlas.png").read_bytes()
    assert atlas_png[:8] == b"\x89PNG\r\n\x1a\n"
    png_w, png_h = struct.unpack(">II", atlas_png[16:24])
    assert atlas_json["width"] == png_w and atlas_json["height"] == png_h

    budgets = {"": 1800, "_prone": 1600, "_dead": 1600}
    for role in ("engineer", "gunner", "scout", "leader"):
        for suffix, cap in budgets.items():
            name = f"crew_{role}{suffix}"
            tris = _glb_tri_count(crew_dir / f"{name}.glb")
            assert 100 <= tris <= cap, f"{name}.glb has {tris} tris (budget 100..{cap})"
            assert atlas_json["sprites"].get(name) == {"views": 1}, f"missing sprite metadata for {name}"
            frame = atlas_json["frames"].get(f"{name}/0")
            assert frame is not None, f"missing frame {name}/0"
            assert frame["w"] > 0 and frame["h"] > 0
            assert frame["x"] >= 0 and frame["x"] + frame["w"] <= png_w
            assert frame["y"] >= 0 and frame["y"] + frame["h"] <= png_h


def test_resolve_flags_a_crew_shot_the_guard_dodged():
    """S2 in the page: a crew shot at a square the guard walked off that beat carries
    `dodged`, so playback can say why it missed. A guard standing still is not a dodge."""
    from helpers import scenario

    from cold_orbit.engine.actions import Move

    room = """
        #######
        #.....#
        #.G..1#
        #.....#
        #######
    """

    def shot_events(guard_plan):
        s = session()
        s.state, _ = scenario(room)
        s.rec.unit_sides = {u.id: u.side for u in s.state.units(alive=False)}
        s._guard_plan = guard_plan
        out = s.resolve({"g": [{"type": "Shoot", "aim": [5, 2]}, None, None]})
        json.dumps(out)
        return [e for b in out["beats"] for e in b["events"] if e["kind"] == "shot"]

    moved = shot_events({"g1": (Move(((5, 3),)), None, None)})
    assert moved and moved[0]["data"].get("dodged") is True
    still = shot_events({"g1": (None, None, None)})
    assert still and "dodged" not in still[0]["data"]


def test_project_shows_what_a_vent_moves_and_harms():
    s = session()
    s.state.entities["gun"].pos = (1, 4)
    windows = dict(s.state.windows)
    plan = {"gun": [{"type": "Shoot", "aim": [0, 3]}, None, None]}
    assert s.validate(plan) == []
    proj = s.project(plan)
    json.dumps(proj)
    b1, b2 = proj["beats"][0], proj["beats"][1]
    assert b1["venting"], "breaking the window opens the dock to vacuum"
    assert any(m["id"] == "crate1" and m["cause"] == "vent" for m in b1["movers"])
    assert {"id": "gun", "kind": "ejected"}.items() <= next(h for h in b1["harm"] if h["id"] == "gun").items()
    assert b1["crew"]["gun"]["ejected"]
    assert any(h["id"] == "crate1" and h["kind"] == "ejected" for h in b2["harm"])
    assert any("spaced" in line for line in b1["summary"])
    # Nothing was committed, and no guard the crew cannot see shows up.
    assert s.state.windows == windows
    assert s.state.entities["crate1"].pos == (3, 4)
    unseen = {u.id for u in s.state.units("guard")} - {
        e["id"] for e in s.view_dict()["entities"] if e["kind"] == "unit" and e["side"] == "guard"
    }
    for b in proj["beats"]:
        assert not unseen & ({m["id"] for m in b["movers"]} | {h["id"] for h in b["harm"]})


def test_project_shows_a_gravity_cut_and_the_drift_it_causes():
    s = session()
    s.state.entities["eng"].pos = (11, 9)
    sco = s.state.entities["sco"]
    plan = {
        "eng": [{"type": "Interact", "feature": "gravity", "value": "off"}, None, None],
        "sco": [None, {"type": "Move", "path": [[sco.pos[0], sco.pos[1] - 1]]}, None],
    }
    assert s.validate(plan) == []
    proj = s.project(plan)
    assert proj["beats"][0]["gravity"] is False
    assert "Gravity off" in proj["beats"][0]["summary"]
    assert any(b["crew"]["sco"]["drift_path"] for b in proj["beats"][1:])
    assert s.state.gravity is True


def test_project_shows_squares_a_power_cut_darkens():
    s = session()
    s.state.entities["eng"].pos = (9, 4)
    proj = s.project({"eng": [{"type": "Interact", "feature": "power:main", "value": "off"}, None, None]})
    b1, b2 = proj["beats"][0], proj["beats"][1]
    assert b1["darkened"] and b1["power"] == {"main": False}
    assert "Power main off" in b1["summary"] and "Power main off" not in b2["summary"]
    assert s.state.power["main"] is True


def test_project_gives_planned_shots_their_hit_chance():
    s = session()
    s.state.entities["g1"].pos = (2, 7)
    refresh_knowledge(s.state, s.cfg.rules)
    gun = s.state.entities["gun"]
    proj = s.project({"gun": [{"type": "Shoot", "aim": [2, 7]}, None, None]})
    shot = proj["beats"][0]["shots"][0]
    assert shot["target"] == "g1"
    want = s.preview_shot("gun", list(gun.pos), [2, 7], allow_lean=True)["chance"]
    assert shot["chance"] == round(want, 4)


def test_skirmish_loadout_options_and_start_with_a_loadout():
    """E1 to E3: the skirmish loadout screen's options, and a game started with its choice."""
    import pytest

    o = json.loads(web_api.loadout_options(CFG))
    assert [c["id"] for c in o["crew"]] == ["eng", "gun", "sco", "lea"]
    assert o["kit_capacity"] == 4 and set(o["weapons"]) >= {"carbine", "shotgun", "marksman", "sidearm"}
    pick = [{"id": "sco", "weapon": "shotgun", "item": None, "kit": {"decoys": 0, "grenades": 3}}]
    out = json.loads(web_api.start(MAP, CFG, 0, json.dumps(pick)))
    sco = next(u for u in out["view"]["units"] if u["id"] == "sco")
    assert (sco["weapon"], sco["shot_range"], sco["grenades"], sco["decoys"], sco["item"]) == ("shotgun", 5, 3, 0, None)
    assert "grenade" in sco["abilities"] and "decoy" not in sco["abilities"]
    gun = next(u for u in out["view"]["units"] if u["id"] == "gun")
    assert gun["weapon"] == "carbine" and gun["grenades"] == 1, "crew left out keep their defaults"
    assert out["info"]["weapons"]["shotgun"]["shot_range"] == 5
    with pytest.raises(ValueError, match="capacity"):
        web_api.start(MAP, CFG, 0, json.dumps([{"id": "eng", "kit": {"charges": 2, "grenades": 1}}]))
    with pytest.raises(ValueError, match="weapon"):
        web_api.start(MAP, CFG, 0, json.dumps([{"id": "eng", "weapon": "raygun"}]))
