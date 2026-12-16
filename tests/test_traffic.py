"""World traffic (campaign rules W1 to W6): presentation only, a pure function of seed and day."""

from __future__ import annotations

import copy
import itertools
import json

import pytest

from cold_orbit import web_api
from cold_orbit.campaign import traffic as T
from cold_orbit.campaign.actions import Wait
from cold_orbit.campaign.apply import apply, new_campaign
from cold_orbit.campaign.bases import base_info
from cold_orbit.campaign.config import campaign_from_texts, campaign_texts, load_campaign
from cold_orbit.campaign.orbits import dist, station_position
from cold_orbit.campaign.state import FreeFlight
from cold_orbit.campaign.view import make_view


@pytest.fixture(scope="module")
def cc():
    return load_campaign()


def test_same_seed_and_day_give_the_same_world_and_seeds_differ(cc):
    a = T.flights_between(cc, 3, 0, 30)
    T._CACHE.clear()
    assert T.flights_between(cc, 3, 0, 30) == a
    assert [f["name"] for f in T.flights_between(cc, 4, 0, 30)] != [f["name"] for f in a]


def test_flights_leave_from_and_arrive_at_their_stations(cc):
    flights = T.flights_between(cc, 11, 0, 60)
    assert len(flights) > 40
    for f in flights:
        assert f["arrive"] > f["depart"]
        assert dist(tuple(f["from"]), station_position(cc, f["origin"], f["depart"])) < 1e-9
        assert dist(tuple(f["to"]), station_position(cc, f["dest"], f["arrive"])) <= cc.rules.dock_range
        assert "fuel" in cc.stations[f["origin"]].services and "fuel" in cc.stations[f["dest"]].services


def test_a_query_finds_every_flight_in_the_air_that_a_wider_query_finds(cc):
    wide = T.flights_between(cc, 2, -400, 200)
    narrow = {f["id"] for f in T.flights_between(cc, 2, 50, 55)}
    expect = {f["id"] for f in wide if f["depart"] <= 55 and f["arrive"] >= 50}
    assert narrow == expect


def test_patrols_stay_within_their_faction(cc):
    for f in T.flights_between(cc, 5, 0, 80):
        if cc.traffic.classes[f["cls"]].same_faction_only:
            assert cc.stations[f["origin"]].faction == cc.stations[f["dest"]].faction


def test_traffic_is_read_only_and_never_shows_the_seed(cc):
    s, _ = new_campaign(cc, 12345)
    before = copy.deepcopy(s)
    w = T.world_view(s, cc)
    assert s == before
    assert "12345" not in json.dumps(w)
    # the rules do not see traffic: the same action gives the same state with or without it
    plain = cc.model_copy(update={"traffic": None})
    s1, e1 = apply(s, Wait(5), cc)
    s2, e2 = apply(s, Wait(5), plain)
    assert s1 == s2 and [e.to_dict() for e in e1] == [e.to_dict() for e in e2]
    assert make_view(s1, cc)["day"] == make_view(s1, plain)["day"]


def test_board_agrees_with_the_flights(cc):
    s, _ = new_campaign(cc, 8)
    s, _ = apply(s, Wait(20), cc)
    board = T.station_board(cc, s.seed, s.station, s.day)
    t = cc.traffic
    flights = {f["id"]: f for f in T.flights_between(cc, s.seed, s.day - t.board_days, s.day + t.board_days)}
    for row in board["arrivals"]:
        f = flights[row["id"]]
        assert f["dest"] == s.station and f["arrive"] == row["day"]
        assert abs(row["day"] - s.day) <= t.board_days
    for row in board["departures"]:
        f = flights[row["id"]]
        assert f["origin"] == s.station and f["depart"] == row["day"]
    assert board["arrivals"] or board["departures"]


def test_each_craft_flies_voyage_after_voyage_from_where_it_docked(cc):
    t = cc.traffic
    names: dict[str, int] = {}
    for cls, h in T._fleets(cc):
        vs = T._voyages(cc, 6, cls, h, 200)["list"]
        assert vs and vs[-1]["depart"] > 200
        for a, b in itertools.pairwise(vs):
            assert b["origin"] == a["dest"]
            assert t.layover_min <= b["depart"] - a["arrive"] <= t.layover_max
        names[vs[0]["name"]] = names.get(vs[0]["name"], 0) + 1
    assert all(n == 1 for n in names.values())


def test_visiting_crews_are_in_port_on_the_day(cc):
    t = cc.traffic
    seen = 0
    for day in range(0, 60, 3):
        crowd = T.docked_crew(cc, 9, "tycho", day)
        assert len(crowd) <= t.crowd_max
        for p in crowd:
            seen += 1
            assert p["arrived"] <= day < p["leaves"]
            hull = next(x for x in T._fleets(cc) if f"{x[0]}-{x[1]}" == p["id"])
            vs = T._voyages(cc, 9, *hull, day)["list"]
            assert not any(f["depart"] <= day < f["arrive"] for f in vs)  # not in flight
            nxt = next(f for f in vs if f["depart"] > day)
            assert nxt["origin"] == "tycho" and nxt["depart"] == p["leaves"]
            assert t.classes[hull[0]].visits
            assert all("{" not in line for line in p["lines"])
    assert seen


def test_a_crew_member_stays_with_their_craft(cc):
    who: dict[str, str] = {}
    for day in range(120):
        for st in ("tycho", "gateway", "phobos"):
            for p in T.docked_crew(cc, 13, st, day):
                assert who.setdefault(p["id"], p["name"]) == p["name"]
    assert who


def test_base_has_a_crowd_and_people_know_how_to_wander(cc):
    s, _ = new_campaign(cc, 1)
    info = base_info(s, cc)
    assert all(n["wander"] in ("room", "base", "still") for n in info["npcs"])
    assert all(p["colour"].startswith("#") for p in info["crowd"])


def test_news_is_dated_newest_first_and_never_before_the_start(cc):
    s, _ = new_campaign(cc, 21)
    s, _ = apply(s, Wait(40), cc)
    items = T.news(s, cc)
    assert items
    days = [n["day"] for n in items]
    assert days == sorted(days, reverse=True)
    assert all(s.day - cc.traffic.news_days <= d <= s.day for d in days)
    assert len(items) <= cc.traffic.news_max
    s0, _ = new_campaign(cc, 21)
    assert all(n["day"] >= cc.rules.start_day for n in T.news(s0, cc))


def test_chatter_comes_from_craft_near_the_ship(cc):
    t = cc.traffic
    for f in T.flights_between(cc, 4, 30, 30):
        if f["depart"] < 30 < f["arrive"]:
            break
    s, _ = new_campaign(cc, 4)
    s = copy.deepcopy(s)
    s.day = 30
    s.station = None
    s.free_flight = FreeFlight(pos=T.flight_position(f, 30), vel=(0.0, 0.0))
    chat = [n for n in T.news(s, cc) if n["kind"] == "chatter"]
    assert any(f["name"] in n["text"] for n in chat)
    assert t.chatter


def test_locals_circle_every_port(cc):
    loc = T.locals_for(cc, 3)
    ports = {k for k, s in cc.stations.items() if "fuel" in s.services}
    assert {x["station"] for x in loc} == ports
    for x in loc:
        lo, hi = cc.traffic.classes[x["cls"]].period_s
        assert lo <= x["period_s"] <= hi
        assert x["body"] == cc.stations[x["station"]].body


def test_config_without_traffic_still_loads_and_the_page_gets_an_empty_world():
    texts = campaign_texts()
    del texts["traffic"]
    plain = campaign_from_texts(texts)
    s, _ = new_campaign(plain, 1)
    assert T.world_view(s, plain) == {"flights": [], "locals": [], "board": None, "news": []}


def test_bad_traffic_goods_are_refused():
    texts = campaign_texts()
    texts["traffic"] = texts["traffic"].replace('goods = ["ore", "ice"]', 'goods = ["ore", "unobtainium"]')
    with pytest.raises(ValueError, match="unknown good"):
        campaign_from_texts(texts)


def test_page_view_carries_the_world():
    from test_web_api import campaign_data

    web_api.set_data(json.dumps(campaign_data()))
    out = json.loads(web_api.campaign_new(5))
    assert {"flights", "locals", "board", "news"} <= set(out["world"])
    assert out["world"]["board"] is not None
    assert "classes" in out["info"]["traffic"]
    assert all(len(f["from"]) == 2 and len(f["to"]) == 2 for f in out["world"]["flights"])
