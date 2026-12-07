"""Walkable colony bases (docs/browser-build.md, "Colony bases"): presentation only."""

from __future__ import annotations

import json

import pytest

from cold_orbit import web_api
from cold_orbit.campaign.apply import new_campaign
from cold_orbit.campaign.bases import SERVICE_PANEL, base_info, reachable, rows, visible_points
from cold_orbit.campaign.config import Base, campaign_texts, load_campaign
from cold_orbit.config import DEFAULT_CONFIG_PATH


@pytest.fixture(scope="module")
def cc():
    return load_campaign()


def test_every_station_with_services_has_a_base_for_each_service(cc):
    for sid, st in cc.stations.items():
        if not st.services:
            continue
        assert st.base in cc.bases, sid
        panels = {p.panel for p in visible_points(cc.bases[st.base], st.services).values()}
        for svc in st.services:
            assert SERVICE_PANEL[svc] in panels, (sid, svc)
        assert "ship" in panels and "bar" in panels


def test_every_point_and_person_can_be_walked_to(cc):
    for bid, b in cc.bases.items():
        grid = rows(b)
        reach = reachable(grid, b.spawn)
        for pid, pt in b.points.items():
            assert pt.pos in reach, (bid, pid)
        for n in b.npcs:
            x, y = n.pos
            assert any(q in reach for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))), (bid, n.name)


def test_a_bad_layout_is_refused(cc):
    good = cc.bases["outpost"].model_dump()
    with pytest.raises(ValueError):
        Base.model_validate({**good, "spawn": [0, 0]})
    walled = good["layout"].replace("##+######+######+###", "####################")
    with pytest.raises(ValueError):
        Base.model_validate({**good, "layout": walled})
    with pytest.raises(ValueError):
        Base.model_validate({**good, "layout": good["layout"].replace("#.k...", "#.k..?", 1)})


def test_base_info_shows_only_the_stations_services(cc):
    s, _ = new_campaign(cc, 0)
    assert s.station == "tycho"
    info = base_info(s, cc)
    assert info["name"] == cc.stations["tycho"].name
    assert set(info["points"]) == {"berth", "market", "jobs", "medbay", "outfitter", "bar"}  # no clinic at Tycho
    assert len(info["static"]) == info["height"] and len(info["static"][0]) == info["width"]
    assert all(ch not in "ok" for r in info["static"] for ch in r)
    assert any(o["kind"] == "kiosk" for o in info["objects"])
    assert info["extraction_room"] == info["room_grid"][info["spawn"][1]][info["spawn"][0]]
    hostile = s.clone()
    hostile.rep[cc.stations["tycho"].faction] = cc.rules.dock_rep - 1
    assert set(base_info(hostile, cc)["points"]) == {"berth", "bar"}


def test_base_info_needs_a_docked_ship_and_a_base(cc):
    s, _ = new_campaign(cc, 0)
    away = s.clone()
    away.station = None
    with pytest.raises(ValueError):
        base_info(away, cc)
    away.station = "hulk"
    with pytest.raises(ValueError):
        base_info(away, cc)


def test_campaign_base_bridge():
    root = DEFAULT_CONFIG_PATH.parents[1]
    maps = {p.stem: p.read_text() for p in (root / "maps").glob("*.toml")}
    data = {"config": DEFAULT_CONFIG_PATH.read_text(), "maps": maps, "campaign": campaign_texts()}
    web_api.set_data(json.dumps(data))
    json.loads(web_api.campaign_new(1))
    out = json.loads(web_api.campaign_base())
    assert out["station"] == "tycho" and "berth" in out["points"]
    assert "seed" not in json.dumps(out)
