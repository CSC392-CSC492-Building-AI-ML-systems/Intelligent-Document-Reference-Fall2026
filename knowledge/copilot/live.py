"""Keeps the session tools up to date with a folder of session files (KAN-99, KAN-100).

Capture's daemon appends each finished command to <run>/live.events.jsonl, already
scrubbed, so a failure from a moment ago can be read with its trimmed error output.
Only scrubbed session files are read, never the raw spool next to them.

A file is read again only when it changes, and only its session is updated, so a
hint stays fast with years of recordings while a session is being captured.

The servers that answer from sessions (sessions.server, agent.server and the hint
API) keep one of these and call ``fresh()`` before each request (KAN-136): a
session that stops while they run, or a session file that is deleted, is in or out
of their results by the next request, with no restart and no file-watching
dependency. ``fresh()`` lists the folder at most once per ``min_interval`` seconds.

The folder may not exist yet, or hold no session file yet (the session store
before the first capture starts or stops, say only an empty live/): ``fallback``
(the mock sessions) is then served instead, until the first session file appears
(review R6-store-7, KAN-124: the same rule as ``resolve_session_dir``).
"""
import time
from pathlib import Path
from typing import Optional

from search.index import Index
from sessions.adapter import LIVE_FILE, SPOOL, adapt, has_sessions, read_session, session_files
from sessions.events import Event
from sessions.tools import SessionTools

Stamp = tuple[int, int]


class LiveSessions:
    def __init__(self, directory: Path, index: Optional[Index] = None, tools: Optional[SessionTools] = None,
                 min_interval: float = 1.0, fallback: Optional[list[Event]] = None):
        """tools: keep these up to date (agent.server shares its tools' index with documents) instead of new ones.
        fallback: sessions to serve while the folder holds no session file (they may already be in tools)."""
        self.directory = Path(directory)
        self.tools = tools if tools is not None else SessionTools([], index=index or Index())
        self.min_interval = min_interval
        self.fallback: dict[str, list[Event]] = {}
        for event in fallback or []:
            self.fallback.setdefault(event.session_id, []).append(event)
        self.fallback_on = bool(set(self.fallback) & {e.session_id for e in self.tools.events})
        self.checked = 0.0  # time.monotonic() of the last refresh
        self.files: dict[Path, tuple[Stamp, Optional[tuple[str, list[Event]]]]] = {}  # stamp, (session id, events)
        self.current: dict[str, tuple[Path, Stamp]] = {}  # the file each session's events came from
        self.refresh()

    def fresh(self) -> SessionTools:
        """refresh(), unless the folder was listed less than min_interval seconds ago."""
        if time.monotonic() - self.checked >= self.min_interval:
            self.refresh()
        return self.tools

    def refresh(self) -> SessionTools:
        """The tools, with any session file added, changed or removed since last time applied."""
        self.checked = time.monotonic()
        self._use_fallback(bool(self.fallback) and not has_sessions(self.directory))  # resolve_session_dir's rule
        seen: dict[Path, Stamp] = {}
        for path in session_files(self.directory):
            try:
                stat = path.stat()
            except OSError:  # removed while listing
                continue
            seen[path] = (stat.st_mtime_ns, stat.st_size)
        for path in [p for p in self.files if p not in seen]:
            del self.files[path]
        for path, stamp in seen.items():
            if path not in self.files or self.files[path][0] != stamp:
                try:
                    session = read_session(path)
                except OSError:  # removed (or, on Windows, being replaced) since it was listed: gone for now
                    self.files.pop(path, None)
                    continue
                self.files[path] = (stamp, (session[0]["id"], adapt(*session)) if session else None)

        winners: dict[str, tuple[Path, Stamp]] = {}
        for path, (stamp, parsed) in sorted(self.files.items()):
            if parsed:
                known = winners.get(parsed[0])
                if known is None or known[0].name == LIVE_FILE:  # the final file replaces the live stream
                    winners[parsed[0]] = (path, stamp)
        for session_id in set(self.current) - set(winners):
            self.tools.remove_session(session_id)
        for session_id, winner in winners.items():
            if self.current.get(session_id) != winner:
                self.tools.update_session(session_id, self.files[winner[0]][1][1])
        self.current = winners
        return self.tools

    def _use_fallback(self, on: bool) -> None:
        if on == self.fallback_on:
            return
        for session_id, events in self.fallback.items():
            if on:
                self.tools.update_session(session_id, events)
            else:
                self.tools.remove_session(session_id)
        self.fallback_on = on

    def is_capturing(self) -> bool:
        """Whether a session is being captured now. Capture's spool exists only while it runs, and nothing in it is read."""
        return any(path.name == LIVE_FILE and (path.parent / SPOOL).is_dir() for path, _ in self.current.values())
