"""Loadouts in the campaign (rules M6, C6, C10; tactical E1 to E3)."""

from __future__ import annotations

import pytest

from cold_orbit.campaign.actions import Debrief, Equip, Hire, Launch, Outfit, Take
from cold_orbit.campaign.apply import apply, new_campaign, validate
from cold_orbit.campaign.config import load_campaign
from cold_orbit.campaign.state import CampaignState
from cold_orbit.campaign.view import make_view


@pytest.fixture(scope="module")
def cc():
    return load_campaign()


def start(cc) -> CampaignState:
    s, _ = new_campaign(cc, 0)
    s.credits = 5000
    return s


def test_c1_the_crew_start_with_their_roles_weapon(cc):
    s = start(cc)
    assert {m.weapon for m in s.crew} == {"carbine"}
    assert s.locker == {}
    assert make_view(s, cc)["crew"][0]["weapon"] == "carbine"


def test_m6_weapons_and_kit_can_be_bought_into_the_locker(cc):
    s = start(cc)
    s2, _evs = apply(s, Outfit(None, "weapon:shotgun"), cc)
    s2, _ = apply(s2, Outfit(None, "grenades", 2), cc)
    s2, _ = apply(s2, Outfit(None, "item:smoke"), cc)
    assert s2.locker == {"weapon:shotgun": 1, "grenades": 2, "item:smoke": 1}
    assert s2.credits < s.credits
    assert make_view(s2, cc)["locker"] == s2.locker
    assert validate(s, Outfit(None, "weapon:carbine"), cc), "the carbine is not sold"


def test_m6_a_weapon_bought_for_a_member_sends_the_old_one_to_the_locker(cc):
    s, _ = apply(start(cc), Outfit("gun", "weapon:marksman"), cc)
    assert s.member("gun").weapon == "marksman" and s.locker == {"weapon:carbine": 1}


def test_c10_equip_swaps_kit_and_weapons_with_the_locker(cc):
    s = start(cc)
    s, _ = apply(s, Outfit(None, "weapon:shotgun"), cc)
    s, _ = apply(s, Outfit(None, "grenades", 2), cc)
    s2, evs = apply(s, Equip("sco", weapon="shotgun", item="", kit={"decoys": 1, "grenades": 2}), cc)
    m = s2.member("sco")
    assert (m.weapon, m.item, m.decoys, m.grenades) == ("shotgun", None, 1, 2)
    assert s2.locker == {"weapon:carbine": 1, "item:smoke": 1, "decoys": 1}
    assert any(e.kind.value == "crew_equipped" for e in evs)
    assert m.start().weapon == "shotgun"


def test_c10_equip_needs_the_locker_and_the_room(cc):
    s = start(cc)
    assert any("locker" in e for e in validate(s, Equip("eng", weapon="shotgun"), cc))
    assert any("locker" in e for e in validate(s, Equip("eng", kit={"grenades": 1}), cc))
    s, _ = apply(s, Outfit(None, "flashbangs", 3), cc)
    assert any("no room" in e for e in validate(s, Equip("eng", kit={"flashbangs": 3}), cc))
    assert not validate(s, Equip("eng", kit={"flashbangs": 2}), cc)


def test_c10_equip_is_allowed_while_a_mission_waits_and_changes_who_goes_in(cc):
    s = start(cc)
    s, _ = apply(s, Take("arc-0"), cc)
    s, _ = apply(s, Outfit(None, "weapon:sidearm"), cc)
    s.station = "gateway"
    s, _ = apply(s, Launch("arc-0"), cc)
    assert validate(s, Outfit(None, "grenades"), cc), "nothing else while a mission waits"
    s2, _ = apply(s, Equip("lea", weapon="sidearm"), cc)
    lea = next(c for c in s2.mission.crew if c.id == "lea")
    assert lea.weapon == "sidearm"
    crew = [c.to_dict() for c in s2.mission.crew]
    s3, _ = apply(s2, Debrief({"outcome": "crew_win", "reason": "won", "crew": crew}), cc)
    assert s3.member("lea").weapon == "sidearm", "C4: the weapon comes back with its carrier"


def test_c6_a_new_hire_brings_the_hire_weapon(cc):
    s = start(cc)
    s.member("sco").status = "dead"
    s2, _ = apply(s, Hire("sco"), cc)
    assert s2.member("sco").weapon == cc.rules.hire_weapon == "sidearm"


def test_an_old_save_without_weapons_or_locker_loads(cc):
    d = start(cc).to_dict()
    d.pop("locker")
    for m in d["crew"]:
        m.pop("weapon")
    s = CampaignState.from_dict(d)
    assert s.locker == {} and s.member("gun").weapon is None
    assert make_view(s, cc)["crew"][1]["weapon"] == "carbine"
    s2, _ = apply(s, Outfit("gun", "weapon:shotgun"), cc)
    assert s2.locker == {"weapon:carbine": 1}


def test_terminal_outfit_to_locker_equip_and_loadout(cc):
    from cold_orbit.config import default_config
    from cold_orbit.ui.campaign_cli import CampaignCLI, equip_action

    assert equip_action("sco", ["weapon:shotgun", "item:none", "grenades=2"]) == {
        "type": "Equip",
        "crew": "sco",
        "weapon": "shotgun",
        "item": "",
        "kit": {"grenades": 2},
    }
    cmds = iter(
        ["outfit locker weapon:shotgun", "outfit locker grenades 2", "equip sco weapon:shotgun grenades=2 decoys=0", "loadout", "quit"]
    )
    out: list[str] = []
    cli = CampaignCLI(cc, default_config(), 0, input_fn=lambda _p: next(cmds), output_fn=out.append, colour=False)
    s = cli.run()
    sco = s.member("sco")
    assert (sco.weapon, sco.grenades, sco.decoys) == ("shotgun", 2, 0)
    text = "\n".join(out)
    assert "shotgun" in text and "Locker:" in text and "decoys 2" in text


def test_c10_equip_all_lets_two_crew_swap_weapons_with_an_empty_locker(cc):
    from cold_orbit.campaign.actions import EquipAll, action_from_dict

    s, _ = apply(start(cc), Outfit("gun", "weapon:marksman"), cc)
    s, _ = apply(s, Equip("eng", weapon="carbine"), cc)  # nothing changes: the engineer has one
    s.locker = {}
    swap = action_from_dict(
        {
            "type": "EquipAll",
            "loadouts": [
                {"crew": "gun", "weapon": "carbine", "kit": {"grenades": 0}},
                {"crew": "sco", "weapon": "marksman", "kit": {"grenades": 1}},
            ],
        }
    )
    assert validate(s, Equip("gun", weapon="carbine"), cc), "one at a time, the locker is empty"
    s2, evs = apply(s, swap, cc)
    assert (s2.member("gun").weapon, s2.member("sco").weapon) == ("carbine", "marksman")
    assert (s2.member("gun").grenades, s2.member("sco").grenades) == (0, 1)
    assert s2.locker == {}
    assert sum(e.kind.value == "crew_equipped" for e in evs) == 2
    greedy = EquipAll(({"crew": "gun", "weapon": "shotgun"},))
    assert any("not enough" in m for m in validate(s, greedy, cc))
