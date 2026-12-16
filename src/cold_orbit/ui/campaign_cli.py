"""The campaign in the terminal: fly the ship between stations, trade, take jobs, and
play each mission in the hot-seat interface. Type `help` at the prompt."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..campaign.actions import action_from_dict
from ..campaign.apply import CampaignError, apply, new_campaign
from ..campaign.config import CampaignConfig
from ..campaign.events import CampaignEvent
from ..campaign.missions import map_path, play_mission, withdraw
from ..campaign.state import CampaignState
from ..campaign.view import make_view, routes
from ..config import Config
from ..engine.maploader import load_map
from ..engine.mission import debrief
from .hotseat import HotSeat

HELP = """Commands (docked unless noted):
  status                      ship, crew, money and reputation
  map                         every station: distance, days and fuel at cruise and burn
  go STATION [burn]           fly there (cruise unless 'burn')
  jump GATE                   take an open jump gate from this station
  choose N                    pick choice N in an encounter (in flight)
  order MAN ORD [TARGET]      give engagement orders (close|hold|break, fire|lock|jam|brace|vent)
  yield                       yield in a ship engagement
  market | buy GOOD N | sell GOOD N
  fuel [N] | repair [N]       fill up (or buy N)
  heal CREW | hire CREW       medbay, or replace a dead crew member
  outfit CREW|locker KIT [N]  KIT: grenades, slow_grenades, decoys, charges, flashbangs,
                              item:<escape item>, weapon:<weapon>; 'locker' stows it on the ship
  equip CREW THING...         from the locker, any time (also before a waiting mission): e.g.
                              equip sco weapon:shotgun item:smoke grenades=2 decoys=0 (item:none drops it)
  loadout                     every crew member's weapon, item and kit, and the locker
  upgrade ID                  shipyard
  clinic                      augments on offer here, cash and financed prices
  chrome CREW AUGMENT [credit]  fit an augment (pay cash, or on the faction's credit)
  repay FACTION [N]           pay a faction loan early (all you can, or N)
  skip                        at a Free Port, walk away from the Compact debt and back pay (once)
  jobs                        offers here and contracts held
  take ID | launch ID [CREW,CREW,...]
  orbit BODY [burn]           enter local orbit around any surveyable world
  drift | skim [SEC] | probe [SEC]   orbital survey passes (in local orbit)
  skimfuel [SEC]              harvest volatile fuel (in local orbit)
  drop SLOT [flank]           launch skiff onto a pinpointed site
  probes [N] | charts | lead  buy probes, sell orbital charts, or buy a lead
  wait [DAYS]
  save FILE | quit
In a mission, typing quit withdraws: crew in the dock get away, the rest are left behind."""


def equip_action(crew: str, words: list[str]) -> dict[str, Any]:
    """`equip sco weapon:shotgun item:smoke grenades=2` as an Equip action (C10)."""
    a: dict[str, Any] = {"type": "Equip", "crew": crew}
    kit: dict[str, int] = {}
    for tok in words:
        if tok.startswith("weapon:"):
            a["weapon"] = tok[7:]
        elif tok.startswith("item:"):
            a["item"] = "" if tok[5:] in ("", "none") else tok[5:]
        elif "=" in tok:
            k, _, n = tok.partition("=")
            kit[k] = int(n)
        else:
            raise ValueError(f"equip: what is {tok!r}? Use weapon:ID, item:ID or KIT=N")
    if kit:
        a["kit"] = kit
    return a


class CampaignCLI:
    def __init__(
        self,
        cc: CampaignConfig,
        cfg: Config,
        seed: int = 0,
        crew: str = "human",
        replay_dir: str = "replays",
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
        colour: bool = True,
        load: str | None = None,
    ) -> None:
        self.cc, self.cfg, self.seed = cc, cfg, seed
        self.crew_player = crew
        self.replay_dir = replay_dir
        self.input, self.out = input_fn, output_fn
        self.colour = colour
        if load:
            self.state = CampaignState.from_dict(json.loads(Path(load).read_text()))
            evs: list[CampaignEvent] = []
        else:
            self.state, evs = new_campaign(cc, seed)
        self.say(evs)

    def say(self, evs: list[CampaignEvent]) -> None:
        for e in evs:
            if e.text:
                self.out(f"  day {e.day:>3}  {e.text}")

    def run(self) -> CampaignState:
        self.out(self.cc.arc_title.upper())
        self.status()
        while not self.state.outcome:
            if self.state.mission is not None:
                self.play()
                continue
            if self.state.battle is not None:
                self.battle()
            elif self.state.encounter is not None:
                self.encounter()
            try:
                line = self.input("campaign> ").strip()
            except (EOFError, KeyboardInterrupt):
                self.out("")
                break
            if not line:
                continue
            if line in ("quit", "exit"):
                break
            try:
                self.command(line.split())
            except CampaignError as e:
                self.out(f"  Not possible: {e}")
            except (ValueError, IndexError, KeyError) as e:
                self.out(f"  Did not understand that ({e}). Type help.")
        if self.state.outcome:
            self.out(f"\n{'CAMPAIGN WON' if self.state.outcome == 'campaign_win' else 'CAMPAIGN LOST'}: {self.state.outcome_reason}")
        return self.state

    def act(self, d: dict) -> None:
        self.state, evs = apply(self.state, action_from_dict(d), self.cc)
        self.say(evs)

    def command(self, w: list[str]) -> None:
        c = w[0].lower()

        def n(i: int, default: int | None = None) -> int | None:
            return int(w[i]) if len(w) > i else default

        if c == "help":
            self.out(HELP)
        elif c == "status":
            self.status()
        elif c == "map":
            self.routes()
        elif c == "go":
            self.act({"type": "Travel", "dest": self.station_id(w[1]), "throttle": "burn" if "burn" in w[2:] else "cruise"})
            self.status()
        elif c == "jump":
            self.act({"type": "Jump", "gate": w[1]})
            self.status()
        elif c == "orbit":
            self.act({"type": "Orbit", "body": self.body_id(w[1]), "throttle": "burn" if "burn" in w[2:] else "cruise"})
            self.status()
        elif c == "drift":
            self.act({"type": "Survey", "mode": "drift"})
            self.status()
        elif c in ("skim", "probe"):
            self.act({"type": "Survey", "mode": c, "sector": n(1)})
            self.status()
        elif c == "skimfuel":
            self.act({"type": "SkimFuel", "sector": n(1)})
            self.status()
        elif c == "drop":
            self.act({"type": "ExploreSite", "slot": n(1, 0), "entry": "flank" if "flank" in w[2:] else "main"})
            self.status()
        elif c == "probes":
            self.act({"type": "BuyProbe", "qty": n(1, 1)})
        elif c == "charts":
            self.act({"type": "SellCharts"})
        elif c == "lead":
            self.act({"type": "BuyLead"})
        elif c == "choose":
            self.act({"type": "Choose", "choice": int(w[1]) - 1})
        elif c in ("order", "o"):
            man = w[1].lower()
            ord_ = w[2].lower()
            tgt = w[3].lower() if len(w) > 3 else "hull"
            self.act({"type": "BattleOrder", "manoeuvre": man, "order": ord_, "target": tgt})
        elif c == "yield":
            self.act({"type": "Yield"})
        elif c == "market":
            self.market()
        elif c in ("buy", "sell"):
            self.act({"type": c.title(), "good": w[1], "qty": n(2, 1)})
        elif c == "fuel":
            self.act({"type": "Refuel", "amount": n(1)})
        elif c == "repair":
            self.act({"type": "Repair", "amount": n(1)})
        elif c in ("heal", "hire"):
            self.act({"type": c.title(), "crew": w[1]})
        elif c == "outfit":
            self.act({"type": "Outfit", "crew": None if w[1] == "locker" else w[1], "kit": w[2], "qty": n(3, 1)})
        elif c == "equip":
            self.act(equip_action(w[1], w[2:]))
        elif c == "loadout":
            self.loadout()
        elif c == "upgrade":
            self.act({"type": "Upgrade", "upgrade": w[1]})
        elif c == "clinic":
            self.clinic()
        elif c == "chrome":
            self.act({"type": "Augment", "crew": w[1], "augment": w[2], "finance": "credit" in w[3:]})
        elif c == "repay":
            self.act({"type": "Repay", "faction": w[1], "amount": n(2)})
        elif c == "skip":
            self.act({"type": "Skip"})
        elif c == "jobs":
            self.jobs()
        elif c == "take":
            self.act({"type": "Take", "contract": w[1]})
        elif c == "launch":
            crew = w[2].split(",") if len(w) > 2 else None
            self.act({"type": "Launch", "contract": w[1], "crew": crew})
        elif c == "wait":
            self.act({"type": "Wait", "days": n(1, 1)})
        elif c == "save":
            Path(w[1]).write_text(json.dumps(self.state.to_dict()))
            self.out(f"  Saved to {w[1]}.")
        else:
            self.out("  Unknown command. Type help.")

    def loadout(self) -> None:
        v = make_view(self.state, self.cc)
        weapons = self.cc.weapons
        for m in v["crew"]:
            if m["status"] == "dead":
                continue
            kit = ", ".join(f"{k}={n}" for k, n in m["kit"].items() if n) or "no kit"
            item = m["item"] or "no escape item"
            self.out(f"  {m['id']} {m['name']}: {weapons[m['weapon']]['name'].lower()}, {item}, {kit}")
        self.out("  Locker: " + (", ".join(f"{k} {n}" for k, n in v["locker"].items()) or "empty"))

    def station_id(self, tok: str) -> str:
        tok = tok.lower()
        for sid, st in self.cc.stations.items():
            if sid == tok or st.name.lower().startswith(tok):
                return sid
        raise ValueError(f"no station {tok!r}")

    def body_id(self, tok: str) -> str:
        tok = tok.lower()
        for bid, b in self.cc.bodies.items():
            if bid == tok or b.name.lower().startswith(tok):
                return bid
        raise ValueError(f"no body {tok!r}")

    # ----- displays -----------------------------------------------------------------------
    def status(self) -> None:
        v = make_view(self.state, self.cc)
        sh = v["ship"]
        if v["station"]:
            where = v["dock"]["name"]
        elif v.get("orbit"):
            orb = v["orbit"]
            where = f"orbiting {orb['name']} (watch {orb['watch'] + 1}/{orb['watches_per_day']}, sector {orb['sector']})"
        elif v.get("transit"):
            dest = v["transit"]["dest"]
            where = f"in flight to {self.cc.stations[dest].name}" if dest in self.cc.stations else "in orbital transit"
        else:
            where = "free space"
        self.out(
            f"Day {v['day']} · {where} · {v['credits']} cr · fuel {sh['fuel']}/{sh['fuel_max']} · hull {sh['hull']}/{sh['hull_max']}"
            f" · probes {sh.get('probes', 0)}/{sh.get('probe_max', 4)} · cargo {sh['cargo_used']}/{sh['cargo_max']} {sh['cargo'] or ''}"
        )

        def chrome(m: dict[str, Any]) -> str:
            tags = list(m.get("augments", ())) + (["sealed"] if m.get("sealed") else [])
            return f", {'+'.join(tags)}" if tags else ""

        self.out("Crew: " + " · ".join(f"{m['id']} {m['name']} ({m['role']}, {m['status']}{chrome(m)})" for m in v["crew"]))
        for f, ln in v.get("loans", {}).items():
            miss = f", {ln['missed']} missed" if ln["missed"] else ""
            self.out(f"Owed to the {self.cc.factions[f].short}: {ln['balance']} cr, {ln['instalment']} cr due day {ln['due_day']}{miss}")
        self.out("Reputation: " + " · ".join(f"{self.cc.factions[f].short} {r:+d}" for f, r in v["rep"].items()))
        if v.get("orbit"):
            orb = v["orbit"]
            self.out(f"Orbital hazard: {orb['hazard']} in sectors {orb['hazard_sectors']} (next: {orb['next_hazard_sectors']})")
            for t in orb["telemetry"]:
                self.out(
                    f"  signal: {'/'.join(t['signatures']).upper()} in sector(s) {t['sectors']} ({'isolated' if t['narrowed'] else 'blurred'})"
                )
            for st in orb["sites"]:
                flank = " [flank ready]" if st["flank_unlocked"] else ""
                self.out(f"  site {st['slot']} (sector {st['sector']}): {st['name']} — {st['title']} ({st['mode']}, {st['state']}{flank})")
            if orb["can_skim_fuel"]:
                self.out(f"  volatiles: +{orb['skim_yield']} fuel per skim")
        if v.get("leads"):
            self.out("Leads: " + " · ".join(f"{ld['body_name']} sec {ld['sector']} ({ld['title']})" for ld in v["leads"]))
        if v.get("charts"):
            self.out(f"Compiled charts ready to sell: {', '.join(v['charts'])} ({v.get('charts_value', 0)} cr)")
        if v["arc"]:
            a = v["arc"]
            where = f"the job is at {self.cc.stations[a['site']].name}" if a["held"] else f"offered at {a['offer_name']}"
            self.out(f"Story ({a['stage'] + 1}/{a['of']}): {a['title']}, {where}.")
        if v["station"]:
            self.out(f"Services: {', '.join(v['dock']['services']) or 'none'}")
            for g in v["dock"].get("gates", []):
                cost = f"{g['days']} d, {g['fuel']} fuel, {g['toll']} cr" if g["open"] else f"shut until {g['opens_with']} is won"
                self.out(f"Gate {g['id']}: {g['name']} to {g['dest_name']} ({cost})")

    def routes(self) -> None:
        rs = routes(self.state, self.cc)
        by: dict[str, dict] = {}
        for r in rs:
            by.setdefault(r["dest"], {})[r["throttle"]] = r
        for dest, t in sorted(by.items(), key=lambda kv: kv[1]["cruise"]["days"]):
            c, b = t["cruise"], t["burn"]
            st = self.cc.stations[dest]
            flag = " (refuses docking)" if c["refused"] else ""
            if c["affordable"] and not c["way_out"]:
                flag += " (one-way: no fuel or money to leave)"
            self.out(
                f"  {dest:<9} {st.name:<22} {c['au']:>5.2f} AU  cruise {c['days']:>3} d {c['fuel']:>3} fuel"
                f"  burn {b['days']:>3} d {b['fuel']:>3} fuel  risk {c['expected_encounters']:.1f}{flag}"
            )

    def market(self) -> None:
        d = make_view(self.state, self.cc).get("dock", {})
        for g, p in d.get("market", {}).items():
            self.out(f"  {g:<9} buy {p['buy']:>4}  sell {p['sell']:>4}")
        if "fuel_price" in d:
            self.out(f"  fuel {d['fuel_price']} cr a unit (fill up {d['fill_cost']} cr)")

    def clinic(self) -> None:
        d = make_view(self.state, self.cc).get("dock", {})
        if "clinic" not in d:
            self.out("  No clinic here.")
            return
        for a in d["clinic"]:
            credit = a["finance_blocked"] or f"or {a['finance']} cr on credit"
            self.out(f"  {a['id']:<15} {a['name']:<20} {a['price']:>5} cr  {credit}. {a['text']}")

    def jobs(self) -> None:
        v = make_view(self.state, self.cc)
        for c in v.get("dock", {}).get("offers", []):
            self.out(f"  offer {c['id']}: {c['title']}, {c['pay']} cr, by day {c['deadline']}. {c['brief']}")
        for c in v["jobs"]:
            self.out(f"  held  {c['id']}: {c['title']}, {c['pay']} cr, by day {c['deadline']} (at {c['site_name']})")

    def encounter(self) -> None:
        e = make_view(self.state, self.cc)["encounter"]
        self.out(f"\n== {e['title']} ==\n{e['text']}")
        for i, c in enumerate(e["choices"], 1):
            extra = f" ({c['chance']:.0%})" if c["chance"] is not None else ""
            extra += f" [{c['blocked']}]" if c["blocked"] else ""
            self.out(f"  {i}. {c['label']}{extra}")

    def battle(self) -> None:
        b = make_view(self.state, self.cc)["battle"]
        if b is None:
            return
        band = b["bands"][b["range"]] if b["range"] < len(b["bands"]) else "Clear"
        e = b["enemy"]
        self.out(f"\n== Engagement: {b['name']} (round {b['round'] + 1}/{b['max_rounds']}, range {band}) ==")
        tags: list[str] = []
        if b["locked"]:
            tags.append("LOCK")
        if b["scram"]:
            tags.append("SCRAM")
        for k, r in b["disrupt"].items():
            tags.append(f"{k} -{b['disrupt_penalty']} ({r}r)")
        e_tags: list[str] = []
        if e["locked"]:
            e_tags.append("LOCK")
        if e["scram"]:
            e_tags.append("SCRAM")
        for k, r in e.get("disrupt", {}).items():
            e_tags.append(f"{k} -{b['disrupt_penalty']} ({r}r)")
        p_extra = f" [{', '.join(tags)}]" if tags else ""
        e_extra = f" [{', '.join(e_tags)}]" if e_tags else ""
        e_heat = f"{e['heat']}/{e['heat_max']}" if e["heat"] is not None else e["heat_band"]
        self.out(f"  You: hull {b['hull']}/{b['hull_max']} · heat {b['heat']}/{b['heat_max']} · fuel {b['fuel']}{p_extra}")
        self.out(f"  Enemy: hull {e['hull']}/{e['hull_max']} · heat {e_heat} · helm {b['their_helm']}{e_extra}")
        self.out("  Commands: order (close|hold|break) (fire|lock|jam|brace|vent) [hull|drives|weapons|radiators] | yield")

    # ----- missions -------------------------------------------------------------------------
    def play(self) -> None:
        m = self.state.mission
        assert m is not None
        self.out(f"\n== Mission: {m.title} ({m.map}, guards {m.guards}) ==")
        if self.crew_player == "human":
            hs = HotSeat(
                load_map(map_path(m.map)),
                self.cfg,
                crew="human",
                guard=m.guards,
                seed=m.seed,
                replay_dir=self.replay_dir,
                colour=self.colour,
                input_fn=self.input,
                output_fn=self.out,
                crew_start=list(m.crew),
            )
            state, _rec, _path = hs.run()
            res = (withdraw(state) if state.outcome is None else debrief(state)).to_dict()
        else:
            res, _ = play_mission(m, self.cfg, self.crew_player)
            self.out(f"  {res['outcome']}: {res['reason']}")
        self.act({"type": "Debrief", "result": res})
