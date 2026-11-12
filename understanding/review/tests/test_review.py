"""Human review and correction of tags, including on a live daemon session (KAN-39)."""

from __future__ import annotations

import json

import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from capture.live import Session
from capture.live.daemon import CaptureDaemon, send, serve
from contracts import loads_session, validate_session
from artifacts.postmortem import postmortems
from understanding.review import ReviewError, accept, make_corrections, rows
from understanding.modelio import Guarded
from understanding.modelio.rules import RuleAnnotator
from understanding.streaming import StreamingAnnotator
from artifacts.trainrec import export_preferences, export_sft

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
FIX = REPO / "data/samples/schema_v1_sessions"


@pytest.fixture
def docker_session(tmp_path):
    p = tmp_path / "s.events.jsonl"
    shutil.copy(FIX / "mock-docker-build.events.jsonl", p)
    return p


def _load(p):
    return loads_session(p.read_text(encoding="utf-8"))


def test_list_filters(docker_session):
    _, evs = _load(docker_session)
    allr = rows(evs)
    assert len(allr) == 5 and rows(evs, mistakes=True)[0]["target"] == "c2"
    assert len(rows(evs, unreviewed=True)) == 5


def test_correct_appends_and_everything_downstream_sees_it(docker_session):
    ann = rows(_load(docker_session)[1], mistakes=True)[0]["id"]
    written = make_corrections(docker_session, ann, {"summary": "Typo: requirement.txt instead of requirements.txt.",
                                                    "result": "failure"}, "rev-1", now="2026-11-05T20:00:00+00:00")
    assert [w["field"] for w in written] == ["summary", "result"]
    h, evs = _load(docker_session)
    assert validate_session(h, evs) == []
    r = next(x for x in rows(evs) if x["id"] == ann)
    assert r["summary"].startswith("Typo") and r["reviewed"] and r["changed"] == ["summary"]  # result was already failure
    # post-mortems and training data use the corrected text; a preference pair now exists
    assert "Typo: requirement.txt" in postmortems(h, evs)[0]["root_cause"]["text"]
    pref = export_preferences(h, evs)
    assert len(pref) == 1 and pref[0]["chosen"]["summary"].startswith("Typo")
    assert next(s for s in export_sft(h, evs) if s["provenance"]["annotation"] == ann)["provenance"]["label_source"] == "human-corrected"


def test_accept_marks_reviewed_without_changing_labels(docker_session):
    _, evs = _load(docker_session)
    ann = rows(evs)[1]["id"]
    accept(docker_session, ann, "rev-1")
    h, evs2 = _load(docker_session)
    r = next(x for x in rows(evs2) if x["id"] == ann)
    assert r["reviewed"] and r["changed"] == []
    assert export_preferences(h, evs2) == []  # no preference signal from an accept
    sft = next(s for s in export_sft(h, evs2) if s["provenance"]["annotation"] == ann)
    assert sft["provenance"]["label_source"] == "human-reviewed"
    assert len(rows(evs2, unreviewed=True)) == 4


@pytest.mark.parametrize("changes,msg", [
    ({"result": "great"}, "result must be"),
    ({"mistake": "maybe"}, "mistake must be one of"),
    ({"mistake": "false"}, "mistake must be one of"),
    ({"reviewed": "maybe"}, "true or false"),
    ({"tool": "Python 3"}, "normalized"),
    ({"depth": "deep"}, "depth must be an integer"),
    ({"colour": "x"}, "field must be"),
    ({"parent": "a999"}, "field must be"),
    ({"summary": "  "}, "can't be empty"),
])
def test_bad_corrections_rejected_and_nothing_written(docker_session, changes, msg):
    before = docker_session.read_text(encoding="utf-8")
    ann = rows(_load(docker_session)[1])[0]["id"]
    with pytest.raises(ReviewError, match=msg):
        make_corrections(docker_session, ann, changes, "rev-1")
    assert docker_session.read_text(encoding="utf-8") == before


def test_author_must_be_a_handle(docker_session):
    ann = rows(_load(docker_session)[1])[0]["id"]
    with pytest.raises(ReviewError, match="handle"):
        make_corrections(docker_session, ann, {"summary": "x y z"}, "Jane Q. Public")


def test_cli(docker_session):
    def run(*args):
        return subprocess.run([sys.executable, "-m", "understanding.review", *args], capture_output=True, text=True, cwd=REPO,
                              encoding="utf-8")

    r = run("list", str(docker_session), "--mistakes")
    assert r.returncode == 0 and "MISTAKE" in r.stdout
    ann = rows(_load(docker_session)[1], mistakes=True)[0]["id"]
    r = run("correct", str(docker_session), ann, "--author", "rev-1", "--set", "mistake=none")
    assert r.returncode == 0 and "1 correction" in r.stdout
    r = run("correct", str(docker_session), ann, "--author", "rev-1", "--set", "mistake=false")
    assert r.returncode == 2 and "mistake must be one of" in r.stderr
    r = run("correct", str(docker_session), ann, "--author", "rev-1", "--set", "result=meh")
    assert r.returncode == 2 and "result must be" in r.stderr


def test_review_on_a_live_daemon_session(tmp_path):
    """Tags stream in from live capture; a reviewer corrects one while the session is still running."""
    s = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", now=0.0, memory=True)
    d = CaptureDaemon(s, lambda h: StreamingAnnotator(Guarded(RuleAnnotator()), h, model_name="rules-v1"))
    ready = threading.Event()
    t = threading.Thread(target=serve, args=(d,), kwargs={"ready": ready}, daemon=True)
    t.start()
    assert ready.wait(5)
    send(s.dir, {"op": "pre", "cmd": "make test", "cwd": str(tmp_path), "t": 1.0})
    send(s.dir, {"op": "post", "exit": 2, "t": 2.0})
    live = s.dir / "live.events.jsonl"
    ann = rows(_load(live)[1], mistakes=True)[0]["id"]
    make_corrections(live, ann, {"summary": "Tests failed because the fixture DB wasn't running."}, "rev-1")
    send(s.dir, {"op": "pre", "cmd": "make test", "cwd": str(tmp_path), "t": 3.0})
    send(s.dir, {"op": "post", "exit": 0, "t": 4.0})  # the daemon keeps appending after the review
    h, evs = _load(live)
    assert validate_session(h, evs) == []
    assert "fixture DB" in next(x for x in rows(evs) if x["id"] == ann)["summary"]
    send(s.dir, {"op": "stop"})
    t.join(5)


# -- audit regressions ---------------------------------------------------------


def test_mistake_category_can_be_corrected_and_stays_valid(docker_session):
    """Jack's report: the mistake cause could not be corrected, and a correction could
    leave an annotation that only became invalid after apply_corrections."""
    from contracts.events import annotation_errors, apply_corrections

    ann = rows(_load(docker_session)[1], mistakes=True)[0]["id"]
    make_corrections(docker_session, ann, {"mistake": "missing_dependency", "mistake_note": "requirement.txt vs requirements.txt"},
                     "rev-1")
    h, evs = _load(docker_session)
    assert validate_session(h, evs) == []
    fixed = next(a for a in apply_corrections(evs) if a.get("id") == ann)
    assert fixed["mistake"] == "missing_dependency" and annotation_errors(fixed) == []
    assert rows(evs, mistakes=True)[0]["mistake"] == "missing_dependency"


def test_corrections_are_scrubbed_before_they_are_stored(docker_session):
    """F09: a token pasted into a correction never reaches the file or training data."""
    token = "ghp_" + "Q7x" * 12
    ann = rows(_load(docker_session)[1])[0]["id"]
    written = make_corrections(docker_session, ann, {"summary": f"Use token={token} to authenticate"}, "rev-1")
    assert token not in json.dumps(written)
    text = docker_session.read_text(encoding="utf-8")
    assert token not in text and "<TOKEN_" in text
    h, evs = _load(docker_session)
    assert validate_session(h, evs) == []
    blob = json.dumps(export_sft(h, evs)) + json.dumps(export_preferences(h, evs))
    assert token not in blob and token[:12] not in blob


def test_exports_rescrub_labels_written_by_older_tools(docker_session):
    """A correction appended without scrubbing (an older tool, a hand edit) is still caught at export."""
    token = "ghp_" + "Z9k" * 12
    h, evs = _load(docker_session)
    ann = next(e for e in evs if e["type"] == "annotation")
    with docker_session.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "correction", "id": "x99", "target": ann["id"], "field": "summary",
                             "new": f"password: {token}", "author": "old-tool"}) + "\n")
    h, evs = _load(docker_session)
    blob = json.dumps(export_sft(h, evs)) + json.dumps(export_preferences(h, evs))
    assert token not in blob


@pytest.mark.parametrize("field", ["tool", "subtools"])
def test_secret_shaped_tool_names_are_refused(docker_session, field):
    """F09 (second review): a lowercase token is a valid tool name, so it must be caught by the scrubber."""
    token = "ghp_" + "q7x" * 12
    ann = rows(_load(docker_session)[1])[0]["id"]
    before = docker_session.read_text(encoding="utf-8")
    with pytest.raises(ReviewError, match="secret"):
        make_corrections(docker_session, ann, {field: token if field == "tool" else f"git,{token}"}, "rev-1")
    assert docker_session.read_text(encoding="utf-8") == before


def test_exports_drop_labels_with_secret_tool_names(docker_session):
    token = "ghp_" + "k3m" * 12
    h, evs = _load(docker_session)
    ann = next(e for e in evs if e["type"] == "annotation")
    with docker_session.open("a", encoding="utf-8") as fh:  # written by an older tool, not through review
        fh.write(json.dumps({"type": "correction", "id": "x98", "target": ann["id"], "field": "subtools",
                             "new": ["git", token], "author": "old-tool"}) + "\n")
    h, evs = _load(docker_session)
    assert validate_session(h, evs) == []
    blob = json.dumps(export_sft(h, evs)) + json.dumps(export_preferences(h, evs))
    assert token not in blob
