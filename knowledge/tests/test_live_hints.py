"""Hints from real, live sessions and their error text (KAN-99)."""
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from copilot.api import HintServer, RateLimit
from copilot.hints import CAPTURE_WAIT_S, Hinter, confidence
from copilot.live import LiveSessions
from sessions.adapter import load_event_sessions, session_files
from sessions.events import Event
from sessions.tools import SessionTools


def header(session_id="live-1", started=None):
    started = started or datetime.now(timezone.utc).isoformat()
    return {"type": "session", "schema": "events-v1", "id": session_id, "origin": "live", "started": started,
            "provenance": {"source": "t", "consent": "synthetic", "license": "CC0-1.0"},
            "redaction": {"version": "synthetic", "replaced": {}}}


def command(event_id, t, text, exit_code, output=""):
    return {"type": "command", "id": event_id, "t": t, "t_end": t + 1, "duration": 1.0, "command": text, "cwd": "/srv",
            "exit_code": exit_code, "output": output, "output_truncated": False}


def write_session(path, *objects):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(o) + "\n" for o in objects), encoding="utf-8")


def append(path, *objects):
    with path.open("a", encoding="utf-8") as f:
        f.write("".join(json.dumps(o) + "\n" for o in objects))
    os.utime(path, (time.time() + 2, time.time() + 2))


PAST_FAILURE = [header("past", "2026-01-01T00:00:00+00:00"),
                command("c1", 1, "pip install requests", 1, "error: externally-managed-environment\nThis environment is externally managed"),
                command("c2", 2, "python3 -m venv .venv", 0),
                command("c3", 3, "pip install requests", 0, "Successfully installed requests")]


def event(event_id, text, exit_code, output, seconds_ago=0):
    return Event(id=event_id, session_id="s", ts=datetime.now(timezone.utc) - timedelta(seconds=seconds_ago),
                 kind="command", goal_path=[], command=text, exit_code=exit_code, cwd="/srv", output_tail=output)


# -- error text changes the match ---------------------------------------------


def past_mistake(output="error: externally-managed-environment"):
    return event("p", "pip install -r requirements.txt", 1, output, seconds_ago=9999)


def test_the_same_error_from_a_different_command_line_counts():
    assert confidence(past_mistake(), "pip install requests", 1, None) < 0.6
    assert confidence(past_mistake(), "pip install requests", 1, None, error="error: externally-managed-environment") >= 0.9


def test_a_different_error_from_the_same_command_does_not_count():
    past = event("p", "make deploy", 1, "make: *** No rule to make target", seconds_ago=9999)
    assert confidence(past, "make deploy", 1, "/srv") >= 0.9
    assert confidence(past, "make deploy", 1, "/srv", error="ld: symbol not defined _main") < 0.6


@pytest.mark.parametrize("captured", ["", "$ ", "mytool", "% \n"])
def test_captured_output_that_is_not_an_error_message_changes_nothing(captured):
    """Capture can record an empty output, a prompt or the next command's echo, and that must not cost a hint."""
    past = event("p", "make deploy", 1, "make: *** No rule to make target", seconds_ago=9999)
    assert confidence(past, "make deploy", 1, "/srv", error=captured) == confidence(past, "make deploy", 1, "/srv")


def test_a_past_failure_with_no_recorded_output_is_judged_by_its_command():
    past = event("p", "make deploy", 1, "", seconds_ago=9999)
    assert confidence(past, "make deploy", 1, "/srv", error="ld: symbol not defined") == confidence(past, "make deploy", 1, "/srv")


def test_a_hint_uses_the_error_it_is_given(tmp_path):
    write_session(tmp_path / "past.events.jsonl", *PAST_FAILURE)
    hinter = Hinter(SessionTools(load_event_sessions(tmp_path)))
    assert hinter.hint("pip install flask", 1, error="") is None
    assert hinter.hint("pip install flask", 1, error="error: externally-managed-environment") is not None
    assert hinter.hint("pip install requests", 1, error="Could not resolve the host named pypi.org") is None


# -- what capture just recorded -----------------------------------------------


def test_recent_error_is_the_end_of_the_latest_failed_run():
    long_output = "\n".join(f"line {n}" for n in range(20)) + "\nerror: the real problem"
    tools = SessionTools([event("old", "make", 1, "an old error", seconds_ago=60), event("new", "make", 2, long_output, seconds_ago=1),
                          event("ok", "make", 0, "worked", seconds_ago=0)])
    error = Hinter(tools).recent_error("make")
    assert error.endswith("error: the real problem") and "line 0" not in error and "an old error" not in error
    assert Hinter(tools).recent_error("  make  ") == error
    assert Hinter(tools).recent_error("make test") is None


def test_an_old_failure_is_not_the_one_that_just_happened():
    tools = SessionTools([event("old", "make", 1, "an old error", seconds_ago=3600)])
    assert Hinter(tools).recent_error("make") is None


def test_a_new_session_file_is_picked_up_without_a_restart(tmp_path):
    live = LiveSessions(tmp_path)
    hinter = Hinter(live.tools, live=live)
    assert hinter.hint("pip install requests", 1) is None
    write_session(tmp_path / "run1" / "session.events.jsonl", *PAST_FAILURE)
    hint = hinter.hint("pip install requests", 1)
    assert hint is not None and "python3 -m venv .venv" in hint.text and "session past" in hint.text


def test_a_growing_live_file_is_read_and_its_error_used(tmp_path):
    write_session(tmp_path / "old" / "session.events.jsonl", *PAST_FAILURE)
    live_file = tmp_path / "now" / "live.events.jsonl"
    write_session(live_file, header("now"))
    live = LiveSessions(tmp_path)
    hinter = Hinter(live.tools, live=live)
    assert hinter.hint("pip install flask", 1) is None  # different command line, no error known yet
    append(live_file, command("c1", 1, "pip install flask", 1, "error: externally-managed-environment"))
    hint = hinter.hint("pip install flask", 1)
    assert hint is not None and "session past" in hint.text


def test_a_half_written_last_line_does_not_break_anything(tmp_path):
    live_file = tmp_path / "now" / "live.events.jsonl"
    write_session(live_file, *PAST_FAILURE)
    live = LiveSessions(tmp_path)
    with live_file.open("a", encoding="utf-8") as f:
        f.write('{"type": "command", "id": "c9", "t": 9, "comm')
    os.utime(live_file, (time.time() + 2, time.time() + 2))
    assert len(live.refresh().events) == 3


def test_a_session_removed_from_the_folder_stops_giving_hints(tmp_path):
    path = tmp_path / "run1" / "session.events.jsonl"
    write_session(path, *PAST_FAILURE)
    live = LiveSessions(tmp_path)
    hinter = Hinter(live.tools, live=live)
    assert hinter.hint("pip install requests", 1) is not None
    path.unlink()
    assert hinter.hint("pip install requests", 1) is None


def test_a_refresh_with_no_changes_keeps_the_same_tools(tmp_path):
    write_session(tmp_path / "run1" / "session.events.jsonl", *PAST_FAILURE)
    live = LiveSessions(tmp_path)
    assert live.refresh() is live.refresh()


# -- reading only what is safe to read ----------------------------------------


def test_the_final_session_file_replaces_the_live_one(tmp_path):
    run = tmp_path / "run1"
    write_session(run / "live.events.jsonl", header("s1"), command("c1", 1, "make", 1, "boom"))
    assert [e.id for e in load_event_sessions(tmp_path)] == ["s1#c1"]
    write_session(run / "session.events.jsonl", header("s1"), command("c1", 1, "make", 1, "boom"), command("c2", 2, "make", 0))
    assert [e.id for e in load_event_sessions(tmp_path)] == ["s1#c1", "s1#c2"]  # once each, from the final file


def test_the_raw_spool_is_never_read(tmp_path):
    write_session(tmp_path / "run1" / ".spool" / "x.events.jsonl", header("raw"), command("c1", 1, "echo raw-secret", 0, "raw-secret"))
    write_session(tmp_path / "run1" / "live.events.jsonl", header("clean"), command("c1", 1, "make", 0))
    assert [p.name for p in session_files(tmp_path)] == ["live.events.jsonl"]
    assert {e.session_id for e in load_event_sessions(tmp_path)} == {"clean"}


# -- through the API ----------------------------------------------------------


def test_it_waits_for_capture_only_while_capture_is_running(tmp_path):
    write_session(tmp_path / "old" / "session.events.jsonl", *PAST_FAILURE)
    live_file = tmp_path / "now" / "live.events.jsonl"
    write_session(live_file, header("now"))
    live = LiveSessions(tmp_path)
    hinter = Hinter(live.tools, live=live)
    assert not live.is_capturing()
    started = time.monotonic()
    hinter.hint("pip install flask", 1)
    assert time.monotonic() - started < CAPTURE_WAIT_S

    (tmp_path / "now" / ".spool").mkdir()
    assert live.is_capturing()
    started = time.monotonic()
    hinter.hint("pip install flask", 1)
    assert time.monotonic() - started >= CAPTURE_WAIT_S


def test_it_stops_waiting_as_soon_as_capture_has_recorded_the_failure(tmp_path):
    live_file = tmp_path / "now" / "live.events.jsonl"
    write_session(live_file, header("now"), command("c1", 1, "make", 1, "error: the real problem"))
    (tmp_path / "now" / ".spool").mkdir()
    live = LiveSessions(tmp_path)
    hinter = Hinter(live.tools, live=live)
    started = time.monotonic()
    hinter.hint("make", 1)
    assert time.monotonic() - started < CAPTURE_WAIT_S


def test_only_the_session_that_changed_is_read_again(tmp_path, monkeypatch):
    import copilot.live as live_module

    write_session(tmp_path / "a" / "session.events.jsonl", header("a"), command("c1", 1, "make", 0))
    write_session(tmp_path / "b" / "session.events.jsonl", header("b"), command("c1", 1, "make", 0))
    live = LiveSessions(tmp_path)
    reads = []
    real = live_module.read_session
    monkeypatch.setattr(live_module, "read_session", lambda path: reads.append(path.parent.name) or real(path))
    live.refresh()
    assert reads == []
    append(tmp_path / "b" / "session.events.jsonl", command("c2", 2, "make test", 1, "boom"))
    tools = live.refresh()
    assert reads == ["b"]
    assert {e.id for e in tools.events} == {"a#c1", "b#c1", "b#c2"}
    assert [h.record_id for h in tools.search_events("make test", k=1)] == ["b#c2"]


def test_updating_a_session_drops_events_it_no_longer_has(tmp_path):
    path = tmp_path / "a" / "session.events.jsonl"
    write_session(path, header("a"), command("c1", 1, "gone-command", 0), command("c2", 2, "kept-command", 0))
    live = LiveSessions(tmp_path)
    write_session(path, header("a"), command("c2", 2, "kept-command", 0))
    os.utime(path, (time.time() + 2, time.time() + 2))
    tools = live.refresh()
    assert [e.id for e in tools.events] == ["a#c2"] and "a#c1" not in tools.by_id
    assert tools.search_events("gone-command", k=5) == [] or all(h.record_id != "a#c1" for h in tools.search_events("gone-command", k=5))


def test_the_final_file_replaces_the_live_one_as_a_session_ends(tmp_path):
    run = tmp_path / "run1"
    write_session(run / "live.events.jsonl", header("s1"), command("c1", 1, "make", 1, "boom"))
    (run / ".spool").mkdir()
    live = LiveSessions(tmp_path)
    assert [e.id for e in live.tools.events] == ["s1#c1"] and live.is_capturing()
    write_session(run / "session.events.jsonl", header("s1"), command("c1", 1, "make", 1, "boom"), command("c2", 2, "make", 0))
    (run / ".spool").rmdir()
    tools = live.refresh()
    assert [e.id for e in tools.events] == ["s1#c1", "s1#c2"] and not live.is_capturing()


def test_the_api_serves_hints_from_live_sessions(tmp_path):
    import http.client

    write_session(tmp_path / "old" / "session.events.jsonl", *PAST_FAILURE)
    live_file = tmp_path / "now" / "live.events.jsonl"
    write_session(live_file, header("now"))
    live = LiveSessions(tmp_path)
    with HintServer(Hinter(live.tools, live=live), port=0, rate=RateLimit(0, 0)) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            def ask_api():
                connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
                connection.request("POST", "/hint", body="command=pip+install+flask&exit_code=1",
                                   headers={"Content-Type": "application/x-www-form-urlencoded"})
                return connection.getresponse().status

            started = time.monotonic()
            assert ask_api() == 204
            assert time.monotonic() - started < 1.0  # waits for capture only briefly
            append(live_file, command("c1", 1, "pip install flask", 1, "error: externally-managed-environment"))
            assert ask_api() == 200
        finally:
            server.shutdown()
