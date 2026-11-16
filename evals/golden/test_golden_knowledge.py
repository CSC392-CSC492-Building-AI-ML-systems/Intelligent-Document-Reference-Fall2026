"""Golden sessions through Group 6's search and Q&A (KAN-125), against a committed expected output.

    golden .cast -> import + scrub -> rule annotation -> session files in the shared event format
                 -> knowledge/ (the adapter the product uses) -> search, how_did_i_fix,
                    get_file_history and ask with no model

test_golden.py stops at the training records and checks search through an older conversion
(contracts.group6). This file reads the same sessions the way the dashboard, the MCP servers and
the hint API read them, so a change in capture, annotation or search that alters what a user would
be shown fails here.

The docker session is one of the three because it has a file edit; the golden recording has none.
Scores are left out of the expected output: they are floats and say nothing a reader would see.

Regenerate after an intended change, then review the diff:
    GOLDEN_UPDATE=1 pytest evals/golden/test_golden_knowledge.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from capture.live import import_cast
from contracts import dumps_session, validate_session
from contracts.fixtures import load_sessions
from understanding.modelio import Guarded
from understanding.modelio.rules import RuleAnnotator
from understanding.streaming import annotate_session

pytest.importorskip("pydantic", reason="Group 6's search needs pydantic")

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
GOLDEN = ROOT / "data" / "samples" / "golden"
EXPECTED = GOLDEN / "expected" / "knowledge.json"
UPDATE = os.environ.get("GOLDEN_UPDATE") == "1"
PLANTED = ["dana", "web-01.corp.internal", "Zq8v!R2mLx7Tn"]  # values in the golden cast that must never come out
OTHER_SESSIONS = ("mock-docker-build", "mock-python-venv")

SEARCHES = ["nginx emerg invalid parameter", "docker build failed", "externally managed environment"]
ERRORS = ['nginx: [emerg] invalid parameter "root"', "error: externally-managed-environment"]
# The golden recording changes the nginx file with sed, which capture does not record as a file edit, so its
# history is empty. That is the current behaviour, written down, not a claim that it is right.
FILES = ["Dockerfile", "/etc/nginx/sites-available/default"]
QUESTIONS = ["why did the nginx config test fail?", "how did I get the docker build to pass?"]


def write_sessions(folder: Path) -> list[str]:
    """The golden recording and two more sessions, annotated by the rule model, one file each. Returns their ids."""
    cast = (GOLDEN / "nginx-fix.cast").read_text(encoding="utf-8")
    header, events, _, _ = import_cast(cast, source="golden", consent="synthetic", license="CC0-1.0")
    sessions = {header["id"]: (header, events)}
    fixtures = load_sessions()
    for sid in OTHER_SESSIONS:  # stripped to what capture produces, so the annotations are the rule model's too
        h, evs = fixtures[sid]
        sessions[sid] = (h, [e for e in evs if e["type"] in ("command", "file_edit", "resize")])
    for sid, (h, evs) in sessions.items():
        annotations, _ = annotate_session(Guarded(RuleAnnotator()), h, evs)
        assert validate_session(h, evs + annotations) == []
        (folder / f"{sid}.events.jsonl").write_text(dumps_session(h, evs + annotations), encoding="utf-8")
    return list(sessions)


def shown(hit) -> dict:
    """What a user is shown for one result, without the score."""
    m = hit.metadata
    row = {"id": hit.record_id, "kind": hit.source}
    row.update({k: m[k] for k in ("command", "exit_code", "path") if m.get(k) is not None})
    if m.get("tags"):
        row["tags"] = sorted(m["tags"])
    row["excerpt"] = " ".join(hit.excerpt.split())
    return row


def through_knowledge(folder: Path) -> tuple[dict, list]:
    """What each tool shows for the sessions in the folder, and the events the adapter loaded."""
    knowledge = ROOT / "knowledge"
    sys.path.insert(0, str(knowledge))
    try:
        from agent.ask import ask
        from agent.knowledge import Knowledge
        from sessions.adapter import load_events
        from sessions.tools import SessionTools
    finally:
        sys.path.remove(str(knowledge))
    events = load_events(folder)
    tools = SessionTools(events)
    out: dict = {"events_loaded": len(events), "search_events": {}, "how_did_i_fix": {}, "get_file_history": {}, "ask": {}}
    for query in SEARCHES:
        out["search_events"][query] = [shown(h) for h in tools.search_events(query, k=5)]
    for error in ERRORS:
        fix = tools.how_did_i_fix(error)
        out["how_did_i_fix"][error] = fix and {"mistake": shown(fix.mistake), "steps": [shown(s) for s in fix.steps],
                                               "success": shown(fix.success)}
    for path in FILES:
        out["get_file_history"][path] = [shown(h) for h in tools.get_file_history(path)]
    both = Knowledge(":memory:", None, events, None)  # no documents and no embedding model: keyword search only
    for question in QUESTIONS:
        answer = ask(both, question)
        out["ask"][question] = {"answered_by": answer.answered_by, "text": answer.text,
                                "citations": [c.record_id for c in answer.citations]}
    return out, events


@pytest.fixture(scope="module")
def loaded(tmp_path_factory):
    folder = tmp_path_factory.mktemp("golden-sessions")
    ids = write_sessions(folder)
    out, events = through_knowledge(folder)
    return ids, out, events


@pytest.fixture(scope="module")
def result(loaded):
    ids, out, _ = loaded
    return ids, out


def test_search_and_answers_match_golden(result):
    text = json.dumps(result[1], indent=2, ensure_ascii=False) + "\n"
    if UPDATE:
        EXPECTED.write_bytes(text.encode("utf-8"))
    assert EXPECTED.exists(), "missing knowledge.json: run GOLDEN_UPDATE=1 pytest evals/golden/test_golden_knowledge.py"
    assert text == EXPECTED.read_bytes().decode("utf-8").replace("\r\n", "\n"), \
        "what search shows for the golden sessions changed; if intended, regenerate and review the diff"


def test_every_tool_finds_what_the_recording_shows(result):
    """The expected file could be regenerated wrong, so the facts a person can check in the recording are stated here."""
    ids, out = result
    golden_id = ids[0]
    top = out["search_events"]["nginx emerg invalid parameter"][0]
    assert top["id"].startswith(golden_id + "#") and "mistake" in top["tags"]  # an imported command has no exit code
    fix = out["how_did_i_fix"]['nginx: [emerg] invalid parameter "root"']
    assert fix and "sed -i" in json.dumps(fix["steps"] + [fix["success"]])
    history = out["get_file_history"]["Dockerfile"]
    assert history and history[0]["kind"] == "file_edit" and history[0]["id"].startswith("mock-docker-build#")
    assert out["how_did_i_fix"]["error: externally-managed-environment"] is not None
    # Cited, not necessarily first: with keyword search and the rule model's summaries, an unrelated edit described
    # as a "config file" currently ranks above the failure for this question.
    answer = out["ask"]["why did the nginx config test fail?"]
    assert answer["answered_by"] == "search" and top["id"] in answer["citations"]


def test_each_event_is_loaded_once(loaded):
    ids, out, events = loaded
    assert len(events) == len({e.id for e in events}), "the adapter loaded an event more than once"
    assert out["events_loaded"] == len(events) > 0 and {e.id.split("#")[0] for e in events} <= set(ids)


def test_no_planted_value_reaches_search(result):
    text = json.dumps(result[1], ensure_ascii=False)
    for value in PLANTED:
        assert value not in text, "a planted value from the golden recording came out of search"
