"""Campaign bots. Like the tactical bots they see only the player's view, and they
take a seed and use their own `random.Random`.

Styles:
  mercenary   takes every contract it can reach and fights when it can
  trader      also trades goods between stations and avoids fights
  cautious    takes the arc only, never boards, keeps a big reserve
  prospector  surveys moons and leads, skims volatiles, sells charts and delves
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from typing import Any, ClassVar

# The bot reads the JSON-shaped view the player sees: plain dicts and lists.
JSON = dict[str, Any]
Point = Sequence[float]

STYLES = ("mercenary", "trader", "cautious", "prospector")


# Bot policy for ship engagements (issue 93). These are tuning weights for what a bot
# does, not rules. Appetite is a flat taste for a fight; the rest weigh how the enemy
# profile on the choice compares with the bot's own ship.
ENGAGE_APPETITE = {"mercenary": 0.55, "trader": 0.2, "cautious": -0.15, "prospector": 0.3}
ENGAGE_HULL_WEIGHT = 0.35  # per unit of (own hull share / enemy hull) above or below parity
ENGAGE_HELM_WEIGHT = 0.12  # per helm point ahead of the enemy
ENGAGE_GUNS_WEIGHT = 0.12  # per guns point ahead of the enemy
ENGAGE_KITE_PENALTY = 0.2  # enemy wants Medium or Long range and our helm does not beat theirs
ENGAGE_FUEL_MIN = 4  # below this fuel a bot cannot afford the burns of a fight
ENGAGE_FUEL_PENALTY = 0.5
ENGAGE_HULL_FLOOR = 0.4  # below this share of hull a bot will not start a fight
ENGAGE_HULL_FLOOR_PENALTY = 0.6
ENGAGE_NOISE = 0.05
GATE_MARGIN_DAYS = 5  # G2: a gate route must save this many days over the cruise
HOP_GAIN = 0.75  # a fuel stop is worth a hop if it is this share of our distance to the goal, or less


class CampaignBot:
    def __init__(self, seed: int, info: dict[str, Any], style: str = "mercenary") -> None:
        if style not in STYLES:
            raise ValueError(f"unknown campaign bot style {style!r}; choose from {STYLES}")
        self.rng = random.Random(seed)
        self.info = info
        self.style = style
        self.name = f"bot:{style}"
        self.reserve = 600 if style == "cautious" else 300

    # The bot returns one action dict per call, or None if it has nothing to do.
    def act(self, v: dict[str, Any], routes: list[dict[str, Any]]) -> dict[str, Any]:
        if v["encounter"]:
            return {"type": "Choose", "choice": self.choose(v)}
        if v.get("battle"):
            return self.fight(v)
        if v.get("orbit"):
            return self._act_orbit(v, routes)
        d = v["dock"]
        here = v["station"]
        svc = set(d["services"])
        crew = v["crew"]
        fit = [m for m in crew if m["status"] == "ok"]
        credits = v["credits"]
        # U11: at a Free Port, skip out on a creditor debt past the cash limit.
        skip = d.get("skip")
        if skip and not skip["blocked"] and skip["owed"] >= self.info["loan"]["debt_limit"]:
            return {"type": "Skip"}
        # Sell any compiled orbital charts right away.
        if v.get("charts") and not d.get("refused"):
            return {"type": "SellCharts"}
        # Patch up first.
        for m in crew:
            if m["status"] == "wounded" and "medbay" in svc and credits >= d["medbay_price"] + self.reserve:
                return {"type": "Heal", "crew": m["id"]}
            if m["status"] == "dead" and "hire" in svc and credits >= d["hire_price"] + self.reserve:
                return {"type": "Hire", "crew": m["id"]}
        ship = v["ship"]
        if "repair" in svc and ship["hull"] < 0.7 * ship["hull_max"] and credits >= d["repair_price"] * 10 + self.reserve // 2:
            return {"type": "Repair", "amount": None}
        # Work: go in with a fit team, leaving the wounded aboard if three are fit.
        launch = sorted(d["launchable"], key=lambda c: not c.startswith("arc"))
        living = [m for m in crew if m["status"] != "dead"]
        if launch and len(fit) >= 3:
            return {"type": "Launch", "contract": launch[0], "crew": [m["id"] for m in fit]}
        if launch and len(living) >= 3 and len(fit) >= 2 and self.style == "mercenary":
            return {"type": "Launch", "contract": launch[0]}
        for o in d["offers"]:
            if len(v["jobs"]) >= 3:
                break
            if o["arc"] or (self._works(v) and self._reachable(v, routes, o)):
                return {"type": "Take", "contract": o["id"]}
        if self.style == "trader" and "market" in svc:
            a = self.trade(v, d)
            if a:
                return a
        if self.style == "prospector":
            a = self._prep_prospector(v, d, svc)
            if a:
                return a
        a = self.outfit(v, d, svc)
        if a:
            return a
        a = self.chrome(v, d, svc)
        if a:
            return a
        if "fuel" in svc and ship["fuel"] < ship["fuel_max"] and d.get("fill_cost", 0) > 0 and credits > 0:
            return {"type": "Refuel", "amount": None}
        if launch and any(m["status"] == "wounded" for m in crew):
            return {"type": "Wait", "days": 5}
        if len(living) < 4 and credits >= self.info.get("hire_price", 400) + self.reserve:
            hire = self._hire_stop(v, routes)
            if hire:
                return hire
        if launch and living:
            return {"type": "Launch", "contract": launch[0]}
        if self.style == "prospector" and len(fit) >= 3 and ship["fuel"] >= 30:
            orb_act = self._prospector_target(v, routes)
            if orb_act:
                return orb_act
        a = self._cover(v, d, svc, routes)
        if a:
            return a
        return self.travel(v, routes, here)

    def _works(self, v: JSON) -> bool:
        """Takes ordinary contracts: every style but the cautious, which works only when
        short of its reserve (to pay for fuel or a gate toll on the way to the arc)."""
        return self.style != "cautious" or v["credits"] < self.reserve

    def _goals(self, v: JSON) -> list[str]:
        goals = [j["site"] for j in sorted(v["jobs"], key=lambda j: (not j["arc"], j["deadline"]))]
        if v["arc"] and not v["arc"]["held"]:
            goals.append(v["arc"]["offer"])
        return goals

    def _cover(self, v: JSON, d: JSON, svc: set[str], routes: list[JSON]) -> dict[str, Any] | None:
        """R3, R6: fit an upgrade that eases a strain on the way to the next goal."""
        if "shipyard" not in svc:
            return None
        strains = self.info.get("strains", {})
        goals = set(self._goals(v))
        need = {strains[x]["trait"] for r in routes if r["dest"] in goals and r["throttle"] == "cruise" for x in r.get("strains", [])}
        for u in sorted(d.get("upgrades", []), key=lambda u: u["cost"]):
            if u["owned"] or u.get("locked") or not set(u.get("traits", {})) & need:
                continue
            if v["credits"] >= u["cost"] + self.reserve:
                return {"type": "Upgrade", "upgrade": u["id"]}
        return None

    def _safe(self, r: JSON, v: JSON, one_way_ok: bool = False) -> bool:
        """R5, M8: a leg the bot will fly: not fatal, leaving a margin of hull, and not one-way.
        `one_way_ok` skips the last test, for an offer whose pay the preview cannot count yet."""
        if r.get("strain_fatal") or r.get("strain_hull", 0) > v["ship"]["hull"] - 20:
            return False
        return one_way_ok or r.get("way_out", True)

    def _prep_prospector(self, v: JSON, d: JSON, svc: set[str]) -> dict[str, Any] | None:
        ship = v["ship"]
        if "shipyard" in svc:
            for u in d.get("upgrades", []):
                if u["id"] in ("scoop", "shielding", "array") and not u["owned"] and v["credits"] >= u["cost"] + self.reserve:
                    return {"type": "Upgrade", "upgrade": u["id"]}
        if "outfitter" in svc and ship.get("probes", 0) < 2 and v["credits"] >= d.get("probe_price", 80) + 500:
            return {"type": "BuyProbe", "qty": 1}
        if ("contracts" in svc or "market" in svc) and len(v.get("leads", [])) < 1 and v["credits"] >= d.get("rumour_price", 120) + 500:
            return {"type": "BuyLead"}
        return None

    def _prospector_target(self, v: JSON, routes: list[JSON]) -> dict[str, Any] | None:
        # Visit an active lead body if we have not yet visited too many orbits, else survey our current body.
        leads = v.get("leads", [])
        if leads:
            ld = leads[0]
            # Rough fuel check from current position to lead body.
            pos = v["position"]
            bpos = next((b["pos"] for b in v["bodies"] if b["id"] == ld["body"]), None)
            if bpos is not None and self._dist(pos, bpos) * 5.5 + 15 <= v["ship"]["fuel"] and not self._harsh(v, bpos):
                return {"type": "Orbit", "body": ld["body"], "throttle": "cruise"}
        here_body = self.info["stations"][v["station"]]["body"]
        if here_body not in v.get("charts", []) and self.rng.random() < 0.35:
            return {"type": "Orbit", "body": here_body, "throttle": "cruise"}
        return None

    def _harsh(self, v: JSON, pos: Point) -> bool:
        """R1 to R3: would a stay at `pos` cost uncovered hull every day?"""
        cover = v["ship"].get("strain_cover", {})
        r = self._dist(pos, (0.0, 0.0))
        bodies = {b["id"]: b["pos"] for b in v.get("bodies", [])}
        for sid, st in self.info.get("strains", {}).items():
            if st["hull_per_day"] * cover.get(sid, 1.0) <= 0:
                continue
            if st["inside_au"] is not None and r >= st["inside_au"]:
                continue
            if st["outside_au"] is not None and r < st["outside_au"]:
                continue
            if st["near_body"] is not None and self._dist(pos, bodies.get(st["near_body"], (1e9, 1e9))) > st["radius_au"]:
                continue
            return True
        return False

    def _act_orbit(self, v: JSON, routes: list[JSON]) -> dict[str, Any]:
        orb = v["orbit"]
        ship = v["ship"]
        if self._harsh(v, v["position"]) and ship["hull"] < 0.6 * ship["hull_max"]:
            ok = [r for r in routes if r["affordable"] and not r["refused"] and r["throttle"] == "cruise"]
            ok = [r for r in ok if self._safe(r, v)] or ok
            if ok:
                return {"type": "Travel", "dest": min(ok, key=lambda r: r["strain_hull"] or r["days"])["dest"], "throttle": "cruise"}
        fit = [m for m in v["crew"] if m["status"] == "ok"]
        haz = set(orb["hazard_sectors"])
        safe_secs = [i for i in range(orb["sectors"]) if i not in haz]
        # Top up fuel when skimming is available and safe.
        if orb["can_skim_fuel"] and ship["fuel"] < 0.65 * ship["fuel_max"] and safe_secs:
            return {"type": "SkimFuel", "sector": safe_secs[0]}
        # Explore any pinpointed site.
        for st in orb["sites"]:
            if st["state"] != "pinpointed":
                continue
            if ship["fuel"] >= 6 and (st["mode"] == "delve" or len(fit) >= 3):
                entry = "flank" if st["flank_unlocked"] else "main"
                return {"type": "ExploreSite", "slot": st["slot"], "entry": entry, "crew": [m["id"] for m in fit]}
        # Pinpoint narrowed signatures (preferring probes or hazard-free skims).
        for t in orb["telemetry"]:
            if t["narrowed"]:
                sec = t["sectors"][0]
                if ship.get("probes", 0) > 0:
                    return {"type": "Survey", "mode": "probe", "sector": sec}
                if sec not in haz and ship["fuel"] >= 10:
                    return {"type": "Survey", "mode": "skim", "sector": sec}
        # Drift to narrow hidden signals or rotate the hazard arc (cap at 5 drifts).
        if orb["telemetry"] and ship["fuel"] >= 10 and orb["watch"] < 3:
            return {"type": "Survey", "mode": "drift"}
        # Leave orbit for the nearest affordable station.
        ok = [r for r in routes if r["affordable"] and not r["refused"] and r["throttle"] == "cruise"]
        ok = [r for r in ok if self._safe(r, v)] or ok
        if ok:
            dest = min(ok, key=lambda r: r["days"])
            return {"type": "Travel", "dest": dest["dest"], "throttle": "cruise"}
        return {"type": "Survey", "mode": "drift"}

    def _hire_stop(self, v: JSON, routes: list[JSON]) -> dict[str, Any] | None:
        stops = [
            r
            for r in routes
            if r["throttle"] == "cruise"
            and r["affordable"]
            and not r["refused"]
            and self._safe(r, v)
            and "hire" in self.info["stations"][r["dest"]]["services"]
        ]
        if not stops:
            return None
        r = min(stops, key=lambda r: r["days"])
        return {"type": "Travel", "dest": r["dest"], "throttle": "cruise"}

    def _reachable(self, v: JSON, routes: list[JSON], o: JSON) -> bool:
        r = [x for x in routes if x["dest"] == o["site"] and x["affordable"] and not x["refused"] and self._safe(x, v, one_way_ok=True)]
        return any(x["arrive"] <= o["deadline"] for x in r) or (o["site"] == v["station"])

    def _engage_score(self, v: JSON, en: JSON) -> float:
        """Score a choice that starts a ship engagement from the visible enemy profile and our ship."""
        ship = v["ship"]
        mine = ship.get("ratings") or {}
        hull_share = ship["hull"] / max(1, ship["hull_max"])
        edge = ENGAGE_HULL_WEIGHT * max(-1.0, min(1.0, ship["hull"] / max(1, en["hull"]) - 1.0))
        edge += ENGAGE_HELM_WEIGHT * (mine.get("helm", 0) - en["helm"])
        edge += ENGAGE_GUNS_WEIGHT * (mine.get("guns", 0) - en["guns"])
        if en["preferred"][0] >= 2 and mine.get("helm", 0) <= en["helm"]:
            edge -= ENGAGE_KITE_PENALTY
        if ship["fuel"] < ENGAGE_FUEL_MIN:
            edge -= ENGAGE_FUEL_PENALTY
        if hull_share < ENGAGE_HULL_FLOOR:
            edge -= ENGAGE_HULL_FLOOR_PENALTY
        return float(ENGAGE_APPETITE[self.style] + edge)

    def choose(self, v: JSON) -> int:
        e = v["encounter"]
        fit = sum(1 for m in v["crew"] if m["status"] == "ok")
        best, best_score = 0, -1e9
        for i, c in enumerate(e["choices"]):
            if c["blocked"]:
                continue
            if c.get("engagement"):
                score = self._engage_score(v, c["engagement"])
            elif c["boards"]:
                score = {"mercenary": 0.7, "trader": 0.2, "cautious": -1.0, "prospector": 0.4}[self.style] if fit >= 3 else -2.0
            elif c["chance"] is not None:
                score = c["chance"] - (0.3 if self.style == "cautious" else 0.0)
            else:
                score = 0.5 if self.style != "mercenary" else 0.4
            score += self.rng.random() * ENGAGE_NOISE
            if score > best_score:
                best, best_score = i, score
        return best

    def fight(self, v: JSON) -> dict[str, Any]:
        """B3: one round of an engagement. Mercenaries close to board with a fit team;
        other crews manage range, acquire locks when shots are long, and jam enemy locks."""
        b = v["battle"]
        if b["scram"]:
            return {"type": "BattleOrder", "manoeuvre": "hold", "order": "vent", "target": "hull"}
        fit = sum(1 for m in v["crew"] if m["status"] == "ok")
        hull = b["hull"] / max(1, b["hull_max"])
        enemy_view = b["enemy"]
        enemy = enemy_view["hull"] / max(1, enemy_view["hull_max"])
        if self.style == "cautious" and hull < 0.3:
            return {"type": "Yield"}
        if hull < 0.45 and enemy > 0.3:
            man = "break"
        elif self.style == "mercenary" and fit >= 3:
            man = "close"
        elif b["range"] < 2:
            man = "break" if (hull < 0.65 or fit < 3 or self.style == "cautious") else "hold"
        elif b["range"] > 2:
            man = "close" if (self.style != "cautious" or hull >= 0.55) else "hold"
        else:
            man = "hold"
        if self.rng.random() < 0.12:
            man = self.rng.choice(["close", "hold", "break"])
        c = b["heat_costs"]
        if v["ship"]["fuel"] < c["burn_fuel"]:
            man = "hold"
        shift = {"close": -1, "hold": 0, "break": 1}[man]
        next_range = max(0, b["range"] + shift)
        n_bands = len(b["bands"])
        heat = b["heat"] + (c["burn"] if man != "hold" else 0)
        target = "hull"
        if heat + c["fire"] - c["passive"] > b["heat_max"]:
            if enemy_view.get("locked") and heat + c["jam"] - c["passive"] <= b["heat_max"]:
                order = "jam"
            elif b["heat"] >= c["vent"] or heat + c["lock"] - c["passive"] > b["heat_max"]:
                man = "hold"
                order = "vent"
            else:
                order = "brace"
        elif enemy_view.get("locked") and not enemy_view["scram"] and not b["locked"] and self.rng.random() < 0.75:
            order = "jam"
        elif (
            0 < next_range < n_bands
            and not b["locked"]
            and not enemy_view["scram"]
            and enemy_view["hull"] > b["damage"][next_range]
            and (b["your_hit"][next_range] < 0.58 or self.rng.random() < 0.25)
        ):
            order = "lock"
        elif enemy_view["scram"] or self.rng.random() < 0.8:
            order = "fire"
            if 0 < next_range < n_bands:
                lock_hit = b["lock_hit"] if b["locked"] else 0.0
                lock_dmg = b["lock_damage"] if b["locked"] else 0
                raw_dmg = b["damage"][next_range] + lock_dmg
                hit_p = b["your_hit"][next_range] + lock_hit
                e_heat = enemy_view.get("heat")
                e_dis = enemy_view.get("disrupt", {})
                e_sta = enemy_view.get("stations", {})
                if enemy_view["hull"] > raw_dmg and hit_p >= 0.55:
                    if e_heat is not None and e_heat >= b["heat_max"] - 2 and not enemy_view["scram"]:
                        target = "radiators"
                    elif not e_dis.get("weapons") and e_sta.get("guns", 0) > 0 and hull < 0.7 and self.rng.random() < 0.45:
                        target = "weapons"
                    elif not e_dis.get("drives") and e_sta.get("helm", 0) > 0 and b["range"] >= 2 and self.rng.random() < 0.35:
                        target = "drives"
        else:
            order = self.rng.choice(["jam", "brace"])
        return {"type": "BattleOrder", "manoeuvre": man, "order": order, "target": target}

    def trade(self, v: JSON, d: JSON) -> dict[str, Any] | None:
        goods = self.info["goods"]
        ship = v["ship"]
        for g, n in sorted(v["ship"]["cargo"].items()):
            p = d["market"].get(g)
            if p and p["sell"] >= goods[g]["price"] * 1.1:
                return {"type": "Sell", "good": g, "qty": n}
        space = ship["cargo_max"] - ship["cargo_used"]
        if space <= 0:
            return None
        cheap = sorted(
            ((p["buy"] / goods[g]["price"], g, p["buy"]) for g, p in d["market"].items() if p["buy"] <= goods[g]["price"] * 0.75),
        )
        if cheap:
            _, g, price = cheap[0]
            n = min(space, (v["credits"] - self.reserve * 2) // price)
            if n > 0:
                return {"type": "Buy", "good": g, "qty": int(n)}
        return None

    def outfit(self, v: JSON, d: JSON, svc: set[str]) -> dict[str, Any] | None:
        if "outfitter" not in svc or self.style == "cautious" or v["credits"] < 1500:
            return None
        size, cap = self.info["kit_size"], self.info["kit_capacity"]
        for m in v["crew"]:
            if m["status"] == "dead":
                continue
            if m["item"] is None and v["credits"] >= d["item_price"] + 1200:
                return {"type": "Outfit", "crew": m["id"], "kit": "item:medical_foam", "qty": 1}
            load = sum(size.get(k, 1) * n for k, n in m["kit"].items())
            for k in ("grenades", "charges"):
                # Restock what the role started with (E1 lets anyone carry anything; bots keep to role kit).
                if self.info["role_kit"][m["role"]].get(k) and m["kit"][k] < 1 and load + size.get(k, 1) <= cap:
                    return {"type": "Outfit", "crew": m["id"], "kit": k, "qty": 1}
        return None

    # U5, U6: the chrome each role wants first. Bots never plan the extra reflex square
    # (U4), so they do not buy wired reflexes.
    CHROME: ClassVar[dict[str, tuple[str, ...]]] = {
        "engineer": ("air_tank", "mag_boots"),
        "scout": ("optic_link",),
        "gunner": ("mag_boots",),
        "leader": ("mag_boots",),
    }
    DEBT_LIMIT = 1500  # the mercenary finances while it owes less than this

    def chrome(self, v: JSON, d: JSON, svc: set[str]) -> dict[str, Any] | None:
        """Mercenaries finance chrome; traders pay cash with a margin; the cautious buy none."""
        if "clinic" not in svc or self.style == "cautious":
            return None
        offer = {a["id"]: a for a in d["clinic"]}
        for m in v["crew"]:
            if m["status"] == "dead" or len(m["augments"]) >= self.info["augment_slots"]:
                continue
            for aug in self.CHROME.get(m["role"], ()):
                a = offer.get(aug)
                if a is None or aug in m["augments"]:
                    continue
                if self.style == "mercenary" and not a["finance_blocked"] and v["debt"] + a["finance"] <= self.DEBT_LIMIT:
                    return {"type": "Augment", "crew": m["id"], "augment": aug, "finance": True}
                if self.style == "trader" and v["credits"] >= a["price"] + 1500:
                    return {"type": "Augment", "crew": m["id"], "augment": aug}
        return None

    def travel(self, v: JSON, routes: list[JSON], here: str) -> dict[str, Any]:
        ok = [r for r in routes if r["affordable"] and not r["refused"] and self._safe(r, v)]
        goals: list[str] = self._goals(v)
        if self.style == "trader":
            goals.extend(self._trade_goal(v, routes))
        for g in goals:
            if g == here:
                continue
            via = self._gate_route(v, routes, here, g, ok)
            if via:
                return via
            opts = [r for r in ok if r["dest"] == g]
            if opts:
                job = next((j for j in v["jobs"] if j["site"] == g), None)
                cruise = next((r for r in opts if r["throttle"] == "cruise"), None)
                if cruise and (job is None or cruise["arrive"] <= job["deadline"]):
                    return {"type": "Travel", "dest": g, "throttle": "cruise"}
                return {"type": "Travel", "dest": opts[-1]["dest"], "throttle": opts[-1]["throttle"]}
            # No safe course straight there (short of fuel, or it would be one-way):
            # hop to the fuel stop nearest the goal, if that brings the ship closer.
            goal = self._pos(v, routes, g)
            stops = [r for r in ok if r["throttle"] == "cruise" and "fuel" in self.info["stations"][r["dest"]]["services"]]
            stops = [r for r in stops if self._dist(r["to"], goal) <= HOP_GAIN * self._dist(v["position"], goal)]
            if stops:
                hop = min(stops, key=lambda r: self._dist(r["to"], goal))
                return {"type": "Travel", "dest": hop["dest"], "throttle": "cruise"}
        if self._works(v):
            stops = [r for r in ok if r["throttle"] == "cruise" and "contracts" in self.info["stations"][r["dest"]]["services"]]
            if stops:
                r = self.rng.choice(sorted(stops, key=lambda r: r["days"])[:3])
                return {"type": "Travel", "dest": r["dest"], "throttle": "cruise"}
        return {"type": "Wait", "days": 5}

    def _gate_route(self, v: JSON, routes: list[JSON], here: str, g: str, ok: list[JSON]) -> dict[str, Any] | None:
        """G2: take an open gate, or fly to one, when that beats the cruise to `g` by a margin."""
        gates = self.info.get("gates", {})
        if not v.get("gates_open"):
            return None
        cruise = {r["dest"]: r for r in routes if r["throttle"] == "cruise"}
        if g not in cruise:
            return None
        speed = v["ship"]["speed"]["cruise"]
        # A direct cruise that is unsafe or one-way does not count: any gate route beats it.
        direct = cruise[g]["days"] if self._safe(cruise[g], v) and cruise[g]["affordable"] else 10**9
        best = None
        for gid in v["gates_open"]:
            a, b = gates[gid]["ends"]
            for x, y in ((a, b), (b, a)):
                if y == here or (x != here and x not in cruise):
                    continue
                to_x = 0 if x == here else cruise[x]["days"]
                on = 0 if y == g else self._dist(cruise[y]["to"], cruise[g]["to"]) / speed
                cost = to_x + gates[gid]["days"] + on
                if cost + GATE_MARGIN_DAYS < direct and (best is None or cost < best[0]):
                    best = (cost, gid, x)
        if best is None:
            return None
        _, gid, x = best
        if x == here:
            mine = next((d for d in v["dock"].get("gates", []) if d["id"] == gid), None)
            return {"type": "Jump", "gate": gid} if mine and mine["blocked"] is None else None
        if any(r["dest"] == x and r["throttle"] == "cruise" for r in ok):
            return {"type": "Travel", "dest": x, "throttle": "cruise"}
        return None

    def _trade_goal(self, v: JSON, routes: list[JSON]) -> list[str]:
        cargo = v["ship"]["cargo"]
        if not cargo:
            return []
        stations = self.info["stations"]
        best = sorted(
            (-sum(stations[r["dest"]]["goods"].get(g, 0) * n for g, n in cargo.items()), r["dest"])
            for r in routes
            if r["throttle"] == "cruise" and r["days"] <= 40 and "market" in stations[r["dest"]]["services"]
        )
        return [best[0][1]] if best else []

    @staticmethod
    def _dist(a: Point, b: Point) -> float:
        return float(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5)

    @staticmethod
    def _pos(v: JSON, routes: list[JSON], dest: str) -> Point:
        for r in routes:
            if r["dest"] == dest:
                to: Point = r["to"]
                return to
        return [0.0, 0.0]
