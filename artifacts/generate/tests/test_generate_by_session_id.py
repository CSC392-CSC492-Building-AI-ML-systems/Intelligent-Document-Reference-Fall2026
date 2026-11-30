"""``artifacts.generate`` takes session ids from the store, or the newest session, as well as paths (KAN-169)."""

import os
import shutil
from pathlib import Path

from artifacts.generate.__main__ import main
from contracts import store as session_store

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
FIX = REPO / "data" / "samples" / "schema_v1_sessions"


def _store(tmp_path, monkeypatch):
    store = tmp_path / "store"
    store.mkdir()
    for name in ("mock-docker-build", "mock-nginx-port"):
        shutil.copy(FIX / f"{name}.events.jsonl", store)
    os.utime(store / "mock-docker-build.events.jsonl", (1, 1))  # nginx-port is the newest
    monkeypatch.setenv(session_store.ENV, str(store))
    return store


def test_an_id_gives_the_same_script_as_its_path(tmp_path, monkeypatch):
    store = _store(tmp_path, monkeypatch)
    assert main(["script", "mock-nginx-port", "-o", str(tmp_path / "by-id.sh")]) == 0
    assert main(["script", str(store / "mock-nginx-port.events.jsonl"), "-o", str(tmp_path / "by-path.sh")]) == 0
    assert (tmp_path / "by-id.sh").read_text() == (tmp_path / "by-path.sh").read_text()


def test_no_session_means_the_newest_and_ids_mix_with_paths(tmp_path, monkeypatch):
    _store(tmp_path, monkeypatch)
    assert main(["script", "-o", str(tmp_path / "newest.sh")]) == 0
    assert "# Procedure from mock-nginx-port\n" in (tmp_path / "newest.sh").read_text()
    assert main(["dockerfile", "mock-docker-build", str(FIX / "mock-python-venv.events.jsonl"),
                 "-o", str(tmp_path / "Dockerfile")]) == 0
    assert "mock-docker-build, mock-python-venv" in (tmp_path / "Dockerfile").read_text()


def test_an_unknown_id_or_an_empty_store_says_so(tmp_path, monkeypatch, capsys):
    _store(tmp_path, monkeypatch)
    assert main(["script", "no-such-session"]) == 2
    assert "no-such-session" in capsys.readouterr().err
    monkeypatch.setenv(session_store.ENV, str(tmp_path / "empty"))
    assert main(["script"]) == 2
    assert "no finished sessions" in capsys.readouterr().err
