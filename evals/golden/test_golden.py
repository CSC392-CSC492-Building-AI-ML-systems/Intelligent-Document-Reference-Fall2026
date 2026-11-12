"""Integration test (KAN-109): golden sessions through every stage, against committed expected outputs.

    .cast -> import + scrub -> streaming annotation (rule model) -> post-mortem
          -> canonical procedure -> automation script -> training records
    + two more sessions (the docker and venv test sessions, re-annotated) through the same stages
    + every session through Group 6's search tools (knowledge/sessions) via contracts.group6

Not covered yet: Model 1 (understanding/tagging) instead of the rule annotator,
and real recordings (they aren't in the repo); see docs/handover-analysis.md.

Regenerate after an intended change, then review the diff:
    GOLDEN_UPDATE=1 pytest evals/golden/test_golden.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from capture.live import import_cast
from contracts import dumps_session, validate_session
from artifacts.generate import to_script
from artifacts.postmortem import postmortems, render_markdown
from understanding.procedures import canonical_procedure, make_run
from understanding.modelio import Guarded, Logged
from understanding.modelio.rules import RuleAnnotator
from understanding.streaming import annotate_session
from artifacts.trainrec import export_preferences, export_sft, validate_record
from contracts.fixtures import load_sessions

HERE = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir()) / "data" / "samples" / "golden"
EXPECTED = HERE / "expected"  # recordings may only live under data/samples (.gitignore)
UPDATE = os.environ.get("GOLDEN_UPDATE") == "1"
PLANTED = ["dana", "web-01.corp.internal", "Zq8v!R2mLx7Tn"]  # values in the golden cast that must never come out
OTHER_SESSIONS = ("mock-docker-build", "mock-python-venv")


def _other_sessions() -> dict[str, tuple[dict, list[dict]]]:
    """Two more sessions, stripped to what capture produces and annotated by the same rule model."""
    out = {}
    fixtures = load_sessions()
    for sid in OTHER_SESSIONS:
        h, evs = fixtures[sid]
        base = [e for e in evs if e["type"] in ("command", "file_edit", "resize")]
        anns, _ = annotate_session(Guarded(RuleAnnotator()), h, base)
        out[sid] = (h, base + anns)
    return out


def _summary(sessions: dict[str, tuple[dict, list[dict]]]) -> str:
    rows = {}
    for sid, (h, evs) in sessions.items():
        assert validate_session(h, evs) == []
        rows[sid] = {
            "incidents": [{"status": r["status"], "title": r["title"], "evidence": r["evidence"]} for r in postmortems(h, evs)],
            "procedure": [p.get("command") or f"edit {p.get('path')}" for p in canonical_procedure([make_run(h, evs)])],
            "records": len(export_sft(h, evs)),
        }
    return json.dumps(rows, indent=2, ensure_ascii=False) + "\n"


def run_pipeline() -> dict[str, str]:
    cast = (HERE / "nginx-fix.cast").read_text(encoding="utf-8")
    header, events, clean_cast, _ = import_cast(cast, source="golden", consent="synthetic", license="CC0-1.0")
    log: list = []
    anns, _ = annotate_session(Logged(Guarded(RuleAnnotator()), log), header, events)
    session = events + anns
    assert validate_session(header, session) == []
    reports = postmortems(header, session)
    proc = canonical_procedure([make_run(header, session)])
    records = export_sft(header, session) + export_preferences(header, session)
    assert all(validate_record(r) == [] for r in records)
    return {
        "session.events.jsonl": dumps_session(header, session),
        "clean.cast": clean_cast,
        "postmortem.md": "\n".join(render_markdown(r) for r in reports),
        "procedure.json": json.dumps(proc, indent=2, ensure_ascii=False) + "\n",
        "script.sh": to_script(proc, "Golden: nginx port fix"),
        "records.jsonl": "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records),
        "model_log.json": json.dumps([{k: v for k, v in x.items() if k != "ms"} for x in log], indent=1) + "\n",
        "sessions.summary.json": _summary(_other_sessions()),
    }


OUTPUTS = run_pipeline()


@pytest.mark.parametrize("name", sorted(OUTPUTS))
def test_stage_matches_golden(name):
    path = EXPECTED / name
    if UPDATE:
        EXPECTED.mkdir(parents=True, exist_ok=True)
        path.write_bytes(OUTPUTS[name].encode("utf-8"))
    assert path.exists(), f"missing golden file {name}: run GOLDEN_UPDATE=1 pytest evals/golden/test_golden.py"
    assert OUTPUTS[name] == path.read_bytes().decode("utf-8"), f"{name} changed; if intended, regenerate and review the diff"


def test_no_planted_value_in_any_stage():
    for name, text in OUTPUTS.items():
        for v in PLANTED:
            assert v not in text, f"planted value leaked into {name}"


def test_pipeline_finds_the_incident_and_the_fix():
    pm = OUTPUTS["postmortem.md"]
    assert "**Status:** resolved" in pm and "[emerg]" in pm and "sed -i" in pm
    script = OUTPUTS["script.sh"]
    assert "sed -i" in script and "systemctl reload nginx" in script
    assert script.count("sh_run 'sudo nginx -t'") == 1  # only the passing test, not the failed one


def test_search_finds_the_fix_across_sessions(tmp_path):
    """Group 6's own tools on these sessions: search finds the failure, how_did_i_fix finds the sed fix."""
    import sys

    pytest.importorskip("pydantic")
    knowledge = Path(HERE).parents[2] / "knowledge"
    if not (knowledge / "sessions" / "tools.py").exists():
        pytest.skip("knowledge/ (Group 6) is not in this checkout")
    sys.path.insert(0, str(knowledge))
    try:
        from sessions.mock import load_sessions as g6_load
        from sessions.tools import SessionTools
    except ImportError as e:
        pytest.skip(f"Group 6's dependencies are not installed: {e}")
    finally:
        sys.path.remove(str(knowledge))
    from capture.live import import_cast as _imp
    from contracts.group6 import to_group6

    cast = (HERE / "nginx-fix.cast").read_text(encoding="utf-8")
    header, events, _, _ = _imp(cast, source="golden", consent="synthetic", license="CC0-1.0")
    anns, _ = annotate_session(Guarded(RuleAnnotator()), header, events)
    sessions = {header["id"]: (header, events + anns), **_other_sessions()}
    (tmp_path / "sessions").mkdir()
    for sid, (h, evs) in sessions.items():
        g6, dropped = to_group6(h, evs)
        annotated = {e["target"] for e in evs if e["type"] == "annotation"}
        assert not set(dropped) & annotated  # only untagged imported commands (cd) have no exit code to send
        (tmp_path / "sessions" / f"{sid}.json").write_text(json.dumps(g6), encoding="utf-8")
    tools = SessionTools(g6_load(tmp_path))
    hits = tools.search_events("nginx emerg invalid parameter")
    assert hits and hits[0].record_id.startswith(header["id"] + "#")
    fix = tools.how_did_i_fix('nginx: [emerg] invalid parameter "root"')
    assert fix is not None and "sed -i" in " ".join(h.excerpt for h in fix.steps + [fix.success])
    assert all(v not in json.dumps([h.model_dump() for h in hits]) for v in PLANTED)
