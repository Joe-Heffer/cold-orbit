"""Collect player feedback and summarise it for the improvement loop.

`pull` reads feedback issues from GitHub (through the `gh` command) and saves each as a
bundle under `playtests/inbox/`, with its attached replay when the file can be fetched.
`report` reads bundles (pulled, or files players sent) and writes `feedback.md`: ratings,
planning time against the two-minute target, every answer grouped by the claim it
informs, bugs, and the replays to watch. The replays are copied beside the report so
`cold-orbit report` can measure them like a bot batch.

docs/feedback-loop.md says how a report turns into a tuning round.
"""

from __future__ import annotations

import json
import subprocess
import urllib.request
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from statistics import mean, median
from typing import Any

from .. import feedback as fb

ROOT = Path(__file__).resolve().parents[3]
INBOX = ROOT / "playtests" / "inbox"
DEFAULT_REPO = "Joe-Heffer/cold-orbit"
PLAN_TARGET_SECONDS = 120  # README: planning a turn takes under two minutes


# ----- pulling issues -----------------------------------------------------------------------
def gh_api(path: str) -> Any:
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def download(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "cold-orbit-feedback"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (GitHub attachment links only)
        return r.read()


def _issues(repo: str, api: Callable[[str], Any]) -> Iterable[dict]:
    page = 1
    while True:
        batch = api(f"repos/{repo}/issues?state=all&per_page=100&page={page}")
        for it in batch:
            if "pull_request" not in it:
                yield it
        if len(batch) < 100:
            return
        page += 1


def pull(
    repo: str = DEFAULT_REPO,
    out: Path = INBOX,
    refresh: bool = False,
    api: Callable[[str], Any] = gh_api,
    fetch: Callable[[str], bytes] = download,
    log: Callable[[str], None] = print,
) -> dict[str, int]:
    """Save every feedback issue in `repo` as `out/issue-<n>.json`. An issue already
    saved is skipped unless it changed since (or `refresh`)."""
    out.mkdir(parents=True, exist_ok=True)
    counts: Counter[str] = Counter()
    for it in _issues(repo, api):
        if not fb.is_feedback_issue(it.get("body")):
            continue
        n = it["number"]
        path = out / f"issue-{n}.json"
        if path.exists() and not refresh:
            old = json.loads(path.read_text(encoding="utf-8"))
            if old.get("source", {}).get("updated") == it.get("updated_at"):
                counts["unchanged"] += 1
                continue
        texts = [it.get("body") or ""]
        if it.get("comments"):
            texts += [c.get("body") or "" for c in api(f"repos/{repo}/issues/{n}/comments?per_page=100")]
        source = {
            "issue": n,
            "url": it.get("html_url", ""),
            "author": (it.get("user") or {}).get("login", ""),
            "created": it.get("created_at", ""),
            "updated": it.get("updated_at", ""),
            "state": it.get("state", ""),
            "labels": [lb.get("name", "") for lb in it.get("labels", [])],
        }
        from_issue = fb.parse_issue(texts[0])
        from_issue["source"] = source
        from_file = None
        for url in fb.attachment_urls("\n".join(texts)):
            try:
                data = json.loads(fetch(url))
                from_file = fb.clean(data)
                break
            except Exception as e:  # noqa: BLE001 (a bad attachment must not stop the pull)
                log(f"issue {n}: could not read {url}: {e}")
        if from_file is None:
            counts["without replay"] += 1
        bundle = fb.merge(from_issue, from_file)
        bundle["source"] = source
        path.write_text(json.dumps(bundle, separators=(",", ":")), encoding="utf-8")
        counts["saved"] += 1
        log(f"issue {n}: saved{' with replay' if bundle.get('replay') else ''}")
    return dict(counts)


# ----- reading bundles --------------------------------------------------------------------------
def load_bundles(paths: Iterable[Path], log: Callable[[str], None] = print) -> list[dict[str, Any]]:
    """Every feedback bundle in the given files and folders (searched recursively).
    Other JSON files (plain replays, for example) are skipped."""
    files: list[Path] = []
    for p in paths:
        files.extend(sorted(p.rglob("*.json")) if p.is_dir() else [p])
    seen: dict[str, dict] = {}
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            log(f"skipping {f}: {e}")
            continue
        if not isinstance(data, dict) or data.get("format") != fb.FORMAT:
            continue
        b = fb.clean(data)
        b["_file"] = str(f)
        # The same feedback can arrive as an issue and as a file: keep one, preferring the
        # copy with a replay, then the issue (it may have been edited).
        key = b["id"] or str(f)
        old = seen.get(key)
        if (
            old is None
            or (b.get("replay") and not old.get("replay"))
            or (bool(b.get("replay")) == bool(old.get("replay")) and b.get("source") and not old.get("source"))
        ):
            seen[key] = b
    return sorted(seen.values(), key=lambda b: b.get("created") or "")


# ----- the report -------------------------------------------------------------------------------
def _ref(b: dict) -> str:
    src = b.get("source")
    if src and src.get("url"):
        return f"[#{src['issue']}]({src['url']})"
    return f"`{b['id'] or Path(b['_file']).name}`"


def _where(b: dict) -> str:
    c = b["context"]
    bits = [c.get("mission_title") or c.get("map") or c.get("mode", "?")]
    if c.get("outcome"):
        bits.append({"crew_win": "won", "guard_win": "lost"}.get(c["outcome"], c["outcome"]))
    elif c.get("turn"):
        bits.append(f"turn {c['turn']}")
    return ", ".join(str(x) for x in bits)


def _quote(text: str) -> str:
    return "\n".join("> " + ln if ln.strip() else ">" for ln in text.splitlines())


def summarise(bundles: list[dict[str, Any]]) -> dict[str, Any]:
    enj = [b["ratings"]["enjoyment"] for b in bundles if b["ratings"].get("enjoyment")]
    again = Counter(b["ratings"]["again"] for b in bundles if b["ratings"].get("again"))
    secs = [s for b in bundles for s in fb.plan_seconds(b.get("replay"))]
    games = [b for b in bundles if b.get("replay")]
    finished = [b for b in games if b["replay"].get("outcome")]
    wins = sum(1 for b in finished if b["replay"]["outcome"] == "crew_win")
    return {
        "responses": len(bundles),
        "players": len({b["player"] or (b.get("source") or {}).get("author") or b["id"] for b in bundles}),
        "with_replay": len(games),
        "enjoyment_mean": round(mean(enj), 2) if enj else None,
        "enjoyment": dict(sorted(Counter(enj).items())),
        "again": {k: again.get(k, 0) for k in fb.AGAIN},
        "plan_turns": len(secs),
        "plan_median": round(median(secs), 1) if secs else None,
        "plan_p90": round(sorted(secs)[int(0.9 * (len(secs) - 1))], 1) if secs else None,
        "plan_over_target": round(sum(s > PLAN_TARGET_SECONDS for s in secs) / len(secs), 3) if secs else None,
        "finished_games": len(finished),
        "crew_win_rate": round(wins / len(finished), 3) if finished else None,
        "by_mode": dict(Counter(b["context"].get("mode", "?") for b in bundles)),
        "by_map": dict(Counter(b["context"].get("map", "?") for b in bundles if b["context"].get("map"))),
        "builds": dict(Counter(b["build"] or "?" for b in bundles)),
        "answers": {q.key: sum(1 for b in bundles if q.key in b["answers"]) for q in fb.QUESTIONS},
    }


def write_report(bundles: list[dict[str, Any]], out: Path, title: str = "Player feedback") -> Path:
    out.mkdir(parents=True, exist_ok=True)
    s = summarise(bundles)
    (out / "summary.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
    replay_dir = out / "replays"
    replay_names: dict[int, str] = {}
    for i, b in enumerate(bundles):
        if b.get("replay"):
            replay_dir.mkdir(exist_ok=True)
            src = b.get("source") or {}
            name = f"issue-{src['issue']}.json" if src.get("issue") else f"{b['id'] or i}.json"
            (replay_dir / name).write_text(json.dumps(b["replay"], separators=(",", ":")), encoding="utf-8")
            replay_names[i] = f"replays/{name}"

    L = [f"# {title}", ""]
    if not bundles:
        L += ["No feedback found.", ""]
        path = out / "feedback.md"
        path.write_text("\n".join(L), encoding="utf-8")
        return path
    first, last = bundles[0].get("created", "")[:10], bundles[-1].get("created", "")[:10]
    L.append(
        f"{s['responses']} responses from {s['players']} players, {first} to {last}. "
        f"Builds: {', '.join(f'{k} ({v})' for k, v in s['builds'].items())}."
    )
    L.append("")
    L += ["## Numbers", "", "| Measure | Value |", "|---|---|"]
    if s["enjoyment_mean"] is not None:
        dist = " ".join(f"{k}: {v}" for k, v in s["enjoyment"].items())
        L.append(f"| Enjoyment (1 to 5) | {s['enjoyment_mean']} ({dist}) |")
    if sum(s["again"].values()):
        L.append(f"| Play again straight away | {' · '.join(f'{k} {v}' for k, v in s['again'].items())} |")
    if s["plan_median"] is not None:
        L.append(f"| Planning time per turn | median {s['plan_median']} s, 90th percentile {s['plan_p90']} s ({s['plan_turns']} turns) |")
        L.append(f"| Turns planned in over {PLAN_TARGET_SECONDS} s | {s['plan_over_target']:.0%} |")
    if s["crew_win_rate"] is not None:
        L.append(f"| Crew win rate (finished games with a replay) | {s['crew_win_rate']:.0%} of {s['finished_games']} |")
    L.append(f"| Responses by mode | {', '.join(f'{k} {v}' for k, v in s['by_mode'].items())} |")
    if s["by_map"]:
        L.append(f"| Responses by map | {', '.join(f'{k} {v}' for k, v in s['by_map'].items())} |")
    L.append("")
    if s["plan_median"] is not None:
        L.append(
            "Planning time is measured by the page from the start of planning to End turn, "
            "leaving out replays of the last turn, the feedback form and time with the tab hidden."
        )
        L.append("")

    # Answers, grouped by the claim each question informs.
    by_claim: dict[str, list] = defaultdict(list)
    for q in fb.QUESTIONS:
        by_claim[q.claim].append(q)
    L += ["## What players said", ""]
    for claim, qs in by_claim.items():
        rows = [(q, b) for q in qs for b in bundles if q.key in b["answers"]]
        if not rows:
            continue
        L += [f"### {fb.CLAIMS[claim]}", ""]
        for q, b in rows:
            L.append(
                f"**{q.label}**, {_ref(b)}, {_where(b)}"
                + (f", enjoyment {b['ratings']['enjoyment']}/5" if b["ratings"].get("enjoyment") else "")
            )
            L.append("")
            L.append(_quote(b["answers"][q.key]))
            L.append("")

    L += [
        "## Responses",
        "",
        "| Ref | When | Player | Where | Enjoyment | Again | Turns | Median plan (s) | Replay |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for i, b in enumerate(bundles):
        secs = fb.plan_seconds(b.get("replay"))
        turns = len(b["replay"]["turns"]) if b.get("replay") else ""
        who = b["player"] or (b.get("source") or {}).get("author", "")
        L.append(
            f"| {_ref(b)} | {b.get('created', '')[:10]} | {who} | {_where(b)} | "
            f"{b['ratings'].get('enjoyment') or ''} | {b['ratings'].get('again') or ''} | {turns} | "
            f"{round(median(secs)) if secs else ''} | {('`' + replay_names[i] + '`') if i in replay_names else ''} |"
        )
    L.append("")
    if replay_names:
        L += [
            "## Next steps",
            "",
            f"* Watch a replay: `uv run cold-orbit replay view {out}/{next(iter(replay_names.values()))} --side crew`",
            f"* Measure the human games like a bot batch: `uv run cold-orbit report {replay_dir}`",
            "* Turn a theme into a round: docs/feedback-loop.md",
            "",
        ]
    path = out / "feedback.md"
    path.write_text("\n".join(L), encoding="utf-8")
    return path
