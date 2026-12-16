"""Chrome and debt (rules U5 to U11): clinics fit augments, bought outright or on credit
from the station's faction, and the lender collects instalments wherever the ship is.
Cash debt past `debt_limit` passes to the creditor faction as a loan (U10), and a crew
can skip out on that creditor at a Free Port (U11).

What an augment does in a mission is tactical rule U1 to U4 (`engine/`); here it is
only a name on a crew member, a price and a loan.
"""

from __future__ import annotations

import math

from . import economy as eco
from .actions import Augment, Repay, Skip
from .config import CampaignConfig
from .context import Ctx, member, rep
from .events import CK
from .state import CampaignState, Financed, Loan


def augment_price(s: CampaignState, cc: CampaignConfig, station: str, augment: str) -> int:
    """U5: the cash price, which moves with reputation (F4)."""
    return eco.scaled(s, cc, station, cc.rules.augments[augment].price)


def finance_amount(s: CampaignState, cc: CampaignConfig, station: str, augment: str) -> int:
    """U6: what financing adds to the debt: the price plus `loan_fee`."""
    return math.ceil(augment_price(s, cc, station, augment) * (1.0 + cc.rules.loan_fee) - 1e-9)


def finance_blocked(s: CampaignState, cc: CampaignConfig, station: str, augment: str) -> str | None:
    """U6: why this station's faction will not finance the augment, or None."""
    r = cc.rules
    fac = cc.stations[station].faction
    if fac is None:
        return "Nobody here lends"
    if s.rep.get(fac, 0) < r.loan_rep:
        return f"The {cc.factions[fac].short} will not lend below reputation {r.loan_rep}"
    owed = s.loans[fac].balance if fac in s.loans else 0
    if owed + finance_amount(s, cc, station, augment) > r.loan_cap:
        return f"The {cc.factions[fac].short} will not lend beyond {r.loan_cap} cr"
    return None


def check_augment(s: CampaignState, a: Augment, cc: CampaignConfig) -> list[str]:
    st = cc.stations[s.here]
    if a.augment not in cc.rules.augments:
        return [f"unknown augment {a.augment!r}"]
    if a.augment not in st.augments:
        return [f"{st.name} does not fit that"]
    m = member(s, a.crew)
    if m is None or m.status == "dead":
        return ["no such crew member"]
    if a.augment in m.augments:
        return [f"{m.name} already has one"]
    if len(m.augments) >= cc.rules.augment_slots:
        return [f"{m.name} has no room for more chrome ({cc.rules.augment_slots} at most)"]
    if a.finance:
        why = finance_blocked(s, cc, s.here, a.augment)
        return [why] if why else []
    if augment_price(s, cc, s.here, a.augment) > s.credits:
        return ["not enough credits"]
    return []


def check_repay(s: CampaignState, a: Repay, cc: CampaignConfig) -> list[str]:
    loan = s.loans.get(a.faction)
    if loan is None or loan.balance <= 0:
        return ["nothing owed to them"]
    if a.amount is not None and a.amount <= 0:
        return ["repay at least 1 cr"]
    if repay_amount(s, a) <= 0:
        return ["not enough credits"]
    return []


def repay_amount(s: CampaignState, a: Repay) -> int:
    loan = s.loans[a.faction]
    want = loan.balance if a.amount is None else min(a.amount, loan.balance)
    return min(want, max(0, s.credits))


def apply_augment(ctx: Ctx, a: Augment) -> None:
    """U5, U6: fit the augment; on credit, the debt goes to the station's faction."""
    s, cc = ctx.s, ctx.cc
    here = s.here
    m = s.member(a.crew)
    spec = cc.rules.augments[a.augment]
    m.augments.append(a.augment)
    if not a.finance:
        cost = augment_price(s, cc, here, a.augment)
        s.credits -= cost
        ctx.stat("spent:augment", cost)
        ctx.emit(CK.AUGMENTED, f"{m.name} is fitted with {spec.name} for {cost} cr.", crew=m.id, augment=a.augment, cost=cost)
        return
    fac = cc.stations[here].faction
    assert fac is not None, "only a faction station can finance"
    owed = finance_amount(s, cc, here, a.augment)
    loan = s.loans.get(fac)
    if loan is None or loan.balance <= 0:
        loan = s.loans[fac] = Loan(0, s.day + cc.rules.loan_days)
    loan.balance += owed
    loan.financed.append(Financed(m.id, a.augment, augment_price(s, cc, here, a.augment)))
    ctx.stat("financed:augment", owed)
    ctx.emit(
        CK.AUGMENTED,
        f"{m.name} is fitted with {spec.name} on {cc.factions[fac].short} credit: {owed} cr owed.",
        crew=m.id,
        augment=a.augment,
        financed=owed,
        faction=fac,
    )


def apply_repay(ctx: Ctx, a: Repay) -> None:
    s = ctx.s
    n = repay_amount(s, a)
    loan = s.loans[a.faction]
    loan.balance -= n
    s.credits -= n
    ctx.stat("spent:loan", n)
    short = ctx.cc.factions[a.faction].short
    left = f"{loan.balance} cr still owed." if loan.balance > 0 else "Paid off."
    ctx.emit(CK.REPAID, f"Paid the {short} {n} cr. {left}", faction=a.faction, amount=n, balance=loan.balance)
    if loan.balance <= 0:
        del s.loans[a.faction]


def take_over_debt(ctx: Ctx, cause: int | None) -> None:
    """M8, U10: the creditor clears the cash debt and adds it, plus `debt_fee`, to what
    the crew owe it. The loan follows U7 to U9 like any other, beyond `loan_cap`."""
    s, cc = ctx.s, ctx.cc
    r = cc.rules
    fac = r.debt_creditor
    assert fac is not None, "no debt creditor"
    cash = -s.credits
    owed = math.ceil(cash * (1.0 + r.debt_fee) - 1e-9)
    s.credits = 0
    loan = s.loans.get(fac)
    if loan is None or loan.balance <= 0:
        loan = s.loans[fac] = Loan(0, s.day + r.loan_days)
    loan.balance += owed
    ctx.stat("debt_taken_over", owed)
    ctx.emit(
        CK.DEBT_TAKEN_OVER,
        f"The {cc.factions[fac].short} cleared {cash} cr of debts and added {owed} cr to your credit line: {loan.balance} cr owed.",
        caused_by=cause,
        faction=fac,
        cleared=cash,
        amount=owed,
        balance=loan.balance,
    )


def skip_blocked(s: CampaignState, cc: CampaignConfig) -> str | None:
    """U11: why the crew cannot skip out on the creditor here, or None."""
    r = cc.rules
    fac = r.debt_creditor
    if r.skip_faction is None or fac is None:
        return "Nobody shelters debtors"
    if s.skipped:
        return "You have already skipped once"
    if s.station is None or cc.stations[s.station].faction != r.skip_faction:
        return f"Only the {cc.factions[r.skip_faction].short} shelter debtors"
    if fac not in s.loans:
        return f"You owe the {cc.factions[fac].short} nothing"
    if s.arc_stage < len(cc.arc):
        nxt = cc.arc[s.arc_stage]
        held = any(c.arc_stage == s.arc_stage for c in s.jobs)
        if not held and cc.stations[nxt.offer].faction == fac:
            return f"The next story job waits at {cc.stations[nxt.offer].name}"
    return None


def check_skip(s: CampaignState, a: Skip, cc: CampaignConfig) -> list[str]:
    why = skip_blocked(s, cc)
    return [why] if why else []


def apply_skip(ctx: Ctx, a: Skip) -> None:
    """U11: the debt to the creditor and any cash debt are gone, chrome and all, and so
    is the creditor's goodwill. It covers no more cash debt (U10), so going broke again
    loses (M8)."""
    s, cc = ctx.s, ctx.cc
    r = cc.rules
    fac = r.debt_creditor
    assert fac is not None, "no debt creditor"
    loan = s.loans.pop(fac)
    cash = max(0, -s.credits)
    s.credits += cash
    s.skipped = True
    ctx.stat("skipped", loan.balance + cash)
    also = f" The crew's back pay of {cash} cr goes on the same tab." if cash else ""
    ev = ctx.emit(
        CK.SKIPPED,
        f"{cc.stations[s.here].name} takes you in. {loan.balance} cr owed to the {cc.factions[fac].short} is a matter for their lawyers now.{also}",
        faction=fac,
        balance=loan.balance,
        cash=cash,
        station=s.station,
    )
    rep(ctx, fac, r.skip_rep - s.rep.get(fac, 0), ev)


def collect_loans(ctx: Ctx, cause: int | None) -> None:
    """U7 to U9: each lender takes an instalment every `loan_days`, wherever the ship is.
    A miss grows the debt and costs reputation; enough misses in a row and the lender
    takes back the last augment it financed on someone still alive."""
    s, cc = ctx.s, ctx.cc
    r = cc.rules
    for fac in sorted(s.loans):
        loan = s.loans[fac]
        if s.day < loan.due_day:
            continue
        loan.due_day += r.loan_days
        short = cc.factions[fac].short
        due = min(r.loan_instalment, loan.balance)
        if s.credits >= due:
            s.credits -= due
            loan.balance -= due
            loan.missed = 0
            ctx.stat("spent:loan", due)
            ctx.emit(
                CK.LOAN_PAID,
                f"The {short} took an instalment of {due} cr. " + (f"{loan.balance} cr still owed." if loan.balance else "Paid off."),
                caused_by=cause,
                faction=fac,
                amount=due,
                balance=loan.balance,
            )
            if loan.balance <= 0:
                del s.loans[fac]
            continue
        loan.missed += 1
        fee = min(math.ceil(loan.balance * r.loan_missed_fee - 1e-9), max(0, r.loan_missed_cap - loan.balance))
        loan.balance += fee
        ctx.stat("loan_missed")
        ev = ctx.emit(
            CK.LOAN_MISSED,
            f"Missed a {short} instalment: {fee} cr added, {loan.balance} cr owed."
            if fee
            else f"Missed a {short} instalment: {loan.balance} cr owed.",
            caused_by=cause,
            faction=fac,
            fee=fee,
            balance=loan.balance,
            missed=loan.missed,
        )
        rep(ctx, fac, -r.loan_missed_rep, ev)
        if loan.missed >= r.loan_repossess:
            _repossess(ctx, fac, loan, ev)


def _repossess(ctx: Ctx, fac: str, loan: Loan, cause: int) -> None:
    """U9: the lender's people take back the last augment it financed on a living crew
    member. Its price comes off the debt (not the fee), and the wearer is wounded."""
    s, cc = ctx.s, ctx.cc
    for f in reversed(loan.financed):
        m = member(s, f.crew)
        if m is None or m.status == "dead" or f.augment not in m.augments:
            continue
        m.augments.remove(f.augment)
        loan.financed.remove(f)
        loan.balance = max(0, loan.balance - f.price)
        loan.missed = 0
        if m.status == "ok":
            m.status, m.heal_day = "wounded", s.day + cc.rules.heal_days
        ctx.stat("repossessed")
        ctx.emit(
            CK.REPOSSESSED,
            f"{cc.factions[fac].short} collectors cut the {cc.rules.augments[f.augment].name.lower()} out of {m.name}.",
            caused_by=cause,
            crew=m.id,
            augment=f.augment,
            faction=fac,
            balance=loan.balance,
        )
        if loan.balance <= 0:
            del s.loans[fac]
        return


def forget_wearer(s: CampaignState, crew: str) -> None:
    """C6, U9: a new hire in a dead member's post has no chrome; the old debt stays."""
    for loan in s.loans.values():
        loan.financed = [f for f in loan.financed if f.crew != crew]
