"""Contract tests against the other groups' real readers (KAN-108, audit F34).

Each check runs the other group's own code when it is in the checkout and
its dependencies are installed, and skips (saying why) otherwise; CI for the
pipeline folders installs them (see .github/workflows/pipeline-tests.yml).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from contracts.fixtures import load_sessions
from contracts.group6 import to_group6

ROOT = Path(__file__).resolve().parents[2]
SESSIONS = load_sessions()


def test_group6_sessions_load_in_group6s_own_loader(tmp_path):
    """Group 6's search and tools read every schema-v1 session through the adapter."""
    pytest.importorskip("pydantic")
    if not (ROOT / "knowledge" / "sessions" / "mock.py").exists():
        pytest.skip("knowledge/ (Group 6) is not in this checkout")
    sys.path.insert(0, str(ROOT / "knowledge"))
    try:
        from sessions.mock import load_sessions as g6_load
    except ImportError as e:
        pytest.skip(f"Group 6's dependencies are not installed: {e}")
    finally:
        sys.path.remove(str(ROOT / "knowledge"))
    (tmp_path / "sessions").mkdir()
    total = 0
    for sid, (h, evs) in SESSIONS.items():
        g6, dropped = to_group6(h, evs)
        assert dropped == []
        (tmp_path / "sessions" / f"{sid}.json").write_text(json.dumps(g6), encoding="utf-8")
        total += len(g6["events"])
    loaded = g6_load(tmp_path)
    assert len(loaded) == total > 0
    mistakes = [e for e in loaded if "mistake" in e.tags]
    assert mistakes and all(e.notes.get("mistakeReason") for e in mistakes)
    nginx = [e for e in loaded if e.session_id == "mock-nginx-port"]
    assert all(e.goal_path[0] == "Serve the site on port 8080 instead of 80" for e in nginx if e.goal_path != ["(untagged)"])
    assert all(e.to_record().text for e in loaded)  # what their index stores


def test_group6_adapter_without_their_code():
    for sid, (h, evs) in SESSIONS.items():
        g6, dropped = to_group6(h, evs)
        assert g6["session_id"] == sid and not dropped
        ids = [e["id"] for e in g6["events"]]
        assert len(ids) == len(set(ids)) and all(i.startswith(sid + "#") for i in ids)
        assert [e["ts"] for e in g6["events"]] == sorted(e["ts"] for e in g6["events"])


def test_imported_unknown_exit_codes_follow_the_annotation_or_are_dropped():
    h, evs = SESSIONS["mock-python-venv"]
    evs = [dict(e, exit_code=None) if e["type"] == "command" else e for e in evs]
    g6, dropped = to_group6(h, evs)
    by_cmd = {e["command"]: e for e in g6["events"] if e["kind"] == "command"}
    assert by_cmd["pip install -r requirements.txt"]["exit_code"] in (0, 1)
    assert "cd ~/projects/report-tool" not in by_cmd and dropped  # no annotation, no result: left out


def test_group2_schema_accepts_our_annotations():
    """Group 2's AnnotationStandard JSON Schema (understanding/tagging) on every fixture annotation."""
    schema_path = ROOT / "understanding" / "tagging" / "schema" / "annotation_v1.schema.json"
    if not schema_path.exists():
        pytest.skip("Group 2's tagging schema is not in this checkout yet (PR #7)")
    jsonschema = pytest.importorskip("jsonschema")
    from contracts.annotation_v1 import to_standard

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    n = 0
    for sid, (h, evs) in SESSIONS.items():
        cmds = {e["id"] for e in evs if e["type"] == "command"}
        for a in evs:
            if a["type"] == "annotation" and a["target"] in cmds:
                jsonschema.validate(to_standard(sid, a, evs), schema)
                n += 1
    assert n > 0


def test_router_client_task_names():
    """Model calls in this pipeline map onto the router's task names (runtime/model_router, KAN-9)."""
    router = pytest.importorskip("understanding.modelio.router", reason="the router adapter arrives with KAN-41")
    ROUTER_TASKS, RouterModel = router.ROUTER_TASKS, router.RouterModel

    assert set(ROUTER_TASKS) >= {"annotate", "summarize", "answer"}
    if not (ROOT / "runtime" / "model_router" / "client.py").exists():
        pytest.skip("runtime/model_router is not in this checkout")

    class FakeClient:
        def __init__(self):
            self.calls = []

        def complete(self, messages, task=None, local_only=False, **kw):
            self.calls.append((task, messages))
            return '{"goal": "g", "tool": "ls", "result": "success", "mistake": "none"}'

    fake = FakeClient()
    m = RouterModel(fake)
    assert "success" in m.complete("annotate", ["s#c1"], "prompt text")
    assert fake.calls[0][0] == ROUTER_TASKS["annotate"]
