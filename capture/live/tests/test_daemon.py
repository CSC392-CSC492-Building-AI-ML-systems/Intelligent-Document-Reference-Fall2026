"""Capture daemon: live, scrubbed streaming into tagging and the goal tree (KAN-27)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from capture.live import Session
from capture.live.daemon import CaptureDaemon, running, send, serve, wait_until_running
import json

from contracts import loads_session, validate_session
from understanding.modelio import Guarded
from understanding.modelio.rules import RuleAnnotator
from understanding.streaming import StreamingAnnotator

from capture.scrubbing.planted_set import build_cases

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
SECRET = next(p.value for c in build_cases() for p in c.planted if p.kind == "TOKEN")


@pytest.fixture
def daemon(tmp_path):
    s = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", cols=80, rows=24,
                      now=1000.0, memory=True)
    factory = lambda h: StreamingAnnotator(Guarded(RuleAnnotator()), h, model_name="rules-v1")  # noqa: E731
    d = CaptureDaemon(s, factory)
    ready = threading.Event()
    t = threading.Thread(target=serve, args=(d,), kwargs={"ready": ready}, daemon=True)
    t.start()
    assert ready.wait(5)
    yield s.dir, tmp_path
    if running(s.dir):
        send(s.dir, {"op": "stop"})
    t.join(5)


def _live(d: Path):
    return loads_session((d / "live.events.jsonl").read_text(encoding="utf-8"))


def test_events_stream_scrubbed_and_annotated_as_they_close(daemon):
    d, work = daemon
    (work / ".env").write_text("A=1\n")
    send(d, {"op": "pre", "cmd": f"export GITHUB_TOKEN={SECRET}", "cwd": str(work), "t": 1.0})
    send(d, {"op": "post", "exit": 0, "t": 1.5})
    h, evs = _live(d)
    assert [e["type"] for e in evs] == ["command", "annotation"]  # streamed before the session ended
    assert SECRET not in (d / "live.events.jsonl").read_text() and "<TOKEN_1>" in evs[0]["command"]

    send(d, {"op": "pre", "cmd": "vim .env", "cwd": str(work), "t": 2.0})
    (work / ".env").write_text(f"A=1\nTOKEN={SECRET}\n")
    send(d, {"op": "post", "exit": 0, "t": 9.0})
    send(d, {"op": "pre", "cmd": "make", "cwd": str(work), "t": 10.0})
    send(d, {"op": "post", "exit": 2, "t": 11.0})
    h, evs = _live(d)
    assert validate_session(h, evs) == []
    edit = next(e for e in evs if e["type"] == "file_edit")
    assert "<TOKEN_1>" in edit["diff"]  # same placeholder as the earlier command: one map
    anns = [e for e in evs if e["type"] == "annotation"]
    assert anns[-1]["result"] == "failure" and anns[-1]["mistake"] != "none"
    from contracts.annotation_v1 import goal_tree

    nodes, node_of = goal_tree(anns)  # live goal tree: one task so far
    assert len({node_of[a["id"]] for a in anns}) == 1 and len(nodes) == 1
    # nothing raw on disk while running: the spool holds only the daemon's port file
    assert sorted(p.name for p in (d / ".spool").iterdir()) == ["daemon.json"]

    reply = send(d, {"op": "stop"})
    assert reply["ok"] and not (d / ".spool").exists()
    h2, final = loads_session(Path(reply["events"]).read_text(encoding="utf-8"))
    assert validate_session(h2, final) == []
    assert SECRET not in Path(reply["events"]).read_text()
    assert next(e for e in final if e["type"] == "file_edit")["diff"] == edit["diff"]  # same placeholders as live


def test_bad_token_and_unknown_op(daemon):
    d, _ = daemon
    import json
    import socket

    info = json.loads((d / ".spool" / "daemon.json").read_text())
    with socket.create_connection(("127.0.0.1", info["port"])) as s:
        s.sendall(b'{"token": "wrong", "op": "stop"}\n')
        assert json.loads(s.makefile("rb").readline()) == {"ok": False, "error": "bad token"}
    assert send(d, {"op": "nope"})["ok"] is False
    assert running(d)


def test_cannot_start_spool_capture_over_running_daemon(daemon):
    d, _ = daemon
    with pytest.raises(FileExistsError):
        Session.start(d, source="t", consent="c", license="l")


BASH = shutil.which("bash")


@pytest.mark.skipif(not BASH, reason="bash not installed")
def test_cli_daemon_with_real_bash_hooks(tmp_path):
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    d = tmp_path / "s"
    r = subprocess.run([sys.executable, "-m", "capture.live", "start", "--daemon", "--annotate", "rules", "--dir", str(d),
                        "--shell", "bash", "--source", "t", "--consent", "synthetic", "--license", "none"],
                       capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    try:
        assert wait_until_running(d)
        env_sh = tmp_path / "env.sh"
        env_sh.write_text(r.stdout, encoding="utf-8")
        script = f"source '{env_sh.as_posix()}'\necho one > a.txt\nexport API_TOKEN={SECRET}\nfalse\nexit\n"
        subprocess.run([BASH, "--norc", "-i"], input=script, text=True, capture_output=True, cwd=tmp_path,
                       env={**os.environ, "HISTFILE": os.devnull}, timeout=60)
        h, live = loads_session((d / "live.events.jsonl").read_text(encoding="utf-8"))
        cmds = [e["command"] for e in live if e["type"] == "command"]
        assert "echo one > a.txt" in cmds and "false" in cmds
        assert any(e["type"] == "annotation" for e in live) and any(e["type"] == "file_edit" for e in live)
        assert SECRET not in (d / "live.events.jsonl").read_text()
    finally:
        r = subprocess.run([sys.executable, "-m", "capture.live", "stop", "--dir", str(d)], capture_output=True, text=True,
                           env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    assert not running(d) and (d / "session.events.jsonl").exists()
    assert SECRET not in (d / "session.events.jsonl").read_text()


# -- audit regressions (F07, F08, F16, F20) --------------------------------------------


def _write_cast(path: Path, events, header=None):
    import json

    lines = [json.dumps(header or {"version": 2, "width": 80, "height": 24, "timestamp": 1000})]
    lines += [json.dumps(e) for e in events]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_secret_split_across_hook_calls_is_never_streamed_raw(daemon):
    """F08: the cast is re-scrubbed whole, so the tail of a split token is removed, not streamed."""
    d, work = daemon
    tail = "hijklmnopqrstuvw"
    raw = d / ".spool" / "raw.cast"
    _write_cast(raw, [[0.5, "o", "$ cat creds\r\n"], [0.6, "o", "token: abcdefg"]])
    send(d, {"op": "pre", "cmd": "cat creds", "cwd": str(work), "t": 0.5})
    send(d, {"op": "post", "exit": 0, "t": 0.7})
    _write_cast(raw, [[0.5, "o", "$ cat creds\r\n"], [0.6, "o", "token: abcdefg"], [0.8, "o", tail + "\r\n$ "],
                      [1.0, "o", "$ ls\r\nok\r\n"]])
    send(d, {"op": "pre", "cmd": "ls", "cwd": str(work), "t": 0.75})
    send(d, {"op": "post", "exit": 0, "t": 1.2})
    live = (d / "live.events.jsonl").read_text(encoding="utf-8")
    for i in range(len(tail) - 7):
        assert tail[i:i + 8] not in live
    reply = send(d, {"op": "stop"})
    assert "abcdefg" not in Path(reply["events"]).read_text(encoding="utf-8")
    assert tail not in Path(reply["events"]).read_text(encoding="utf-8")


def test_stop_keeps_live_annotations_corrections_and_explanations(daemon):
    """F20: the final session is the authoritative history: nothing reviewed is lost at stop."""
    import json

    d, work = daemon
    send(d, {"op": "pre", "cmd": "make test", "cwd": str(work), "t": 1.0})
    send(d, {"op": "post", "exit": 2, "t": 2.0})
    live = d / "live.events.jsonl"
    _, evs = _live(d)
    ann = next(e for e in evs if e["type"] == "annotation")
    with live.open("a", encoding="utf-8") as fh:  # what the review CLI (KAN-39) and the interviewer (KAN-58) append
        fh.write(json.dumps({"type": "correction", "id": "x1", "target": ann["id"], "field": "summary",
                             "new": "Tests failed: the fixture DB was not running.", "author": "rev-1"}) + "\n")
        fh.write(json.dumps({"type": "explanation", "id": "q1", "target": ann["target"], "question": "why?",
                             "answer": "forgot to start the DB", "source": "typed", "author": "me"}) + "\n")
    reply = send(d, {"op": "stop"})
    h, final = loads_session(Path(reply["events"]).read_text(encoding="utf-8"))
    assert validate_session(h, final) == []
    types = [e["type"] for e in final]
    assert types.count("annotation") >= 1 and "correction" in types and "explanation" in types
    from contracts.events import apply_corrections

    fixed = next(e for e in apply_corrections(final) if e.get("id") == ann["id"])
    assert "fixture DB" in fixed["summary"]


@pytest.mark.parametrize("memory", [False, True])
def test_stop_survives_a_cast_cut_off_by_a_crash(tmp_path, memory):
    """F16: a half-written last line doesn't block stop, and the raw files are deleted."""
    s = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", now=1000.0, memory=memory)
    s.preexec("export GITHUB_TOKEN=" + SECRET, str(tmp_path), t=0.5)
    s.precmd(0, t=1.0)
    raw = s.raw_cast_path
    raw.write_text('{"version": 2, "width": 80, "height": 24}\n[0.5, "o", "ok\\r\\n"]\n[0.9, "o", "incomple', encoding="utf-8")
    out = s.stop()
    assert not (tmp_path / "s" / ".spool").exists()
    text = out.read_text(encoding="utf-8")
    assert SECRET not in text
    h, evs = loads_session(text)
    assert validate_session(h, evs) == [] and h["capture"]["cast_lines_skipped"] == 1


def test_purge_deletes_raw_data(tmp_path):
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    s = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none")
    s.preexec("export GITHUB_TOKEN=" + SECRET, str(tmp_path))
    r = subprocess.run([sys.executable, "-m", "capture.live", "purge", "--dir", str(s.dir)], capture_output=True,
                       text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    assert not (s.dir / ".spool").exists()


def test_start_uses_the_in_memory_daemon_by_default():
    """F07: the default capture keeps nothing raw on disk between hooks."""
    import argparse

    from capture.live.__main__ import _use_daemon

    assert _use_daemon(argparse.Namespace(spool=False, daemon=False)) is True
    assert _use_daemon(argparse.Namespace(spool=True, daemon=False)) is False


def test_prefix_streamed_before_the_secret_was_recognisable_is_removed(daemon):
    """F08 (second review): a token whose first part was streamed alone is cleaned in the live file too,
    and live and final placeholders agree."""
    d, work = daemon
    raw = d / ".spool" / "raw.cast"
    first, rest = SECRET[:12], SECRET[12:]
    _write_cast(raw, [[0.5, "o", "$ cat creds\r\n"], [0.6, "o", first]])
    send(d, {"op": "pre", "cmd": "cat creds", "cwd": str(work), "t": 0.5})
    send(d, {"op": "post", "exit": 0, "t": 0.7})
    with (d / "live.events.jsonl").open("a", encoding="utf-8") as fh:  # another writer's line survives the rewrite
        fh.write('{"type": "explanation", "id": "x1", "target": "c1", "text": "kept", "source": "typed"}\n')
    _write_cast(raw, [[0.5, "o", "$ cat creds\r\n"], [0.6, "o", first], [0.8, "o", rest + "\r\n$ "],
                      [1.0, "o", "$ ls\r\nok\r\n"]])
    send(d, {"op": "pre", "cmd": "ls", "cwd": str(work), "t": 0.75})
    send(d, {"op": "post", "exit": 0, "t": 1.2})
    live = (d / "live.events.jsonl").read_text(encoding="utf-8")
    assert first not in live and rest not in live and '"text": "kept"' in live
    _, live_events = _live(d)
    reply = send(d, {"op": "stop"})
    _, final = loads_session(Path(reply["events"]).read_text(encoding="utf-8"))
    out = lambda evs: next(e["output"] for e in evs if e.get("id") == "c1")  # noqa: E731
    assert out(live_events) == out(final) and "<TOKEN_" in out(final)


@pytest.mark.parametrize("memory", [True, False])
@pytest.mark.parametrize("cast", ['{"version": 2}\n[0.5, "o", 17]\n[0.6, "o", "ok\\r\\n"]\n',
                                  '{"version": 2, "wid\n[0.5, "o", "ok\\r\\n"]\n'])
def test_stop_survives_malformed_records_and_a_lost_header(tmp_path, memory, cast):
    """F16 (second review): valid JSON that isn't a record, or a header cut off, doesn't block stop."""
    s = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", now=1000.0, memory=memory)
    s.preexec("export GITHUB_TOKEN=" + SECRET, str(tmp_path), t=0.5)
    s.precmd(0, t=1.0)
    s.raw_cast_path.write_text(cast, encoding="utf-8")
    out = s.stop()
    assert not (tmp_path / "s" / ".spool").exists()
    text = out.read_text(encoding="utf-8")
    h, evs = loads_session(text)
    assert SECRET not in text and validate_session(h, evs) == [] and h["capture"]["cast_lines_skipped"] == 1
    assert "ok" in (tmp_path / "s" / "session.cast").read_text(encoding="utf-8")


def test_stop_reconciles_without_a_new_command(daemon):
    """F08 (round 3): the rest of a token arriving after the last hook is still reconciled at stop."""
    d, work = daemon
    raw = d / ".spool" / "raw.cast"
    first, rest = SECRET[:12], SECRET[12:]
    _write_cast(raw, [[0.5, "o", "$ cat creds\r\n"], [0.6, "o", first]])
    send(d, {"op": "pre", "cmd": "cat creds", "cwd": str(work), "t": 0.5})
    send(d, {"op": "post", "exit": 0, "t": 0.7})
    _write_cast(raw, [[0.5, "o", "$ cat creds\r\n"], [0.6, "o", first], [0.65, "o", rest + "\r\n"]])
    reply = send(d, {"op": "stop"})
    for f in (d / "live.events.jsonl", Path(reply["events"])):
        text = f.read_text(encoding="utf-8")
        assert first not in text and rest not in text, f.name


class _EchoModel:
    """A model whose summary repeats the output it was shown (what a real model may do)."""

    def complete(self, task, evidence_ids, prompt):
        import json as _json

        tgt = _json.loads(prompt.rsplit("Event to annotate:", 1)[1].strip())
        return _json.dumps({"goal": "Read the file", "tool": "cat", "result": "success", "mistake": "none",
                            "summary": "Read " + (tgt.get("output") or "")[:20], "depth": 0})


def test_labels_written_before_a_secret_was_recognisable_are_cleaned(tmp_path):
    """F08 (round 3): an annotation echoing the first half of a token is cleaned in live and final files,
    and the annotator's own history no longer holds it."""
    s = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", cols=80, rows=24, now=1000.0)
    d = CaptureDaemon(s, lambda h: StreamingAnnotator(_EchoModel(), h, model_name="echo"))
    raw = s.dir / ".spool" / "raw.cast"
    first, rest = SECRET[:12], SECRET[12:]
    _write_cast(raw, [[0.5, "o", "$ cat creds\r\n"], [0.6, "o", first]])
    d.handle({"op": "pre", "cmd": "cat creds", "cwd": str(tmp_path), "t": 0.5})
    d.handle({"op": "post", "exit": 0, "t": 0.7})
    assert first in (s.dir / "live.events.jsonl").read_text(encoding="utf-8")  # not recognisable yet
    _write_cast(raw, [[0.5, "o", "$ cat creds\r\n"], [0.6, "o", first], [0.8, "o", rest + "\r\n$ "],
                      [1.0, "o", "$ ls\r\nok\r\n"]])
    d.handle({"op": "pre", "cmd": "ls", "cwd": str(tmp_path), "t": 0.75})
    d.handle({"op": "post", "exit": 0, "t": 1.2})
    assert first[:8] not in json.dumps(d.annotator.history) + json.dumps(d.annotator.labels)
    out = d.handle({"op": "stop"})
    for f in (s.dir / "live.events.jsonl", Path(out["events"])):
        text = f.read_text(encoding="utf-8")
        assert first[:8] not in text and rest[-8:] not in text, f.name
    h, evs = loads_session(Path(out["events"]).read_text(encoding="utf-8"))
    assert validate_session(h, evs) == []


@pytest.mark.parametrize("cast", ["", "{incomplete", '{"version": 2, "wid'])
def test_stop_finishes_when_the_cast_has_no_record_at_all(tmp_path, cast):
    """F16 (round 3): an empty or header-only damaged cast doesn't block stop; the raw file is deleted."""
    s = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", now=1000.0)
    s.preexec("export GITHUB_TOKEN=" + SECRET, str(tmp_path), t=0.5)
    s.precmd(0, t=1.0)
    s.raw_cast_path.write_text(cast, encoding="utf-8")
    out = s.stop(t=1.5)
    assert not (tmp_path / "s" / ".spool").exists()
    text = out.read_text(encoding="utf-8")
    h, evs = loads_session(text)
    assert SECRET not in text and validate_session(h, evs) == []


def test_fragment_scrub_leaves_placeholders_alone_and_is_idempotent(tmp_path):
    """N7 (round 4): a secret containing a placeholder kind ("PASSWORD") must not rewrite
    "<PASSWORD_1>" into "<<PASSWORD_1>_1>", and scrubbing a label twice changes nothing."""
    s = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", cols=80, rows=24,
                      now=1000.0, memory=True)
    d = CaptureDaemon(s)
    assert d.scrubber.scrub_text("DB_PASSWORD=fakePASSWORD123") == "DB_PASSWORD=<PASSWORD_1>"
    label = {"type": "annotation", "id": "a1", "target": "c1", "goal": "Read output", "tool": "cat",
             "result": "success", "mistake": "none", "summary": "Use <PASSWORD_1>"}
    once = d._scrub_label(label)
    assert once["summary"] == "Use <PASSWORD_1>"
    assert d._scrub_label(once) == once
    # a real fragment next to a placeholder is still removed
    frag = d._scrub_label({**label, "summary": "<PASSWORD_1> then fakePASSWOR"})
    assert frag["summary"] == "<PASSWORD_1> then <PASSWORD_1>"
