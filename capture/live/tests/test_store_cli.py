"""The capture CLI with no paths uses the session store (KAN-124): start runs a real daemon in a new
folder under <store>/live/, stop finds it through $CAPTURE_DIR and writes <store>/<id>.events.jsonl."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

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
