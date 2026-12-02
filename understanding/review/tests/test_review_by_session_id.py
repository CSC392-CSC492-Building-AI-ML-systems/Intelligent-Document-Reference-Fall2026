"""``understanding.review`` takes a session id from the store, or the newest session, as well as a path (KAN-169)."""

import os
import shutil
from pathlib import Path

from contracts import store as session_store
from understanding.review.__main__ import main

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
FIX = REPO / "data" / "samples" / "schema_v1_sessions"


def _store(tmp_path, monkeypatch):
    store = tmp_path / "store"
    store.mkdir()
    for name in ("mock-docker-build", "mock-nginx-port"):
        shutil.copy(FIX / f"{name}.events.jsonl", store)
    os.utime(store / "mock-nginx-port.events.jsonl", (1, 1))  # docker-build is the newest
    monkeypatch.setenv(session_store.ENV, str(store))
    return store


def test_list_by_id_and_by_default_the_newest(tmp_path, monkeypatch, capsys):
    _store(tmp_path, monkeypatch)
    assert main(["list", "mock-nginx-port"]) == 0
    by_id = capsys.readouterr().out
    assert main(["list", str(FIX / "mock-nginx-port.events.jsonl")]) == 0
    assert capsys.readouterr().out == by_id
    assert main(["list"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "5 annotation(s)"  # mock-docker-build's


def test_accept_by_id_writes_to_the_store_file(tmp_path, monkeypatch):
    store = _store(tmp_path, monkeypatch)
    before = (store / "mock-docker-build.events.jsonl").read_text(encoding="utf-8")
    assert main(["accept", "mock-docker-build", "a3", "--author", "jack"]) == 0
    after = (store / "mock-docker-build.events.jsonl").read_text(encoding="utf-8")
    assert after.startswith(before) and '"type": "correction"' in after[len(before):]


def test_an_unknown_id_says_where_it_looked(tmp_path, monkeypatch, capsys):
    store = _store(tmp_path, monkeypatch)
    assert main(["list", "no-such-session"]) == 2
    assert str(store) in capsys.readouterr().err
