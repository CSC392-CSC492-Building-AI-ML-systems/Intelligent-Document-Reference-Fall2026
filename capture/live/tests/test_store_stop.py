"""Stop with the session store (KAN-124, review R6-store-1 and R6-store-5): the live file is deleted at
stop, so a label written to it while stop runs must reach the final file (or the live file must stay),
and a live file that can't be deleted must not turn a finished stop into a failure."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from capture.live import Session
from capture.live.daemon import LIVE_FILE, CaptureDaemon, running, send, serve
from contracts import loads_session, validate_session
from contracts import store as session_store
from understanding.modelio import Guarded
from understanding.modelio.rules import RuleAnnotator
from understanding.review import ReviewError, make_corrections, rows
from understanding.streaming import StreamingAnnotator


@pytest.fixture
def stored(tmp_path):
    store = tmp_path / "store"
    s = Session.start(session_store.new_capture_dir(store), source="t", consent="synthetic", license="none",
                      cols=80, rows=24, now=1000.0, memory=True, store=store)
    d = CaptureDaemon(s, lambda h: StreamingAnnotator(Guarded(RuleAnnotator()), h, model_name="rules-v1"))
    ready = threading.Event()
    t = threading.Thread(target=serve, args=(d,), kwargs={"ready": ready}, daemon=True)
    t.start()
    assert ready.wait(5)
    send(s.dir, {"op": "pre", "cmd": "make deploy", "cwd": str(tmp_path), "t": 1.0})
    send(s.dir, {"op": "post", "exit": 2, "t": 2.0})
    yield s, store
    if running(s.dir):
        send(s.dir, {"op": "stop"})
    t.join(5)


def _annotation(live: Path) -> str:
    return rows(loads_session(live.read_text(encoding="utf-8"))[1])[0]["id"]


def test_a_correction_written_while_stop_runs_reaches_the_final_file(stored, monkeypatch):
    s, store = stored
    live = s.dir / LIVE_FILE
    ann = _annotation(live)
    real_stop = Session.stop
    written: list[str] = []

    def slow_stop(self, *a, **k):  # stop scrubs the whole cast (seconds); a reviewer writes meanwhile
        out = real_stop(self, *a, **k)
        moved = live.with_name(LIVE_FILE + ".stopping")
        written.extend(e["id"] for e in make_corrections(moved, ann, {"summary": "held open: late"}, "rev-1"))
        return out

    monkeypatch.setattr(Session, "stop", slow_stop)
    reply = send(s.dir, {"op": "stop"}, timeout=30)
    assert reply["ok"] and not reply.get("kept"), reply
    h, final = loads_session(Path(reply["events"]).read_text(encoding="utf-8"))
    assert validate_session(h, final) == []
    assert set(written) <= {e["id"] for e in final if e["type"] == "correction"}
    assert not s.dir.exists()


def test_a_writer_that_starts_after_stop_began_is_told(stored, monkeypatch):
    s, store = stored
    live = s.dir / LIVE_FILE
    ann = _annotation(live)
    real_stop = Session.stop
    refused: list[Exception] = []

    def stop_with_a_late_writer(self, *a, **k):
        try:
            make_corrections(live, ann, {"summary": "too late"}, "rev-1")
        except (OSError, ReviewError) as e:  # since KAN-137, review reports a missing file as a ReviewError
            refused.append(e)
        return real_stop(self, *a, **k)

    monkeypatch.setattr(Session, "stop", stop_with_a_late_writer)
    reply = send(s.dir, {"op": "stop"}, timeout=30)
    assert reply["ok"] and len(refused) == 1 and "No such file" in str(refused[0]), refused
    _, final = loads_session(Path(reply["events"]).read_text(encoding="utf-8"))
    assert "too late" not in str(final)


def test_a_file_appended_after_the_move_is_merged(stored, monkeypatch):
    """A writer that read the live file before the move and appends after it creates the file again."""
    s, store = stored
    live = s.dir / LIVE_FILE
    ann = _annotation(live)
    late = {"type": "correction", "id": "x9", "target": ann, "field": "summary", "old": None,
            "new": "appended after the move", "author": "rev-2", "t_created": "2026-01-01T00:00:00+00:00"}
    real_stop = Session.stop

    def stop(self, *a, **k):
        import json

        with live.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(late) + "\n")
        return real_stop(self, *a, **k)

    monkeypatch.setattr(Session, "stop", stop)
    reply = send(s.dir, {"op": "stop"}, timeout=30)
    assert reply["ok"] and not reply.get("kept"), reply
    h, final = loads_session(Path(reply["events"]).read_text(encoding="utf-8"))
    assert validate_session(h, final) == [] and late in final
    assert not s.dir.exists()


def test_a_live_file_that_cant_be_deleted_doesnt_fail_a_finished_stop(stored, monkeypatch):
    """R6-store-5: on Windows the unlink fails while another program has the file open."""
    s, store = stored
    real_unlink = Path.unlink

    def unlink(self, *a, **k):
        if self.name.startswith(LIVE_FILE):
            raise PermissionError(13, "in use")
        return real_unlink(self, *a, **k)

    monkeypatch.setattr(Path, "unlink", unlink)
    reply = send(s.dir, {"op": "stop"}, timeout=30)
    assert reply["ok"] and reply["kept"], reply
    assert Path(reply["events"]).is_file() and not (s.dir / ".spool").exists()
    assert (s.dir / LIVE_FILE).exists() or (s.dir / (LIVE_FILE + ".stopping")).exists()  # kept, not lost


def test_a_label_stop_drops_before_it_starts_doesnt_keep_the_live_file(stored):
    """Review of 78f89b2: a correction stop drops on purpose (its target is unknown) was written before
    stop, so stop already read it. It must not count as late and keep a second, unreadable copy of
    every event in live.events.jsonl.stopping."""
    import json

    s, store = stored
    live = s.dir / LIVE_FILE
    orphan = {"type": "correction", "id": "x-orphan", "target": "no-such-event", "field": "summary", "old": None,
              "new": "points at nothing", "author": "rev-3", "t_created": "2026-01-01T00:00:00+00:00"}
    with live.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(orphan) + "\n")
    reply = send(s.dir, {"op": "stop"}, timeout=30)
    assert reply["ok"] and not reply.get("kept"), reply
    h, final = loads_session(Path(reply["events"]).read_text(encoding="utf-8"))
    assert validate_session(h, final) == [] and "x-orphan" not in {e["id"] for e in final}
    assert not s.dir.exists()
