"""Keeps the session tools up to date with a folder of session files (KAN-99).

Capture's daemon appends each finished command to <run>/live.events.jsonl, already
scrubbed, so a failure from a moment ago can be read with its trimmed error output.
Only scrubbed session files are read, never the raw spool next to them.
"""
from pathlib import Path
from typing import Optional

from search.index import Index
from sessions.adapter import load_event_sessions, session_files
from sessions.tools import SessionTools


class LiveSessions:
    def __init__(self, directory: Path, index: Optional[Index] = None):
        self.directory = Path(directory)
        self.index = index or Index()
        self.stamps: dict[Path, tuple[int, int]] = {}
        self.tools = SessionTools([], index=self.index)
        self.refresh()

    def refresh(self) -> SessionTools:
        """The tools, rebuilt if a session file was added, changed or removed since last time."""
        stamps = {}
        for path in session_files(self.directory):
            try:
                stat = path.stat()
            except OSError:  # removed while listing
                continue
            stamps[path] = (stat.st_mtime_ns, stat.st_size)
        if stamps != self.stamps:
            self.stamps = stamps
            self.tools = SessionTools(load_event_sessions(self.directory), index=self.index)
        return self.tools
