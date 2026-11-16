"""The adapter from the shared event format to the session tools (KAN-91).

tests/data/sessions/ holds synthetic sessions in that format. test_files_follow_the_shared_contract
checks them against contracts/events.py once that module is on main.
"""
import asyncio
import json
import shutil
import sys
from pathlib import Path

import pytest

from search.records import Record
from sessions.adapter import (adapt, corrected_annotations, goal_paths, load_event_sessions, load_events, read_session,
                              resolve_session_dir)
from sessions.mock import load_sessions
from sessions.server import build_server
from sessions.tools import SessionTools, only_looks, same_file

DATA = Path(__file__).parent / "data" / "sessions"
USABLE = ["deploy", "imported", "untagged"]


@pytest.fixture(scope="module")
def events():
    return load_event_sessions(DATA)


@pytest.fixture(scope="module")
def tools(events):
    return SessionTools(events)


def by_id(events, event_id):
    return next(e for e in events if e.id == event_id)


def test_files_follow_the_shared_contract():
    sys.path.insert(0, str(Path(__file__).parents[2]))
    contract = pytest.importorskip("contracts.events", reason="contracts/events.py is not on this branch yet")
    for name in ["deploy", "imported"]:
        header, body = contract.loads_session((DATA / f"{name}.events.jsonl").read_text(encoding="utf-8"))
        assert contract.validate_session(header, body) == []


def test_only_scrubbed_sessions_of_this_schema_are_loaded(events):
    assert {e.session_id for e in events} == {f"test-{name}" for name in USABLE}
    assert read_session(DATA / "not-scrubbed.events.jsonl") is None
    assert read_session(DATA / "other-schema.events.jsonl") is None


def test_an_unscrubbed_session_can_never_reach_the_index(tools):
    assert tools.search_events("must-never-be-indexed", k=50) == [] or all(
        "must-never-be-indexed" not in h.excerpt for h in tools.search_events("must-never-be-indexed", k=50))


def test_a_broken_line_loses_that_line_only(events):
    assert [e.id for e in events if e.session_id == "test-untagged"] == [
        "test-untagged#c1", "test-untagged#c2", "test-untagged#c3"]


def test_commands_and_edits_become_events_with_evidence_ids(events):
    command = by_id(events, "test-deploy#c6")
    assert command.kind == "command" and command.command == "sudo nginx -t" and command.exit_code == 1
    assert command.cwd == "/etc/nginx" and "invalid parameter" in command.output_tail
    edit = by_id(events, "test-deploy#f4")
    assert edit.kind == "file_edit" and edit.path == "/etc/nginx/sites-available/default" and "+listen 8080" in edit.diff
    assert not [e for e in events if e.id.endswith(("#r17", "#a2", "#w8", "#x18"))]  # the rest aren't events to search


def test_time_is_the_session_start_plus_the_event_offset(events):
    assert by_id(events, "test-deploy#c6").ts.isoformat() == "2026-10-20T15:00:34+00:00"
    assert by_id(events, "test-untagged#c3").ts.isoformat() == "1970-01-01T00:00:10+00:00"  # no known start


def test_annotations_become_tags_and_notes(events):
    failed = by_id(events, "test-deploy#c6")
    assert failed.tags == ["mistake", "successFailure"]
    assert failed.notes["mistake"] == "typo"
    assert failed.notes["mistakeReason"] == "Config test fails: missing semicolon on the listen line."  # no note, so the summary
    assert by_id(events, "test-deploy#f4").notes["mistakeReason"] == "Deleted the semicolon while changing the port."
    assert failed.is_mistake and not failed.is_success
    worked = by_id(events, "test-deploy#c12")
    assert worked.tags == ["successResult"] and worked.is_success and not worked.is_mistake
    assert by_id(events, "test-deploy#f4").tags == ["mistake", "successUnknown"]


def test_a_correction_overrides_the_annotation(events):
    assert by_id(events, "test-deploy#f4").notes["summary"] == "Changed the port to 8080 but deleted the semicolon."
    assert by_id(events, "test-deploy#c12").notes["goal"] == "Check the config again"


def test_corrections_to_unknown_annotations_are_ignored():
    body = [{"type": "annotation", "id": "a", "target": "c", "goal": "g"},
            {"type": "correction", "id": "x", "target": "missing", "field": "goal", "new": "n"}]
    assert corrected_annotations(body)["a"]["goal"] == "g"


def test_goal_paths_follow_the_depth_transitions():
    steps = [("a", "Deploy", 0), ("b", "Look around", 0), ("c", "Configure TLS", -1), ("d", "Test it", 0),
             ("e", "Reload", 1), ("f", "Check the site", 0), ("g", "Done", 1), ("h", "Next task", 0)]
    paths = goal_paths({i: {"id": i, "goal": goal, "depth": depth} for i, goal, depth in steps})
    assert paths["a"] == paths["b"] == ["Deploy"]
    assert paths["c"] == paths["d"] == paths["e"] == ["Deploy", "Configure TLS"]  # e closes the subgoal it's in
    assert paths["f"] == paths["g"] == ["Deploy"]  # g closes the top-level goal
    assert paths["h"] == ["Next task"]  # so the next annotation opens a new one


@pytest.mark.parametrize("depth", [None, "2", True, 99])
def test_goal_paths_survive_odd_depths(depth):
    annotations = {"a": {"id": "a", "goal": "A", "depth": depth}, "b": {"id": "b", "goal": "B"}}
    assert goal_paths(annotations)["a"] == ["A"]


def test_goal_paths_match_the_shared_contract():
    sys.path.insert(0, str(Path(__file__).parents[2]))
    shared = pytest.importorskip("contracts.annotation_v1", reason="contracts/annotation_v1.py is not on this branch yet")
    depths = [0, -1, 0, -1, 2, 0, 1, 0, -1, 5, 0]
    annotations = [{"id": f"a{n}", "goal": f"goal {n}", "depth": d} for n, d in enumerate(depths)]
    nodes, node_of = shared.goal_tree(annotations)
    by_id_ = {n["id"]: n for n in nodes}

    def path(node_id):
        node = by_id_[node_id]
        return (path(node["parent"]) if node["parent"] else []) + [node["goal"]]

    assert goal_paths({a["id"]: a for a in annotations}) == {a["id"]: path(node_of[a["id"]]) for a in annotations}


@pytest.mark.parametrize("value, mistake", [("none", False), ("typo", True), ("other", True), (None, False),
                                             (False, False), (True, True), ("", False)])
def test_none_is_not_a_mistake(value, mistake):
    header = {"id": "s", "started": None}
    body = [{"type": "command", "id": "c", "t": 1.0, "command": "ls", "exit_code": None},
            {"type": "annotation", "id": "a", "target": "c", "goal": "Look", "result": "success", "mistake": value}]
    [event] = adapt(header, body)
    assert event.is_mistake is mistake and ("mistake" in event.tags) is mistake


@pytest.mark.parametrize("signs, tag", [(["password_prompt"], "passwordPrompt"), (["credential_in_output"], "secret"),
                                         (["a_sign_added_later"], "secret")])
def test_secret_signs_keep_an_event_out_of_the_index(signs, tag):
    header = {"id": "s", "started": None}
    body = [{"type": "command", "id": "c", "t": 1.0, "command": "echo planted-secret-value", "exit_code": 0, "output": ""},
            {"type": "annotation", "id": "a", "target": "c", "goal": "g", "result": "success", "mistake": "none", "secrets": signs}]
    events = adapt(header, body)
    assert tag in events[0].tags
    assert SessionTools(events).search_events("planted-secret-value", k=5) == []


def test_an_edit_with_no_annotation_uses_its_commands():
    header = {"id": "s", "started": None}
    body = [{"type": "command", "id": "c", "t": 1.0, "command": "vim x", "exit_code": 0},
            {"type": "file_edit", "id": "f", "t": 1.0, "path": "/x", "diff": "d", "command_id": "c"},
            {"type": "annotation", "id": "a", "target": "c", "goal": "Edit x", "result": "success", "summary": "s"}]
    edit = next(e for e in adapt(header, body) if e.kind == "file_edit")
    assert edit.goal_path == ["Edit x"] and edit.tags == ["successResult"]


# -- the tools on real sessions ----------------------------------------------


def test_search_finds_real_events_by_output_and_annotation(tools):
    assert "test-deploy#c6" in [h.record_id for h in tools.search_events("invalid parameter root", k=3)]
    assert "test-deploy#c6" in [h.record_id for h in tools.search_events("deleted the semicolon while changing", k=3)]  # explanation
    assert "test-deploy#f10" in [h.record_id for h in tools.search_events("added the missing semicolon", k=3)]  # summary


def test_tags_filter_real_events(tools):
    hits = tools.search_events("nginx", tags=["mistake"], k=10)
    assert hits and all("mistake" in h.metadata["tags"] for h in hits)


def test_how_did_i_fix_on_a_tagged_session(tools):
    fix = tools.how_did_i_fix('nginx: [emerg] invalid parameter "root"', command="sudo nginx -t")
    assert fix.mistake.record_id == "test-deploy#c6"
    assert fix.success.record_id == "test-deploy#c12"
    assert [h.record_id for h in fix.steps] == ["test-deploy#f10"]


def test_how_did_i_fix_on_an_imported_session_with_no_exit_codes(tools):
    fix = tools.how_did_i_fix("make: *** No rule to make target 'deploy'.  Stop.", command="make deploy")
    assert fix.mistake.record_id == "test-imported#c1"
    assert fix.success.record_id == "test-imported#c3"
    assert [h.record_id for h in fix.steps] == ["test-imported#c2"]


def test_how_did_i_fix_on_an_untagged_session_uses_exit_codes(tools):
    fix = tools.how_did_i_fix("error: linker cc not found", command="cargo build")
    assert fix.mistake.record_id == "test-untagged#c1"
    assert fix.success.record_id == "test-untagged#c3"
    assert [h.record_id for h in fix.steps] == ["test-untagged#c2"]


@pytest.mark.parametrize("command, looks", [
    ("git status --short", True), ("sudo systemctl status nginx", True), ("ls -la", True), ("sudo cat /etc/hosts", True),
    ("kubectl get pods", True), ("git add app.py", False), ("sudo systemctl restart nginx", False), ("vim app.py", False),
    ("kubectl apply -f x.yaml", False), ("git", False), ("", False),
])
def test_only_looks(command, looks):
    assert only_looks(command) is looks


def test_a_command_that_only_looks_is_not_the_fix():
    header = {"id": "s", "started": None}
    body = [{"type": "command", "id": "c1", "t": 1.0, "command": "git pull", "exit_code": 1, "output": "merge conflict"},
            {"type": "annotation", "id": "a1", "target": "c1", "goal": "Update", "result": "failure", "mistake": "other"},
            {"type": "command", "id": "c2", "t": 2.0, "command": "git status", "exit_code": 0, "output": "both modified"},
            {"type": "annotation", "id": "a2", "target": "c2", "goal": "Look", "result": "success", "mistake": "none"},
            {"type": "command", "id": "c3", "t": 3.0, "command": "git add app.py", "exit_code": 0, "output": ""},
            {"type": "annotation", "id": "a3", "target": "c3", "goal": "Resolve", "result": "success", "mistake": "none"}]
    fix = SessionTools(adapt(header, body)).how_did_i_fix("merge conflict", command="git pull")
    assert fix.success.record_id == "s#c3" and [h.record_id for h in fix.steps] == ["s#c2"]


def test_a_command_with_an_unknown_exit_code_is_not_a_mistake_by_itself():
    header = {"id": "s", "started": None}
    [event] = adapt(header, [{"type": "command", "id": "c", "t": 1.0, "command": "ls", "exit_code": None}])
    assert not event.is_mistake and not event.is_success


def test_secret_tagged_real_events_are_never_returned(tools):
    hits = tools.search_events("ALTER USER app IDENTIFIED BY planted-secret-value", k=50)
    assert "test-deploy#c14" not in [h.record_id for h in hits]
    assert all("planted-secret-value" not in h.excerpt for h in hits)


def test_file_history_returns_real_diffs_newest_first(tools):
    hits = tools.get_file_history("/etc/nginx/sites-available/default")
    assert [h.record_id for h in hits] == ["test-deploy#f10", "test-deploy#f4"]
    assert "+listen 8080;" in hits[0].excerpt and "\n" in hits[0].excerpt
    assert hits[0].citation == "session test-deploy @ 15:00:38Z"


def test_file_history_accepts_a_bare_name_but_an_absolute_path_must_match(tools):
    assert len(tools.get_file_history("default")) == 2
    assert len(tools.get_file_history("sites-available/default")) == 2
    assert tools.get_file_history("/default") == []
    assert tools.get_file_history("efault") == []


def test_a_binary_edit_is_listed_without_a_diff(tools):
    [hit] = tools.get_file_history("/etc/app/logo.png")
    assert hit.excerpt.startswith("edit /etc/app/logo.png")


@pytest.mark.parametrize("recorded, wanted, same", [
    ("/home/<USER_1>/a.conf", "/home/<USER_2>/a.conf", True),  # placeholders are numbered per recording
    ("~/a.conf", "/home/<USER_1>/a.conf", True),
    ("/etc//nginx/", "/etc/nginx", True),
    ("/etc/nginx.conf", "/etc/nginx", False),
])
def test_same_file(recorded, wanted, same):
    assert same_file(recorded, wanted) is same


def test_load_events_uses_the_folder_or_else_the_mock_sessions():
    assert {e.session_id for e in load_events(DATA)} == {f"test-{name}" for name in USABLE}
    assert len(load_events()) == len(load_sessions())


def test_with_no_folder_the_session_store_is_read_when_it_exists(tmp_path, monkeypatch):
    """KAN-124: the same default as capture, the dashboard and the artifacts ($AUTODOCS_SESSIONS)."""
    monkeypatch.setenv("AUTODOCS_SESSIONS", str(tmp_path / "store"))
    assert len(load_events()) == len(load_sessions())  # no store yet: the mock sessions
    (tmp_path / "store").mkdir()
    shutil.copy(DATA / "imported.events.jsonl", tmp_path / "store")
    assert {e.session_id for e in load_events()} == {"test-imported"}


def test_a_store_with_only_an_empty_live_folder_gives_the_mock_sessions(tmp_path, monkeypatch, caplog):
    """KAN-124: a store that exists but holds no session file yet (a capture started, nothing stopped) would show
    zero sessions, which looks broken in a demo; it gives the mock sessions, as a missing store does."""
    store = tmp_path / "store"
    (store / "live").mkdir(parents=True)
    monkeypatch.setenv("AUTODOCS_SESSIONS", str(store))
    assert resolve_session_dir() is None
    with caplog.at_level("INFO", logger="sessions.adapter"):
        assert len(load_events()) == len(load_sessions())
    assert "so using the mock sessions" in caplog.text


def test_a_store_with_one_finished_session_gives_that_session(tmp_path, monkeypatch):
    store = tmp_path / "store"
    (store / "live").mkdir(parents=True)
    shutil.copy(DATA / "imported.events.jsonl", store)
    monkeypatch.setenv("AUTODOCS_SESSIONS", str(store))
    assert resolve_session_dir() == store
    assert {e.session_id for e in load_events()} == {"test-imported"}  # not the mock sessions


def test_a_store_with_only_a_live_session_gives_the_store(tmp_path, monkeypatch):
    store = tmp_path / "store"
    (store / "live" / "cap1").mkdir(parents=True)
    shutil.copy(DATA / "deploy.events.jsonl", store / "live" / "cap1" / "live.events.jsonl")
    monkeypatch.setenv("AUTODOCS_SESSIONS", str(store))
    assert resolve_session_dir() == store
    assert {e.session_id for e in load_events()} == {"test-deploy"}


def test_a_spool_alone_is_not_a_session(tmp_path, monkeypatch):
    """capture's spool holds raw data, never read: a store with only that still gives the mock sessions."""
    store = tmp_path / "store"
    (store / "live" / "cap1" / ".spool").mkdir(parents=True)
    shutil.copy(DATA / "deploy.events.jsonl", store / "live" / "cap1" / ".spool" / "raw.events.jsonl")
    monkeypatch.setenv("AUTODOCS_SESSIONS", str(store))
    assert resolve_session_dir() is None


def test_a_damaged_file_loses_only_its_damaged_lines(tmp_path, caplog):
    """KAN-137: wrongly typed events and a cut inside a UTF-8 character are skipped with a warning, not a crash."""
    good = (DATA / "deploy.events.jsonl").read_bytes()
    bad = [{"type": "command", "id": "x1", "t": "soon", "command": "ls"}, {"type": "command", "id": "x2", "t": 1.0},
           {"type": "annotation", "id": "x3", "target": "x1", "goal": 5}, {"type": "file_edit", "t": 2.0, "path": "a"}]
    cut = '{"type": "command", "output": "'.encode() + "×".encode()[:1]  # cut inside a two-byte character
    damaged = good + b"".join(json.dumps(e).encode() + b"\n" for e in bad) + cut
    (tmp_path / "deploy.events.jsonl").write_bytes(damaged)
    expected = [e.id for e in load_event_sessions(DATA) if e.session_id == "test-deploy"]
    assert [e.id for e in load_event_sessions(tmp_path)] == expected
    assert "skipping 4 event(s)" in caplog.text and "skipping broken line" in caplog.text


@pytest.mark.parametrize("header", [{"started": "yesterday"}, {"id": 7}, {"redaction": "version"}])
def test_a_damaged_header_skips_the_file_with_a_warning(tmp_path, caplog, header):
    lines = (DATA / "deploy.events.jsonl").read_text(encoding="utf-8").splitlines()
    lines[0] = json.dumps({**json.loads(lines[0]), **header})
    (tmp_path / "s.events.jsonl").write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    assert load_event_sessions(tmp_path) == [] and "skipping s.events.jsonl" in caplog.text


def test_load_finds_sessions_in_subfolders(tmp_path):
    (tmp_path / "runs" / "s1").mkdir(parents=True)
    shutil.copy(DATA / "imported.events.jsonl", tmp_path / "runs" / "s1")
    assert {e.session_id for e in load_event_sessions(tmp_path)} == {"test-imported"}


def test_a_runbook_from_a_real_session_drops_mistakes_and_secrets(tools):
    runbook = tools.generate_runbook("Serve the site on port 8080")
    assert runbook.sources == ["test-deploy#c1", "test-deploy#f10", "test-deploy#c12"]
    assert "planted-secret-value" not in runbook.text


def test_labels_make_annotations_searchable_without_changing_the_text(events):
    record: Record = by_id(events, "test-deploy#c6").to_record()
    assert "missing semicolon" in record.label and "missing semicolon" not in record.text


def test_tools_answer_over_mcp_on_real_sessions(tools):
    from mcp import Client

    async def call():
        async with Client(build_server(tools)) as client:
            names = {t.name: t for t in (await client.list_tools()).tools}
            history = await client.call_tool("get_file_history", {"path": "default"})
            binary = await client.call_tool("get_file_history", {"path": "logo.png"})
            fix = await client.call_tool("how_did_i_fix", {"error": "invalid parameter root", "command": "sudo nginx -t"})
            return names, history, binary, fix

    names, history, binary, fix = asyncio.run(call())
    assert names["get_file_history"].annotations.read_only_hint
    first = history.structured_content["result"][0]
    assert first["record_id"] == "test-deploy#f10" and "+listen 8080;" in first["diff"]
    assert first["why"] == "Added the missing semicolon." and first["timestamp"].startswith("2026-10-20T15:00:38")
    assert binary.structured_content["result"][0]["diff"] is None
    assert fix.structured_content["result"]["success"]["record_id"] == "test-deploy#c12"


def test_a_backup_copy_never_hides_the_store_file(tmp_path):
    """Review of 78f89b2: knowledge kept the first file in path order, so a ``backup/`` copy of a
    session hid the store's own, newer file (and its later corrections)."""
    import os

    sample = Path(__file__).resolve().parents[2] / "data" / "samples" / "schema_v1_sessions" / "mock-docker-build.events.jsonl"
    lines = sample.read_text(encoding="utf-8").splitlines()
    sid = json.loads(lines[0])["id"]
    real = tmp_path / f"{sid}.events.jsonl"
    real.write_text("\n".join(lines) + "\n", encoding="utf-8")
    backup = tmp_path / "backup" / real.name
    backup.parent.mkdir()
    backup.write_text("\n".join(lines[:2]) + "\n", encoding="utf-8")  # an older copy: fewer events
    os.utime(backup, ns=(1, 1))
    events = load_event_sessions(tmp_path)
    assert {e.session_id for e in events} == {sid}
    assert len(events) == len(load_event_sessions(_alone(tmp_path, real)))  # the full session, not the backup


def _alone(tmp_path: Path, real: Path) -> Path:
    d = tmp_path.parent / (tmp_path.name + "-alone")
    d.mkdir(exist_ok=True)
    shutil.copy(real, d / real.name)
    return d
