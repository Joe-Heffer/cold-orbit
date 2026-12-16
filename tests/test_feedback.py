"""Player feedback: the issue text survives a round trip, pulls and reports work offline."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from urllib.parse import unquote

import pytest

from cold_orbit import __version__, web_api
from cold_orbit import feedback as fb
from cold_orbit.analysis import feedback as fa
from cold_orbit.config import DEFAULT_CONFIG_PATH

ROOT = DEFAULT_CONFIG_PATH.parents[1]
MAP = (ROOT / "maps" / "repossession.toml").read_text()
CFG = DEFAULT_CONFIG_PATH.read_text()


def played_replay(turns: int = 2) -> dict:
    s = web_api.Session(MAP, CFG, 3)
    for i in range(turns):
        s.resolve(s.auto_plan(), plan_seconds=30.0 + 100 * i)
    out: dict = json.loads(s.replay_json())
    return out


def bundle(**over) -> dict:
    b = {
        "format": fb.FORMAT,
        "version": 1,
        "id": "fb-test-1",
        "created": "2026-12-01T10:00:00Z",
        "build": "abc1234",
        "player": "tester",
        "context": {"mode": "skirmish", "map": "Repossession", "seed": 3, "turn": 3, "outcome": "guard_win"},
        "ratings": {"enjoyment": 4, "again": "maybe"},
        "answers": {
            "best": "Venting the corridor on two guards.",
            "confusing": "My shot missed and\nI could not tell why.",
            "bug": "The timeline overlapped the crew cards.",
        },
        "replay": None,
    }
    b.update(over)
    return b


def test_web_replays_record_planning_time():
    rep = played_replay(2)
    assert fb.plan_seconds(rep) == [30.0, 130.0]


def test_questions_are_unique_and_map_to_claims():
    keys = [q.key for q in fb.QUESTIONS]
    assert len(keys) == len(set(keys))
    assert all(q.claim in fb.CLAIMS for q in fb.QUESTIONS)
    assert json.loads(web_api.feedback_questions())["questions"][0]["key"] == keys[0]


def test_clean_rejects_other_files_and_bad_ratings():
    with pytest.raises(ValueError):
        fb.clean({"format": 1, "turns": []})
    b = fb.clean(bundle(ratings={"enjoyment": 9, "again": "never"}, answers={"best": "  ", "nonsense": "x"}))
    assert b["ratings"] == {"enjoyment": None, "again": None}
    assert b["answers"] == {}


def test_issue_round_trip():
    out = fb.issue_url("owner/repo", bundle(), "file.json")
    assert out["url"].startswith("https://github.com/owner/repo/issues/new?")
    body = unquote(out["url"].split("&body=", 1)[1])
    assert body == out["body"] and fb.is_feedback_issue(body)
    back = fb.parse_issue(body)
    want = fb.clean(bundle())
    assert back["answers"] == want["answers"]
    assert back["ratings"] == want["ratings"]
    assert back["context"] == want["context"]
    assert back["id"] == "fb-test-1"


def test_long_answers_are_cut_to_fit_the_link():
    long = "word " * 3000
    out = fb.issue_url("owner/repo", bundle(answers={"best": long, "worst": long}), "f.json")
    assert len(out["url"]) <= fb.ISSUE_URL_BUDGET
    assert " …" in out["body"] and "full answers" in out["body"]


def test_web_api_issue_carries_planning_time():
    rep = played_replay(1)
    out = json.loads(web_api.feedback_issue("owner/repo", json.dumps(bundle(replay=rep)), "f.json"))
    assert "Planning time per turn: median 30 s" in out["body"]
    assert '"plan_seconds":[30.0]' in out["body"]


class FakeGitHub:
    def __init__(self, issues, comments=None, files=None):
        self.issues, self.comments, self.files = issues, comments or {}, files or {}

    def api(self, path: str):
        if "/comments" in path:
            n = int(path.split("/issues/")[1].split("/")[0])
            return self.comments.get(n, [])
        return self.issues if "page=1" in path else []

    def fetch(self, url: str) -> bytes:
        return bytes(self.files[url])


def test_pull_saves_issues_with_attached_replays(tmp_path: Path):
    rep = played_replay(1)
    full = bundle(replay=rep, answers={**bundle()["answers"], "best": "Full text of the best moment."})
    body = fb.issue_url("o/r", full, "f.json")["body"]
    url = "https://github.com/user-attachments/files/123/cold-orbit-feedback-fb-test-1.json"
    gh = FakeGitHub(
        [
            {
                "number": 7,
                "body": body,
                "comments": 1,
                "html_url": "https://github.com/o/r/issues/7",
                "user": {"login": "pat"},
                "updated_at": "u1",
                "labels": [],
            },
            {"number": 8, "body": "An unrelated bug report", "comments": 0},
            {"number": 9, "body": fb.MARKER, "pull_request": {}},
        ],
        comments={7: [{"body": f"Here it is: [file.json]({url})"}]},
        files={url: json.dumps(full).encode()},
    )
    counts = fa.pull("o/r", tmp_path, api=gh.api, fetch=gh.fetch, log=lambda s: None)
    assert counts == {"saved": 1}
    saved = json.loads((tmp_path / "issue-7.json").read_text())
    assert saved["source"]["author"] == "pat"
    assert saved["replay"]["turns"]
    # Unchanged issues are not fetched again.
    assert fa.pull("o/r", tmp_path, api=gh.api, fetch=gh.fetch, log=lambda s: None) == {"unchanged": 1}


def test_pull_without_attachment_keeps_the_issue_text(tmp_path: Path):
    body = fb.issue_url("o/r", bundle(), "f.json")["body"]
    gh = FakeGitHub([{"number": 3, "body": body, "comments": 0, "updated_at": "u"}])
    assert fa.pull("o/r", tmp_path, api=gh.api, fetch=gh.fetch, log=lambda s: None) == {"without replay": 1, "saved": 1}
    saved = json.loads((tmp_path / "issue-3.json").read_text())
    assert saved["answers"]["bug"].startswith("The timeline")


def test_report_groups_answers_and_copies_replays(tmp_path: Path):
    rep = played_replay(2)
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "a.json").write_text(json.dumps(bundle(replay=rep)))
    (tmp_path / "in" / "b.json").write_text(json.dumps(bundle(id="fb-2", ratings={"enjoyment": 2, "again": "no"})))
    (tmp_path / "in" / "replay.json").write_text(json.dumps(rep))  # a plain replay is skipped
    # The same feedback pulled from an issue, without its replay: one response, not two.
    (tmp_path / "in" / "issue-1.json").write_text(json.dumps({**bundle(), "source": {"issue": 1, "url": "u"}}))
    bundles = fa.load_bundles([tmp_path / "in"], log=lambda s: None)
    assert len(bundles) == 2
    path = fa.write_report(bundles, tmp_path / "out")
    text = path.read_text()
    s = json.loads((tmp_path / "out" / "summary.json").read_text())
    assert s["enjoyment_mean"] == 3 and s["again"] == {"yes": 0, "maybe": 1, "no": 1}
    assert s["plan_median"] == 80.0 and s["plan_over_target"] == 0.5
    assert "### A failure can be explained" in text and "> I could not tell why." in text
    assert "### Bugs" in text
    assert (tmp_path / "out" / "replays" / "fb-test-1.json").exists()


def test_side_job_and_engagement_feedback_round_trip_and_report(tmp_path: Path):
    answers = {
        "side_job": "The cache was worth the detour.",
        "engagement": "The enemy's next move was readable.",
    }
    questions = {q["key"]: q for q in json.loads(web_api.feedback_questions())["questions"]}
    assert questions["side_job"]["label"] == "Side jobs"
    assert questions["engagement"]["label"] == "Ship fights"
    assert questions["side_job"]["hint"] and questions["engagement"]["hint"]

    result = fb.issue_url("owner/repo", bundle(answers=answers))
    assert "### Side jobs" in result["body"]
    assert "### Ship fights" in result["body"]
    parsed = fb.parse_issue(result["body"])
    assert parsed["answers"] == answers

    report = fa.write_report([parsed], tmp_path)
    text = report.read_text(encoding="utf-8")
    assert "**Side jobs**" in text
    assert "**Ship fights**" in text
    assert all(answer in text for answer in answers.values())
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary["answers"]["side_job"] == 1
    assert summary["answers"]["engagement"] == 1

    # An issue written before these questions existed parses without them.
    old = fb.parse_issue(fb.issue_url("owner/repo", bundle())["body"])
    assert old["answers"] == bundle()["answers"]
    fa.write_report([old], tmp_path / "old")
    old_summary = json.loads((tmp_path / "old" / "summary.json").read_text(encoding="utf-8"))
    assert old_summary["answers"]["side_job"] == 0 and old_summary["answers"]["engagement"] == 0


def test_ship_fights_question_is_campaign_only():
    modes = {q["key"]: q["modes"] for q in json.loads(web_api.feedback_questions())["questions"]}
    assert set(modes["engagement"]) == {"campaign", "campaign-mission"}
    assert modes["side_job"] == []  # side jobs happen in skirmish missions too


def test_title_screen_feedback_round_trip():
    title_bundle = bundle(context={"mode": "title"}, answers={"other": "Looking forward to trying the alpha."})
    out = fb.issue_url("owner/repo", title_bundle, "file.json")
    assert "Playtest: title" in out["title"]
    back = fb.parse_issue(out["body"])
    assert back["context"] == {"mode": "title"}
    assert back["answers"] == {"other": "Looking forward to trying the alpha."}


def test_build_web_reports_version_and_build():
    spec = importlib.util.spec_from_file_location("build_web", ROOT / "scripts" / "build_web.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.version_id() == __version__
    assert mod.build_id()
