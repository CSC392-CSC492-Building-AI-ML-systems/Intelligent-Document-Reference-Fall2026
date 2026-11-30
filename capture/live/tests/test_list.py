"""``python -m capture.live list`` (KAN-166): the sessions in the store and the captures not stopped yet."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from contracts import store as session_store

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
SAMPLES = REPO / "data" / "samples" / "schema_v1_sessions"


def _list(store: Path, *extra: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(REPO), session_store.ENV: str(store)}
    return subprocess.run([sys.executable, "-m", "capture.live", "list", *extra],
                          capture_output=True, text=True, env=env)


def _store(tmp_path: Path) -> Path:
    store = tmp_path / "store"
    store.mkdir()
    for name in ("mock-nginx-port", "mock-docker-build"):
        shutil.copy(SAMPLES / f"{name}.events.jsonl", store)
    first = (SAMPLES / "mock-docker-build.events.jsonl").read_text(encoding="utf-8").splitlines()[0]
    (store / "untagged.events.jsonl").write_text(first.replace('"mock-docker-build"', '"untagged"') + "\n",
                                                 encoding="utf-8")
    (store / "broken.events.jsonl").write_text("not json\n", encoding="utf-8")
    live = store / session_store.LIVE_DIR / "20261130T190000-abc123"
    (live / session_store.SPOOL).mkdir(parents=True)
    events = (SAMPLES / "mock-docker-build.events.jsonl").read_text(encoding="utf-8").splitlines()
    (live / session_store.LIVE_FILE).write_text("\n".join(events[:3]) + "\n", encoding="utf-8")
    return store


def test_list_shows_each_session_its_stage_and_the_capture_not_stopped(tmp_path):
    store = _store(tmp_path)
    r = _list(store)  # no --store: $AUTODOCS_SESSIONS
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert lines[0] == f"Session store: {store}  (4 sessions)"
    row = {line.split()[2]: line for line in lines if line.startswith("  20")}
    assert "Reviewed" in row["mock-nginx-port"] and "fixtures / synthetic" in row["mock-nginx-port"]
    assert "Tagged" in row["mock-docker-build"]
    assert any("broken.events.jsonl" in line and "unreadable" in line for line in lines)
    assert lines.index(row["mock-docker-build"]) < lines.index(row["mock-nginx-port"])  # newest first
    live = store / session_store.LIVE_DIR / "20261130T190000-abc123"
    assert f"  {live}  " in r.stdout and "so far" in r.stdout


def test_list_json_counts_commands_and_prints_no_command_text(tmp_path):
    store = _store(tmp_path)
    r = _list(store, "--json", "--store", str(store))
    data = json.loads(r.stdout)
    by_id = {s["id"]: s for s in data["sessions"] if s["id"]}
    assert by_id["mock-nginx-port"]["commands"] == 8 and by_id["untagged"] == {**by_id["untagged"], "commands": 0,
                                                                              "stage": "Scrubbed"}
    assert [c["folder"] for c in data["capturing"]] == ["20261130T190000-abc123"]
    assert data["capturing"][0]["commands"] == sum('"type": "command"' in line for line in
                                                   (SAMPLES / "mock-docker-build.events.jsonl")
                                                   .read_text(encoding="utf-8").splitlines()[:3])
    commands = [json.loads(line)["command"] for line in (SAMPLES / "mock-nginx-port.events.jsonl")
                .read_text(encoding="utf-8").splitlines() if '"type": "command"' in line]
    assert not any(c in r.stdout for c in commands) and not any(c in _list(store).stdout for c in commands)


def test_list_on_an_empty_store_says_how_to_add_one(tmp_path):
    r = _list(tmp_path / "missing")
    assert r.returncode == 0
    assert "(0 sessions)" in r.stdout and "No sessions yet" in r.stdout and "Not stopped" not in r.stdout
