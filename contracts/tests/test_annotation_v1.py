"""events-v1 annotations are Group 2's AnnotationStandard v1.0 records (KAN-37 / KAN-102)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from contracts.annotation_v1 import command_order, from_standard, goal_tree, to_standard
from contracts.events import MISTAKES, RESULTS, validate_session
from contracts.fixtures import load_sessions

ROOT = Path(__file__).resolve().parents[2]
GROUP2_SCHEMA = ROOT / "understanding" / "tagging" / "schema" / "annotation_v1.schema.json"

# The two examples published in Group 2's schema (AnnotationStandard v1.0).
STANDARD_EXAMPLES = [
    {"schema_version": "1.0", "recording_id": "1727009412", "idx": 2, "goal": "Install the asciinema package with apt",
     "tool": "apt", "subtools": ["sudo"], "result": "success", "mistake": "none", "secrets": ["password_prompt"],
     "summary": "User installs asciinema package using sudo apt", "depth": 0},
    {"schema_version": "1.0", "recording_id": "rene.annotated1", "idx": 1,
     "goal": "Build and run the deerhacks-backend Go server", "tool": "go", "subtools": ["cd"], "result": "partial",
     "mistake": "environment", "mistake_note": "go run main.go fails with \"Error loading .env file\""},
]


def _session(n_cmds: int) -> tuple[dict, list[dict]]:
    header = {"type": "session", "schema": "events-v1", "id": "rec1", "origin": "mock", "provenance": {"source": "t"},
              "redaction": {"version": "x", "replaced": {}}}
    cmds = [{"type": "command", "id": f"c{i}", "t": float(i), "t_end": i + 0.5, "duration": 0.5, "command": "ls",
             "cwd": "/", "exit_code": 0, "output": ""} for i in range(n_cmds)]
    return header, cmds


@pytest.mark.parametrize("record", STANDARD_EXAMPLES, ids=["apt", "go"])
def test_group2_examples_round_trip(record):
    header, cmds = _session(3)
    ann = from_standard(record, cmds, ann_id="a1", model="model-1")
    assert validate_session(header, cmds + [ann]) == []
    back = to_standard("rec1", ann, cmds)
    assert back["idx"] == record["idx"] and back["event_id"] == f"rec1#c{record['idx']}"
    for k, v in record.items():
        if k not in ("recording_id",):
            assert back[k] == v, k


def test_every_fixture_annotation_converts_both_ways():
    n_edits = 0
    for sid, (header, evs) in load_sessions().items():
        edits = {e["id"]: e for e in evs if e["type"] == "file_edit"}
        for a in (e for e in evs if e["type"] == "annotation"):
            rec = to_standard(sid, a, evs)
            if a["target"] in edits:  # labelled by the command that made the edit; event_id keeps the edit
                n_edits += 1
                assert command_order(evs)[rec["idx"]] == edits[a["target"]]["command_id"]
                assert rec["event_id"] == f"{sid}#{a['target']}"
            again = from_standard(rec, evs, ann_id=a["id"], model=a.get("model"))
            assert {k: again[k] for k in again} == {k: a[k] for k in again}, (sid, a["id"])
    assert n_edits >= 5  # mock-nginx-port#a6 -> f5 and the others the second review found


def test_wrong_types_are_rejected_not_returned():
    """N3: from_standard validates the whole annotation, types included."""
    _, cmds = _session(1)
    bad = {"idx": 0, "goal": 17, "tool": [], "result": {}, "mistake": False, "depth": "bad"}
    with pytest.raises(ValueError):
        from_standard(bad, cmds, ann_id="a1")
    with pytest.raises(ValueError, match="idx"):
        from_standard({"idx": "0", "goal": "g", "tool": "ls", "result": "success", "mistake": "none"}, cmds, ann_id="a1")
    with pytest.raises(ValueError, match="event_id"):
        from_standard({"idx": 0, "event_id": 5, "goal": "g", "tool": "ls", "result": "success", "mistake": "none"},
                      cmds, ann_id="a1")


def test_bad_records_are_rejected():
    _, cmds = _session(2)
    with pytest.raises(ValueError, match="missing"):
        from_standard({"idx": 0, "goal": "g"}, cmds, ann_id="a1")
    with pytest.raises(ValueError, match="out of range"):
        from_standard({"idx": 5, "goal": "g", "tool": "ls", "result": "success", "mistake": "none"}, cmds, ann_id="a1")
    with pytest.raises(ValueError, match="mistake"):
        from_standard({"idx": 0, "goal": "g", "tool": "ls", "result": "success", "mistake": "oops"}, cmds, ann_id="a1")


def test_goal_tree_from_depth():
    anns = [{"id": f"a{i}", "goal": g, "depth": d} for i, (g, d) in enumerate(
        [("Deploy", 0), ("Fix the build", -1), ("Rebuild", 1), ("Ship", 0), ("Done", 1), ("New task", 0)])]
    nodes, node_of = goal_tree(anns)
    by = {n["id"]: n for n in nodes}
    assert by[node_of["a1"]]["parent"] == node_of["a0"]  # -1 opens a subgoal
    assert node_of["a2"] == node_of["a1"]  # 1 finishes the subgoal (this event is in it)
    assert node_of["a3"] == node_of["a0"]  # back in the top-level goal
    assert by[node_of["a5"]]["parent"] is None and node_of["a5"] != node_of["a0"]  # the task closed: new root


def test_enums_match_group2_schema_when_present():
    if not GROUP2_SCHEMA.exists():
        pytest.skip("Group 2's tagging schema is not in this checkout yet (PR #7)")
    schema = json.loads(GROUP2_SCHEMA.read_text(encoding="utf-8"))
    assert tuple(schema["properties"]["mistake"]["enum"]) == MISTAKES
    assert set(schema["properties"]["result"]["enum"]) == RESULTS
    jsonschema = pytest.importorskip("jsonschema")
    header, cmds = _session(3)
    for record in STANDARD_EXAMPLES:
        ann = from_standard(record, cmds, ann_id="a1")
        rec = to_standard("rec1", ann, cmds)
        rec.pop("event_id")  # optional in Group 2's schema, fine either way
        jsonschema.validate(rec, schema)


def test_huge_depth_closes_only_what_is_open():
    """N6: depth 10**12 is valid; closing it costs no more than the tree is deep."""
    import time

    t0 = time.perf_counter()
    nodes, node_of = goal_tree([{"id": "a1", "goal": "g", "depth": -1}, {"id": "a2", "goal": "h", "depth": 10 ** 12},
                                {"id": "a3", "goal": "next", "depth": 0}])
    assert time.perf_counter() - t0 < 1.0
    assert len(nodes) == 2 and node_of["a3"] == "g2" and nodes[1]["parent"] is None
