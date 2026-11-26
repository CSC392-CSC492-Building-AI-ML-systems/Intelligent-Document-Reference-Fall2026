"""The capture CLI with no paths uses the session store (KAN-124): start runs a real daemon in a new
folder under <store>/live/, stop finds it through $CAPTURE_DIR and writes <store>/<id>.events.jsonl."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from contracts import loads_session, validate_session
from contracts import store as session_store

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
PROV = ["--source", "t", "--consent", "synthetic", "--license", "none"]


def _cli(env, *args):
    return subprocess.run([sys.executable, "-m", "capture.live", *args], capture_output=True, text=True, env=env)


def test_start_and_stop_with_no_paths_use_the_store(tmp_path):
    store = tmp_path / "store"
    env = {**os.environ, "PYTHONPATH": str(REPO), session_store.ENV: str(store)}
    env.pop("CAPTURE_DIR", None)
    r = _cli(env, "start", "--shell", "bash", *PROV)
    assert r.returncode == 0, r.stderr
    exports = dict(line[len("export "):].split("=", 1) for line in r.stdout.splitlines() if line.startswith("export "))
    capture_dir = Path(shlex.split(exports["CAPTURE_DIR"])[0])
    assert capture_dir.parent == (store / session_store.LIVE_DIR).resolve()
    env["CAPTURE_DIR"] = str(capture_dir)
    try:
        assert _cli(env, "hook", "pre", "--dir", str(capture_dir), "--cwd", str(tmp_path), "--cmd=make").returncode == 0
        assert _cli(env, "hook", "post", "--dir", str(capture_dir), "--exit", "2").returncode == 0
        assert (capture_dir / session_store.LIVE_FILE).exists()
    finally:
        r = _cli(env, "stop")  # no --dir: $CAPTURE_DIR
    assert r.returncode == 0, r.stderr
    out = Path(json.loads(r.stdout)["events"])
    h, evs = loads_session(out.read_text(encoding="utf-8"))
    assert out == session_store.session_path(store.resolve(), h["id"]) and validate_session(h, evs) == []
    assert [e["command"] for e in evs if e["type"] == "command"] == ["make"]
    assert not capture_dir.exists() and session_store.finished_files(store) == [out]


def test_stop_without_a_capture_says_which(tmp_path):
    env = {**os.environ, "PYTHONPATH": str(REPO), session_store.ENV: str(tmp_path / "store")}
    env.pop("CAPTURE_DIR", None)
    r = _cli(env, "stop")
    assert r.returncode != 0 and "CAPTURE_DIR" in r.stderr


def test_import_with_no_output_writes_to_the_store(tmp_path):
    store = tmp_path / "store"
    env = {**os.environ, "PYTHONPATH": str(REPO), session_store.ENV: str(store)}
    src = tmp_path / "old.cast"
    src.write_text('{"version": 2, "width": 80, "height": 24}\n[0.1, "o", "$ "]\n[0.2, "o", "ls\r\n"]\n'
                   '[0.3, "o", "x\r\n"]\n[0.4, "o", "$ "]\n', encoding="utf-8")
    r = _cli(env, "import", str(src), *PROV)
    assert r.returncode == 0, r.stderr
    (out,) = session_store.finished_files(store)
    h, _ = loads_session(out.read_text(encoding="utf-8"))
    assert out == session_store.session_path(store, h["id"])


def _import(env, src, *extra):
    return _cli(env, "import", str(src), *PROV, *extra)


def test_import_again_never_overwrites_a_session_silently(tmp_path):
    """R6-store-2: the import id is a hash of the cast, so the same recording maps to the same file."""
    store = tmp_path / "store"
    env = {**os.environ, "PYTHONPATH": str(REPO), session_store.ENV: str(store)}
    src = tmp_path / "old.cast"
    src.write_text('{"version": 2, "width": 80, "height": 24}\n[0.1, "o", "$ "]\n[0.2, "o", "make deploy\r\n"]\n'
                   '[0.3, "o", "Error 2\r\n"]\n[0.4, "o", "$ "]\n', encoding="utf-8")
    assert _import(env, src).returncode == 0
    (out,) = session_store.finished_files(store)
    h, evs = loads_session(out.read_text(encoding="utf-8"))
    cmd = next(e for e in evs if e["type"] == "command")
    evs.append({"type": "annotation", "id": "a1", "target": cmd["id"], "summary": "reviewed by a person", "tags": []})
    from contracts import dumps_session

    out.write_text(dumps_session(h, evs), encoding="utf-8")
    before = out.read_bytes()
    r = _import(env, src, "--term", "deploy")
    assert r.returncode != 0 and "--force" in r.stderr and out.read_bytes() == before
    assert _import(env, src, "--term", "deploy", "--force").returncode == 0
    assert "annotation" not in [e["type"] for e in loads_session(out.read_text(encoding="utf-8"))[1]]


def test_a_second_start_in_the_same_shell_is_refused(tmp_path):
    """R6-store-3: a second start would re-point the hooks and orphan the first daemon."""
    store = tmp_path / "store"
    env = {**os.environ, "PYTHONPATH": str(REPO), session_store.ENV: str(store)}
    env.pop("CAPTURE_DIR", None)
    r = _cli(env, "start", "--shell", "bash", *PROV)
    assert r.returncode == 0, r.stderr
    exports = dict(line[len("export "):].split("=", 1) for line in r.stdout.splitlines() if line.startswith("export "))
    capture_dir = Path(shlex.split(exports["CAPTURE_DIR"])[0])
    env["CAPTURE_DIR"] = str(capture_dir)
    try:
        again = _cli(env, "start", "--shell", "bash", *PROV)
        assert again.returncode != 0 and "already running" in again.stderr and "stop" in again.stderr
        same_dir = _cli({**env, "CAPTURE_DIR": ""}, "start", "--dir", str(capture_dir), "--shell", "bash", *PROV)
        assert same_dir.returncode != 0 and "already running" in same_dir.stderr
        assert [p.name for p in (store / session_store.LIVE_DIR).iterdir()] == [capture_dir.name]
    finally:
        assert _cli(env, "stop").returncode == 0


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_the_store_is_private(tmp_path):
    """R6-store-4: sessions are scrubbed but still hold commands, paths, output and diffs."""
    import stat

    store = tmp_path / "home" / ".autodocs" / "sessions"
    env = {**os.environ, "PYTHONPATH": str(REPO), session_store.ENV: str(store)}
    env.pop("CAPTURE_DIR", None)
    old = os.umask(0o022)
    try:
        r = _cli(env, "start", "--shell", "bash", *PROV)
        assert r.returncode == 0, r.stderr
        exports = dict(line[len("export "):].split("=", 1) for line in r.stdout.splitlines() if line.startswith("export "))
        capture_dir = Path(shlex.split(exports["CAPTURE_DIR"])[0])
        env["CAPTURE_DIR"] = str(capture_dir)
        _cli(env, "hook", "pre", "--dir", str(capture_dir), "--cwd", str(tmp_path), "--cmd=make")
        _cli(env, "hook", "post", "--dir", str(capture_dir), "--exit", "0")
        mode = lambda p: stat.S_IMODE(p.stat().st_mode)  # noqa: E731
        for d in (store.parent, store, store / session_store.LIVE_DIR, capture_dir):
            assert mode(d) == 0o700, d
        assert mode(capture_dir / session_store.LIVE_FILE) == 0o600
        r = _cli(env, "stop")
        assert r.returncode == 0, r.stderr
        assert mode(Path(json.loads(r.stdout)["events"])) == 0o600
    finally:
        os.umask(old)


def test_a_copy_of_a_session_is_read_once(tmp_path):
    """R6-store-6: every reader of finished_files sees one file per session id, as knowledge does."""
    store = tmp_path / "store"
    src = REPO / "data" / "samples" / "schema_v1_sessions"
    one = sorted(src.glob("*.events.jsonl"))[0]
    (store / "backup").mkdir(parents=True)
    (store / one.name).write_bytes(one.read_bytes())
    (store / "backup" / one.name).write_bytes(one.read_bytes())
    assert len(session_store.finished_files(store)) == 1
    from web.dashboard.pages import render_home

    assert render_home(store).count('<tr id="s-') == 1  # one row; a row can link to its session more than once


def _alive(pid):
    if os.name == "nt":  # os.kill(pid, 0) would terminate it on Windows
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:  # a killed process nobody reaped yet is a zombie: gone for this test
        return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
    except OSError:
        return True


def test_a_killed_daemon_still_writes_its_session_to_the_store(tmp_path):
    """KAN-124 with KAN-139: after a daemon crash, stop rebuilds the session from the live file and the
    hooks it missed. That session goes to <store>/<id>.events.jsonl like any other, not into the
    capture folder, and the capture folder is removed. The daemon keeps the store in .spool/store.json,
    since its state was only in memory."""
    import signal
    import time

    store = tmp_path / "store"
    env = {**os.environ, "PYTHONPATH": str(REPO), session_store.ENV: str(store)}
    env.pop("CAPTURE_DIR", None)
    r = _cli(env, "start", "--shell", "bash", *PROV)
    assert r.returncode == 0, r.stderr
    exports = dict(line[len("export "):].split("=", 1) for line in r.stdout.splitlines() if line.startswith("export "))
    capture_dir = Path(shlex.split(exports["CAPTURE_DIR"])[0])
    env["CAPTURE_DIR"] = str(capture_dir)
    pid = json.loads((capture_dir / ".spool" / "daemon.json").read_text(encoding="utf-8"))["pid"]
    try:
        assert _cli(env, "hook", "pre", "--dir", str(capture_dir), "--cwd", str(tmp_path), "--cmd=echo one").returncode == 0
        assert _cli(env, "hook", "post", "--dir", str(capture_dir), "--exit", "0").returncode == 0
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        deadline = time.monotonic() + 15
        while _alive(pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not _alive(pid), "the daemon wasn't killed"
        assert _cli(env, "hook", "pre", "--dir", str(capture_dir), "--cwd", str(tmp_path), "--cmd=echo two").returncode == 0
        assert _cli(env, "hook", "post", "--dir", str(capture_dir), "--exit", "4").returncode == 0
    finally:
        r = _cli(env, "stop")
    assert r.returncode == 0, r.stderr
    out = Path(json.loads(r.stdout)["events"])
    h, evs = loads_session(out.read_text(encoding="utf-8"))
    assert out == session_store.session_path(store.resolve(), h["id"]) and validate_session(h, evs) == []
    assert h["capture"]["daemon_lost"] is True
    assert [(e["command"], e["exit_code"]) for e in evs if e["type"] == "command"] == [("echo one", 0), ("echo two", 4)]
    assert not capture_dir.exists() and session_store.finished_files(store) == [out]
