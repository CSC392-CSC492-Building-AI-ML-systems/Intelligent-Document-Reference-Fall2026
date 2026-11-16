"""One review correction reaches every later stage (KAN-138).

The golden nginx recording is imported, scrubbed and annotated by the rule model, as
in evals/golden. A reviewer then makes one correction with ``understanding.review``:
the first annotation's goal, "Use nginx", becomes what the person was really doing.
That annotation opens the session's goal, so the correction renames the whole task.
Each later stage runs from the session file, the way a user runs it, before and
after the correction:

* post-mortem (``python -m artifacts.postmortem``): the incident is titled with the corrected goal;
* search (knowledge/sessions, Group 6): the events are found by words only the corrected goal has;
* ``generate_runbook``: a runbook exists for the corrected goal, with the fix in it;
* training export (``python -m artifacts.trainrec export``): the record carries the corrected
  goal and a preference pair against the model's label, and both keep the reviewer's handle.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from capture.live import import_cast
from contracts import dumps_session, loads_session, validate_session
from understanding.modelio import Guarded
from understanding.modelio.rules import RuleAnnotator
from understanding.streaming import annotate_session

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
GOLDEN = REPO / "data" / "samples" / "golden" / "nginx-fix.cast"
MODEL_GOAL = "Use nginx"
CORRECTED_GOAL = "Repair the reverse proxy config"
AUTHOR = "reviewer-ana"


def cli(*args):
    r = subprocess.run([sys.executable, "-m", *args], capture_output=True, text=True, timeout=120,
                       env={**os.environ, "PYTHONPATH": str(REPO)}, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r.stdout


def knowledge_tools():
    """Group 6's session tools, imported the way evals/golden does it."""
    knowledge = REPO / "knowledge"
    if not (knowledge / "sessions" / "tools.py").exists():
        pytest.skip("knowledge/ (Group 6) is not in this checkout")
    sys.path.insert(0, str(knowledge))
    try:
        from sessions.adapter import load_event_sessions
        from sessions.tools import SessionTools
    except ImportError as e:
        pytest.skip(f"Group 6's dependencies are not installed: {e}")
    finally:
        sys.path.remove(str(knowledge))
    return load_event_sessions, SessionTools


def outputs(sessions: Path, session: Path, tmp_path: Path, tag: str) -> dict:
    """What every later stage makes of the session as it is on disk now."""
    load_event_sessions, SessionTools = knowledge_tools()
    tools = SessionTools(load_event_sessions(sessions))
    hits = tools.search_events("repair reverse proxy config", k=5)
    records = tmp_path / f"records-{tag}.jsonl"
    cli("artifacts.trainrec", "export", str(sessions), "-o", str(records))
    return {
        "postmortem": json.loads(cli("artifacts.postmortem", str(session), "--json")),
        "hits": [(h.record_id, tools.by_id[h.record_id].goal_path) for h in hits],
        "runbook": tools.generate_runbook(CORRECTED_GOAL),
        "records": [json.loads(line) for line in records.read_text(encoding="utf-8").splitlines() if line.strip()],
    }


def test_one_correction_changes_postmortem_search_runbook_and_training_export(tmp_path):
    header, events, _, _ = import_cast(GOLDEN.read_text(encoding="utf-8"), source="golden", consent="synthetic",
                                       license="CC0-1.0")
    anns, _ = annotate_session(Guarded(RuleAnnotator()), header, events)
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    session = sessions / "nginx.events.jsonl"
    session.write_text(dumps_session(header, events + anns), encoding="utf-8")
    first = anns[0]
    assert first["goal"] == MODEL_GOAL and first["depth"] == 0

    before = outputs(sessions, session, tmp_path, "before")
    assert [r["title"] for r in before["postmortem"]] == [f"Incident: {MODEL_GOAL}"]
    assert all(CORRECTED_GOAL not in goals for _, goals in before["hits"])
    assert before["runbook"] is None
    assert not [r for r in before["records"] if r["kind"] == "preference"]

    # the reviewer's one correction, made with the review tool
    cli("understanding.review", "correct", str(session), first["id"], "--author", AUTHOR,
        "--set", f"goal={CORRECTED_GOAL}")
    h, evs = loads_session(session.read_text(encoding="utf-8"))
    assert validate_session(h, evs) == []
    corrections = [e for e in evs if e["type"] == "correction"]
    assert [(c["target"], c["field"], c["old"], c["new"], c["author"]) for c in corrections] == [
        (first["id"], "goal", MODEL_GOAL, CORRECTED_GOAL, AUTHOR)]

    after = outputs(sessions, session, tmp_path, "after")
    # post-mortem: the incident is named after what the person was really doing
    assert [r["title"] for r in after["postmortem"]] == [f"Incident: {CORRECTED_GOAL}"]
    assert [r["evidence"] for r in after["postmortem"]] == [r["evidence"] for r in before["postmortem"]]
    # search: the session's events now sit under the corrected goal and are found by its words
    assert after["hits"] and all(record_id.startswith(header["id"] + "#") for record_id, _ in after["hits"])
    assert all(CORRECTED_GOAL in goals for _, goals in after["hits"])
    # runbook: the corrected goal has one, with the fix and without the failed attempt
    runbook = after["runbook"]
    assert runbook is not None and runbook.goal == CORRECTED_GOAL
    assert "sed -i" in runbook.text and "systemctl reload nginx" in runbook.text
    assert first["result"] == "failure"  # the first `nginx -t`, which the fix is for
    assert f"{header['id']}#{first['target']}" not in runbook.sources
    # training export: the corrected label, a preference against the model's, and who made it
    sft = {r["provenance"]["annotation"]: r for r in after["records"] if r["kind"] == "sft"}
    assert sft[first["id"]]["output"]["goal"] == CORRECTED_GOAL
    assert sft[first["id"]]["provenance"]["label_source"] == "human-corrected"
    assert sft[first["id"]]["provenance"]["correction_authors"] == [AUTHOR]
    untouched = [r for a, r in sft.items() if a != first["id"]]
    assert untouched and all(r["provenance"]["correction_authors"] == [] for r in untouched)
    prefs = [r for r in after["records"] if r["kind"] == "preference"]
    assert [(p["chosen"]["goal"], p["rejected"]["goal"], p["provenance"]["correction_authors"]) for p in prefs] == [
        (CORRECTED_GOAL, MODEL_GOAL, [AUTHOR])]
