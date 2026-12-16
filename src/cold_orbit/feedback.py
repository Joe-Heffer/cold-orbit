"""Player feedback: the questions, the bundle a player sends, and the GitHub issue text.

The browser page asks the questions after a mission (or any time), downloads a bundle
(answers, game context and the replay) and opens a prefilled GitHub issue. The issue
holds the answers as Markdown sections plus a small JSON block of context, so the
feedback tools (`cold-orbit feedback`) can read an issue even when nobody attached the
bundle file.

This module runs in the browser too (through `web_api`), so it imports nothing beyond
the standard library and does no input or output.

Bundle format (JSON):
  format "cold-orbit-feedback", version, id, created, build, player,
  context {mode, map, seed, turn, outcome, outcome_reason, mission_title, campaign_day,
           config_hash},
  ratings {enjoyment 1..5 or null, again "yes" | "maybe" | "no" or null},
  answers {key: text}  (keys from QUESTIONS),
  replay (a replay dict, see replay.py) or null, campaign_save or null,
  source (added by `feedback pull`: issue number, url, author, created)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

FORMAT = "cold-orbit-feedback"
VERSION = 1
MARKER = "<!-- cold-orbit-feedback v1 -->"
ISSUE_URL_BUDGET = 7000  # GitHub refuses prefilled issue links much longer than about 8 000 characters


@dataclass(frozen=True)
class Question:
    key: str
    label: str
    hint: str
    claim: str  # which claim of README "What the sketch has to prove" it informs
    modes: tuple[str, ...] = ()  # context modes the page asks it in (empty: every mode)


CAMPAIGN_MODES = ("campaign", "campaign-mission")  # ship engagements happen only in the campaign

# The playtest template's questions (docs/playtest-template.md), shortened for a form.
QUESTIONS: tuple[Question, ...] = (
    Question("best", "Your best moment", "What happened, and why did it work?", "earned"),
    Question("worst", "Your worst moment", "What went wrong? What would you do differently?", "explained"),
    Question("confusing", "Hard to predict", "Did anything happen that the plan screen did not lead you to expect?", "explained"),
    Question("slow", "Slow turns", "Did any turn take too long to plan? What made it slow?", "planning"),
    Question("invented", "Something we did not plan for", "Did you use the station in a way that surprised you?", "combinations"),
    Question("trick", "One trick every time", "Is there a move you would use every game?", "dominance"),
    Question("side_job", "Side jobs", "Did you go for a salvage cache or transmitter? Was it worth the risk?", "dominance"),
    Question(
        "engagement",
        "Ship fights",
        "In a ship engagement, could you read what the enemy would do? Did your orders feel like choices?",
        "explained",
        CAMPAIGN_MODES,
    ),
    Question("next", "Next time", "What would you try next time?", "replay"),
    Question("bug", "Bugs", "Anything broken, stuck or wrong on screen?", "bugs"),
    Question("other", "Anything else", "", "other"),
)
QUESTION_KEYS = tuple(q.key for q in QUESTIONS)

CLAIMS = {
    "earned": "A success feels earned",
    "explained": "A failure can be explained",
    "planning": "Planning a turn takes under two minutes",
    "combinations": "Players invent combinations we did not plan",
    "dominance": "No single trick wins every time",
    "replay": "Players want another go",
    "bugs": "Bugs",
    "other": "Other comments",
}

AGAIN = ("yes", "maybe", "no")
ENJOYMENT = {1: "not at all", 2: "a little", 3: "it was fine", 4: "a lot", 5: "loved it"}


def questions_dict() -> dict[str, Any]:
    """What the page needs to draw the form."""
    return {
        "questions": [{"key": q.key, "label": q.label, "hint": q.hint, "modes": list(q.modes)} for q in QUESTIONS],
        "again": list(AGAIN),
        "enjoyment": {str(k): v for k, v in ENJOYMENT.items()},
    }


# ----- checking a bundle ------------------------------------------------------------------
def clean(bundle: dict[str, Any]) -> dict[str, Any]:
    """A copy of a bundle with known fields only, answers trimmed, ratings checked."""
    if bundle.get("format") != FORMAT:
        raise ValueError("not a Cold Orbit feedback bundle")
    if int(bundle.get("version", 0)) > VERSION:
        raise ValueError(f"feedback version {bundle.get('version')} is newer than this tool reads")
    ratings = dict(bundle.get("ratings") or {})
    enj = ratings.get("enjoyment")
    enj = int(enj) if enj not in (None, "") and str(enj).isdigit() and 1 <= int(enj) <= 5 else None
    again = ratings.get("again") if ratings.get("again") in AGAIN else None
    answers = {k: str(v).strip() for k, v in (bundle.get("answers") or {}).items() if k in QUESTION_KEYS and str(v).strip()}
    ctx = {k: v for k, v in (bundle.get("context") or {}).items() if v not in (None, "")}
    replay = bundle.get("replay") or None
    if replay:
        ctx.setdefault("config_hash", replay.get("config_hash"))
        ctx.setdefault("engine_version", replay.get("engine_version"))
        ctx.setdefault("map", replay.get("map_name"))
    out = {
        "format": FORMAT,
        "version": VERSION,
        "id": str(bundle.get("id") or ""),
        "created": str(bundle.get("created") or ""),
        "build": str(bundle.get("build") or ""),
        "player": str(bundle.get("player") or "").strip()[:60],
        "context": ctx,
        "ratings": {"enjoyment": enj, "again": again},
        "answers": answers,
        "replay": replay,
        "campaign_save": bundle.get("campaign_save") or None,
    }
    if bundle.get("source"):
        out["source"] = bundle["source"]
    return out


def plan_seconds(replay: dict[str, Any] | None) -> list[float]:
    """The crew's planning time per turn recorded in a replay (empty if none)."""
    if not replay:
        return []
    out = []
    for t in replay.get("turns", []):
        s = (t.get("meta") or {}).get("plan_seconds", {}).get("crew")
        if s is not None:
            out.append(float(s))
    return out


# ----- the GitHub issue ---------------------------------------------------------------------
def _context_line(ctx: dict[str, Any]) -> str:
    bits = [str(ctx.get("mode", "?"))]
    if ctx.get("mission_title"):
        bits.append(str(ctx["mission_title"]))
    if ctx.get("map"):
        bits.append(f"map {ctx['map']}")
    if ctx.get("seed") is not None:
        bits.append(f"seed {ctx['seed']}")
    if ctx.get("turn") is not None:
        bits.append(f"turn {ctx['turn']}")
    if ctx.get("outcome"):
        bits.append(f"outcome {ctx['outcome']}")
    if ctx.get("campaign_day") is not None:
        bits.append(f"campaign day {ctx['campaign_day']}")
    return " · ".join(bits)


def issue_title(b: dict[str, Any]) -> str:
    ctx = b["context"]
    where = ctx.get("mission_title") or ctx.get("map") or ctx.get("mode") or "game"
    bits = [f"Playtest: {where}"]
    if ctx.get("outcome"):
        bits.append({"crew_win": "won", "guard_win": "lost"}.get(ctx["outcome"], str(ctx["outcome"])))
    if b["ratings"].get("enjoyment"):
        bits.append(f"enjoyment {b['ratings']['enjoyment']}/5")
    return " · ".join(bits)


def _body(b: dict[str, Any], cap: int | None, filename: str) -> str:
    r = b["ratings"]
    secs = plan_seconds(b.get("replay"))
    L = [MARKER, "", f"**{_context_line(b['context'])}**", ""]
    if r.get("enjoyment"):
        L.append(f"* Enjoyment: {r['enjoyment']}/5 ({ENJOYMENT[r['enjoyment']]})")
    if r.get("again"):
        L.append(f"* Play again: {r['again']}")
    if secs:
        L.append(f"* Planning time per turn: median {sorted(secs)[len(secs) // 2]:.0f} s, longest {max(secs):.0f} s")
    L.append("")
    cut = False
    for q in QUESTIONS:
        text = b["answers"].get(q.key)
        if not text:
            continue
        if cap is not None and len(text) > cap:
            text, cut = text[:cap].rstrip() + " …", True
        L += [f"### {q.label}", "", text, ""]
    if filename:
        L.append(
            f"**Please attach `{filename}`** (it has just downloaded): drag it into this box. "
            "It holds the replay of your game" + (" and your full answers." if cut else ".")
        )
        L.append("")
    meta = {
        "id": b["id"],
        "created": b["created"],
        "build": b["build"],
        "player": b["player"],
        "context": b["context"],
        "ratings": b["ratings"],
        "plan_seconds": secs,
    }
    L += [
        "<details><summary>Data for the feedback tools (please leave as it is)</summary>",
        "",
        "```json",
        json.dumps(meta, separators=(",", ":")),
        "```",
        "",
        "</details>",
        "",
    ]
    return "\n".join(L)


def issue_url(repo: str, b: dict[str, Any], filename: str = "", budget: int = ISSUE_URL_BUDGET) -> dict[str, str]:
    """A prefilled new-issue link for `repo` ("owner/name"), short enough for GitHub.
    Long answers are cut (the attached bundle keeps them in full)."""
    b = clean(b)
    base = f"https://github.com/{repo}/issues/new?labels=playtest&title={quote(issue_title(b))}&body="
    for cap in (None, 1500, 800, 400, 200, 100, 40):
        body = _body(b, cap, filename)
        url = base + quote(body)
        if len(url) <= budget:
            return {"url": url, "title": issue_title(b), "body": body}
    return {"url": url, "title": issue_title(b), "body": body}


# ----- reading an issue back --------------------------------------------------------------------
_JSON_BLOCK = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL)
_HEADING = re.compile(r"^###\s+(.+?)\s*$", re.MULTILINE)
_ATTACH = re.compile(r"https://github\.com/(?:user-attachments/files|[\w.-]+/[\w.-]+/files)/\d+/[^\s)\]>\"']+\.json")


def is_feedback_issue(body: str | None) -> bool:
    return body is not None and "cold-orbit-feedback" in body


def attachment_urls(text: str | None) -> list[str]:
    return list(dict.fromkeys(_ATTACH.findall(text or "")))


def parse_issue(body: str) -> dict[str, Any]:
    """A bundle (without the replay) from the text of a feedback issue."""
    meta: dict[str, Any] = {}
    m = _JSON_BLOCK.search(body)
    if m:
        try:
            meta = json.loads(m.group(1))
        except json.JSONDecodeError:
            meta = {}
    by_label = {q.label.lower(): q.key for q in QUESTIONS}
    answers: dict[str, str] = {}
    heads = list(_HEADING.finditer(body))
    for i, h in enumerate(heads):
        key = by_label.get(h.group(1).strip().lower())
        if not key:
            continue
        end = heads[i + 1].start() if i + 1 < len(heads) else len(body)
        text = body[h.end() : end]
        # Stop at the attachment note or the data block.
        text = re.split(r"\n\*\*Please attach|\n<details>", text)[0].strip()
        if text:
            answers[key] = text
    return clean(
        {
            "format": FORMAT,
            "version": VERSION,
            "id": meta.get("id", ""),
            "created": meta.get("created", ""),
            "build": meta.get("build", ""),
            "player": meta.get("player", ""),
            "context": meta.get("context", {}),
            "ratings": meta.get("ratings", {}),
            "answers": answers,
        }
    )


def merge(from_issue: dict[str, Any], from_file: dict[str, Any] | None) -> dict[str, Any]:
    """Combine an issue (which the player may have edited) with its attached bundle:
    the issue's answers win where present and were not cut short; the file supplies the
    replay, the campaign save and anything the issue lacks."""
    if not from_file:
        return from_issue
    out = dict(from_file)
    kept = {k: v for k, v in from_issue.get("answers", {}).items() if not v.endswith(" …")}
    out["answers"] = {**from_file.get("answers", {}), **kept}
    for k in ("player",):
        if from_issue.get(k):
            out[k] = from_issue[k]
    if "source" in from_issue:
        out["source"] = from_issue["source"]
    return out
