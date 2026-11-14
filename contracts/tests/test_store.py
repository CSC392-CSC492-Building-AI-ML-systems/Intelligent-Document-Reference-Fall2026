"""The session store layout (KAN-124): which files are finished sessions, and one default path."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from contracts import store

ROOT = Path(__file__).resolve().parents[2]


def _touch(p: Path) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{}\n", encoding="utf-8")
    return p


def test_finished_files_skip_live_streams_and_spools(tmp_path):
    flat = _touch(tmp_path / "live-abc.events.jsonl")
    older = _touch(tmp_path / "runs" / "s1" / "session.events.jsonl")
    live = _touch(tmp_path / "live" / "x" / "live.events.jsonl")
    _touch(tmp_path / "runs" / "s1" / "live.events.jsonl")
    _touch(tmp_path / "live" / "x" / ".spool" / "raw.events.jsonl")
    _touch(tmp_path / "notes.jsonl")
    assert store.finished_files(tmp_path) == sorted([flat, older])
    assert store.live_files(tmp_path) == sorted([live, tmp_path / "runs" / "s1" / "live.events.jsonl"])
    assert store.finished_files(tmp_path / "missing") == []


def test_a_store_under_a_dot_folder_is_still_read(tmp_path):
    """~/.autodocs/sessions: only a spool *inside* the store is skipped, not a dot folder above it."""
    root = tmp_path / ".autodocs" / "sessions"
    f = _touch(root / "a.events.jsonl")
    assert store.finished_files(root) == [f]


def test_names_and_lookup(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV, str(tmp_path))
    assert store.default_dir() == tmp_path
    assert store.session_path(tmp_path, "live-1a2b") == tmp_path / "live-1a2b.events.jsonl"
    assert store.session_path(tmp_path, "../../etc/x").parent == tmp_path  # an id never leaves the store
    a = _touch(store.session_path(tmp_path, "a"))
    assert store.find("a") == a and store.find(str(a)) == a and store.find(None) == a
    with pytest.raises(FileNotFoundError):
        store.find("nope")
    assert store.new_capture_dir().parent == tmp_path / store.LIVE_DIR
    monkeypatch.delenv(store.ENV)
    assert store.default_dir() == Path.home() / ".autodocs" / "sessions"


def test_knowledge_uses_the_same_default(tmp_path, monkeypatch):
    """knowledge/ repeats the default because it can't import contracts; the two must agree."""
    pytest.importorskip("pydantic")
    sys.path.insert(0, str(ROOT / "knowledge"))
    try:
        from sessions import adapter
    except ImportError as e:
        pytest.skip(f"knowledge/ dependencies are not installed: {e}")
    finally:
        sys.path.remove(str(ROOT / "knowledge"))
    assert adapter.STORE_ENV == store.ENV and adapter.LIVE_FILE == store.LIVE_FILE and adapter.SPOOL == store.SPOOL
    monkeypatch.setenv(store.ENV, str(tmp_path))
    assert adapter.default_session_dir() == store.default_dir()
    monkeypatch.delenv(store.ENV)
    assert adapter.default_session_dir() == store.default_dir()
