"""Where finished sessions live, so every stage finds the same files (KAN-124).

    <store>/                              $AUTODOCS_SESSIONS, else ~/.autodocs/sessions
      <session id>.events.jsonl           one finished session: capture's events plus every annotation,
                                          correction and explanation written while it ran
      <session id>.cast                   its scrubbed recording, when there is one
      live/<capture>/                     a capture that is still running (removed at stop)
        .spool/                           raw data, private, read only by capture's stop
        live.events.jsonl                 the scrubbed stream that tagging, review and hints tail

Readers of finished sessions (dashboard, post-mortem, training export) use
``finished_files``: every ``*.events.jsonl`` under the folder except live
streams and anything in a spool. That also finds the older per-folder layout
(``runs/s1/session.events.jsonl``, what ``capture.live start --dir`` writes),
so an explicit folder keeps working. Readers that want sessions still being
captured (knowledge's hints) add the live streams and keep the final file
when both exist for one session id.

knowledge/ can't import this package (it runs from its own folder), so
``knowledge/sessions/adapter.py`` repeats ``ENV`` and ``default_dir``;
``contracts/tests/test_store.py`` checks the two agree.
"""

from __future__ import annotations

import os
import re
import secrets
import time
from pathlib import Path

ENV = "AUTODOCS_SESSIONS"
SUFFIX = ".events.jsonl"
CAST_SUFFIX = ".cast"
LIVE_DIR = "live"
LIVE_FILE = "live.events.jsonl"
SPOOL = ".spool"
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def default_dir() -> Path:
    """The one default session folder for every stage."""
    env = os.environ.get(ENV)
    return Path(env).expanduser() if env else Path.home() / ".autodocs" / "sessions"


def safe_name(session_id: str) -> str:
    """A session id as a file name: ids are ``live-<hex>`` or ``import-<hex>``, but never trust that."""
    name = _UNSAFE.sub("_", session_id).lstrip(".")
    return name or "session"


def session_path(store: str | os.PathLike, session_id: str) -> Path:
    """Where a finished session is written in the store; unique because session ids are."""
    return Path(store) / (safe_name(session_id) + SUFFIX)


def cast_path(store: str | os.PathLike, session_id: str) -> Path:
    return Path(store) / (safe_name(session_id) + CAST_SUFFIX)


def new_capture_dir(store: str | os.PathLike | None = None) -> Path:
    """A fresh working folder for a capture that is starting, under ``<store>/live/``."""
    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    return Path(store or default_dir()) / LIVE_DIR / f"{stamp}-{secrets.token_hex(3)}"


def _excluded(path: Path, root: Path) -> bool:
    parts = path.relative_to(root).parts
    return SPOOL in parts


def finished_files(directory: str | os.PathLike) -> list[Path]:
    """Every finished session file under a folder: not a live stream, nothing in a spool. Sorted."""
    root = Path(directory)
    if not root.is_dir():
        return []
    return sorted(p for p in root.rglob("*" + SUFFIX) if p.is_file() and p.name != LIVE_FILE and not _excluded(p, root))


def live_files(directory: str | os.PathLike) -> list[Path]:
    """Every live stream under a folder (captures still running, or stopped with the older per-folder layout)."""
    root = Path(directory)
    if not root.is_dir():
        return []
    return sorted(p for p in root.rglob(LIVE_FILE) if p.is_file() and not _excluded(p, root))


def find(ref: str | os.PathLike | None, store: str | os.PathLike | None = None) -> Path:
    """A session file from what a user typed: a path, a session id in the store, or nothing (the newest one)."""
    store = Path(store or default_dir())
    if ref is None:
        files = finished_files(store)
        if not files:
            raise FileNotFoundError(f"no finished sessions in {store}")
        return max(files, key=lambda p: p.stat().st_mtime)
    p = Path(ref)
    if p.is_file():
        return p
    by_id = session_path(store, str(ref))
    if by_id.is_file():
        return by_id
    raise FileNotFoundError(f"{ref}: not a file, and no session with that id in {store}")
