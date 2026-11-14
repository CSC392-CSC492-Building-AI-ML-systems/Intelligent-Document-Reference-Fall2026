"""get_file_history on the shared schema-v1 test sessions (KAN-31, KAN-141).

File history was implemented twice: `capture/fileedit/history.py` and `SessionTools.get_file_history`.
KAN-141 kept this one, because it is what the MCP server, `ask` and the agent call, and it already
leaves secret-tagged edits out. These are the capture version's tests, ported so nothing it checked is lost
(its order was oldest first; the tool's contract is newest first).
"""
from pathlib import Path

from sessions.adapter import adapt, read_session
from sessions.tools import SessionTools, normalize_path

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples" / "schema_v1_sessions"


def session(name):
    return read_session(SAMPLES / f"{name}.events.jsonl")


def tools_for(*sessions):
    return SessionTools([e for header, body in sessions for e in adapt(header, body)])


def all_samples():
    return tools_for(*(read_session(p) for p in sorted(SAMPLES.glob("*.events.jsonl"))))


def edit(sid, eid, path, t, started):
    header = {"type": "session", "schema": "events-v1", "id": sid, "origin": "mock", "started": started,
              "provenance": {}, "redaction": {"version": "test"}}
    body = [{"type": "file_edit", "id": eid, "t": t, "t_end": None, "path": path, "tool": "vim",
             "command": f"vim {path}", "change": "modified", "is_config": True, "diff": "", "binary": False,
             "truncated": False, "redaction": "test"}]
    return header, body


def test_normalize_path():
    assert normalize_path("/home/<USER_3>//app/.env/") == "/home/<USER>/app/.env"
    assert normalize_path("~/app/.env") == "/home/<USER>/app/.env"
    assert normalize_path(r"C:\Users\<USER_1>\x") == "C:/Users/<USER>/x"


def test_history_across_sessions_newest_first_with_why():
    hits = all_samples().get_file_history("/etc/nginx/sites-available/default")
    assert [h.record_id for h in hits] == [
        "mock-nginx-port-rerun#f5", "mock-nginx-port#f10", "mock-nginx-port#f5"]
    first = hits[-1].metadata
    assert first["notes"]["mistake"] == "typo" and "semicolon" in first["notes"]["mistakeReason"]  # corrected text
    assert "mistake" not in hits[-2].metadata["tags"]
    assert all("--- a/" in h.excerpt for h in hits)


def test_relative_query():
    """Ported from capture/fileedit/history.py's test. Its `limit=1` check is gone: get_file_history has no limit."""
    tools = all_samples()
    assert [h.record_id for h in tools.get_file_history("Dockerfile")] == ["mock-docker-build#f7"]
    assert [h.record_id for h in tools.get_file_history("src/config.js")] == ["mock-git-conflict#f7"]
    assert tools.get_file_history("/nope") == []


def test_placeholder_numbering_doesnt_split_history():
    header, body = session("mock-docker-build")
    renumbered = [dict(e, path=e["path"].replace("<USER_1>", "<USER_7>")) if e["type"] == "file_edit" else e
                  for e in body]
    tools = tools_for((header, body), ({**header, "id": "b"}, renumbered))
    path = next(e["path"] for e in body if e["type"] == "file_edit")
    assert len(tools.get_file_history(path)) == 2


def test_history_is_ordered_by_edit_time_across_timezones():
    """Session A starts first but edits later than session B, and B's start is in another timezone."""
    tools = tools_for(edit("A", "f1", "/etc/app.conf", 100.0, "2026-11-01T10:00:00+00:00"),  # 10:01:40 UTC
                      edit("B", "f1", "/etc/app.conf", 0.0, "2026-11-01T06:01:00-04:00"))  # 10:01:00 UTC
    assert [h.record_id for h in tools.get_file_history("/etc/app.conf")] == ["A#f1", "B#f1"]


def test_a_start_with_no_timezone_is_utc_and_still_sorts():
    """A naive `started` next to an aware one used to raise TypeError while sorting."""
    tools = tools_for(edit("A", "f1", "/etc/app.conf", 0.0, "2026-11-01T10:00:00"),
                      edit("B", "f1", "/etc/app.conf", 0.0, "2026-11-01T11:00:00+02:00"),  # 09:00 UTC
                      edit("C", "f1", "/etc/app.conf", 0.0, None))  # unknown start: oldest
    assert [h.record_id for h in tools.get_file_history("/etc/app.conf")] == ["A#f1", "B#f1", "C#f1"]
