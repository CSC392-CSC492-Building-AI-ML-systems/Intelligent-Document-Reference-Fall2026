"""Live capture session (KAN-26) with scrubbing at stop time (KAN-35).

The shell hooks call ``preexec`` before each command and ``precmd`` after
it. By default a capture daemon (capture/live/daemon.py, KAN-27) holds this
state **in memory** (``memory=True``), so nothing raw is written between
hooks except asciinema's own raw.cast; ``Session.start`` also defaults to
memory. Without the daemon (``start --spool``,
or before KAN-27 is installed, ``memory=False``) each hook is a separate short-lived process
and state lives in a private spool directory (``<dir>/.spool``, mode 0700).
That spool holds raw, unscrubbed data (commands, file snapshots, the raw
.cast), so:

* it is never read by anything except ``stop``;
* ``stop`` scrubs everything with **one** placeholder map (cast, commands,
  outputs, diffs agree on ``<HOST_1>``), writes the scrubbed files, and
  deletes the spool;
* nothing outside the spool is written before scrubbing;
* if ``stop`` cannot finish (a crash left a damaged cast), it still reads
  every complete record; if raw files cannot be deleted it says so and
  exits non-zero instead of pretending; ``purge`` deletes them.

Files written by ``stop``:  ``session.events.jsonl`` (schema v1) and, when a
.cast was recorded, ``session.cast`` (scrubbed), in the capture folder. A
session started with ``store=`` (the session store, contracts/store.py,
KAN-124) is written to ``<store>/<session id>.events.jsonl`` and
``<store>/<session id>.cast`` instead, and its capture folder, live stream
included, is removed: the final file holds everything, so each event is on
disk once.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import stat
import time
import uuid
from pathlib import Path
from typing import Any, Sequence

from contracts import SCHEMA_VERSION, dumps_session
from contracts import store as session_store
from capture.fileedit import Snapshot, targets_for_command
from capture.fileedit.snapshot import scrub_edits
from capture.scrubbing import Recording, Scrubber, scrub_recording, write_cast

from .status import strip_status
from .text import output_between, parse_resize, term_size

SUSPENDED_EXIT = 148  # 128 + SIGTSTP: Ctrl-Z on an editor
SPOOL = ".spool"
STATE = "state.json"
RAW_CAST = "raw.cast"
EVENTS_FILE = "session.events.jsonl"
CAST_FILE = "session.cast"


class RawDataLeft(RuntimeError):
    """Raw capture files could not be deleted. The message names the paths, never contents."""


def read_cast_lenient(text: str, fallback_header: dict | None = None) -> tuple[Recording, int]:
    """Every valid record of a cast, with **absolute** times; the header keeps
    its original ``version``. A line cut off by a crash, or a well-formed line
    that isn't a record (``[0.5, "o", 17]``, a time of 10**1000), is skipped
    and counted. A lost header line is replaced by ``fallback_header``; without
    one, a cast with no header raises ValueError."""
    from .importer import load_cast_tolerant  # imported here: importer needs this module's siblings

    header, events, skipped = load_cast_tolerant(text, fallback_header)
    return Recording(header, strip_status(events)), skipped  # the status line is not something that was run


def remove_raw(spool: Path) -> None:
    """Delete the spool; raise RawDataLeft if anything raw is still there."""
    errors: list[str] = []
    shutil.rmtree(spool, onerror=lambda fn, path, exc: errors.append(path))
    if spool.exists():
        left = sorted(str(p) for p in spool.rglob("*")) or [str(spool)]
        raise RawDataLeft(f"could not delete raw capture data: {', '.join(left[:5])}; "
                          f"delete it by hand or run `python -m capture.live purge --dir {spool.parent}`")


def _private_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p, stat.S_IRWXU)
    except OSError:
        pass


class Session:
    def __init__(self, directory: str | os.PathLike, state: dict[str, Any], memory: bool = False) -> None:
        self.dir = Path(directory)
        self.state = state
        self.memory = memory  # True inside the capture daemon: state never touches disk

    # -- lifecycle ------------------------------------------------------------

    @property
    def spool(self) -> Path:
        return self.dir / SPOOL

    @property
    def raw_cast_path(self) -> Path:
        return self.spool / RAW_CAST

    @classmethod
    def start(
        cls,
        directory: str | os.PathLike,
        *,
        source: str,
        consent: str,
        license: str,
        extra_terms: Sequence[str] = (),
        shell: str | None = None,
        cols: int | None = None,
        rows: int | None = None,
        now: float | None = None,
        memory: bool = True,
        store: str | os.PathLike | None = None,
    ) -> "Session":
        """Start a capture. ``memory=True`` (the default) keeps all state in this
        process; ``memory=False`` is the spool mode for separate hook processes
        and writes raw state to ``<dir>/.spool`` until ``stop``. ``store``: the
        session store the finished session goes to (else ``<dir>``)."""
        d = Path(directory)
        if (d / SPOOL / STATE).exists() or (d / SPOOL / "daemon.json").exists():
            raise FileExistsError(f"a capture is already running in {d}")
        if store is not None:  # the store and its live/ folder: owner only (KAN-124, R6-store-4)
            session_store.make_private_dir(store)
            if d.resolve().parent.name == session_store.LIVE_DIR:
                session_store.make_private_dir(d.resolve().parent)
            session_store.make_private_dir(d)
        _private_dir(d / SPOOL)
        started = time.time() if now is None else now
        state = {
            "id": "live-" + uuid.uuid4().hex[:12],
            "started_epoch": started,
            "shell": shell,
            "term": {"cols": cols, "rows": rows} if cols and rows else None,
            "start_term": {"cols": cols, "rows": rows} if cols and rows else None,
            "provenance": {"source": source, "consent": consent, "license": license},
            "extra_terms": list(extra_terms),
            "n": 0,
            "pending": None,
            "suspended": [],
            "known_jobs": [],
            "events": [],
            "store": str(Path(store).resolve()) if store is not None else None,
        }
        s = cls(d, state, memory)
        s._save()
        return s

    @classmethod
    def load(cls, directory: str | os.PathLike) -> "Session":
        d = Path(directory)
        path = d / SPOOL / STATE
        if not path.exists():
            raise FileNotFoundError(f"no running capture in {d}")
        return cls(d, json.loads(path.read_text(encoding="utf-8")))

    def _save(self) -> None:
        if self.memory:
            return
        tmp = self.spool / (STATE + ".tmp")
        tmp.write_text(json.dumps(self.state), encoding="utf-8")
        os.replace(tmp, self.spool / STATE)

    def _now(self, t: float | None) -> float:
        if t is not None:
            return t
        return round(time.time() - self.state["started_epoch"], 6)

    def _next_id(self, prefix: str) -> str:
        self.state["n"] += 1
        return f"{prefix}{self.state['n']}"

    # -- hooks ----------------------------------------------------------------

    def preexec(self, command: str, cwd: str, t: float | None = None) -> None:
        command = command.strip()
        if not command:
            return
        targets = targets_for_command(command, cwd)
        self.state["pending"] = {
            "id": self._next_id("c"),
            "command": command,
            "cwd": cwd,
            "t": self._now(t),
            "before": Snapshot.take(targets).to_json(),
        }
        self._save()

    def precmd(
        self,
        exit_code: int,
        t: float | None = None,
        *,
        jobs: Sequence[str] = (),
        cols: int | None = None,
        rows: int | None = None,
    ) -> None:
        now = self._now(t)
        jobs = [j for j in jobs if j]
        if cols and rows and self.state["term"] != {"cols": cols, "rows": rows}:
            if self.state["term"] is not None:
                self.state["events"].append(
                    {"type": "resize", "id": self._next_id("r"), "t": now, "cols": cols, "rows": rows}
                )
            self.state["term"] = {"cols": cols, "rows": rows}
            self.state["start_term"] = self.state.get("start_term") or self.state["term"]

        # suspended editors whose job has now finished (B11: vim, ^Z, ls, fg, :wq)
        still = []
        for s in self.state["suspended"]:
            if s["job"] in jobs:
                still.append(s)
            else:
                self._finish_edits(s["pending"], now)
        self.state["suspended"] = still

        p = self.state["pending"]
        if p is not None:
            self.state["events"].append(
                {
                    "type": "command",
                    "id": p["id"],
                    "t": p["t"],
                    "t_end": now,
                    "duration": round(now - p["t"], 6),
                    "command": p["command"],
                    "cwd": p["cwd"],
                    "exit_code": int(exit_code),
                    "output": None,
                    "term": self.state["term"],
                }
            )
            new_jobs = [j for j in jobs if j not in self.state["known_jobs"]]
            if exit_code == SUSPENDED_EXIT and new_jobs and p["before"]["states"]:
                self.state["suspended"].append({"job": new_jobs[-1], "pending": p})
            else:
                self._finish_edits(p, now)
            self.state["pending"] = None
        self.state["known_jobs"] = list(jobs)
        self._save()

    def _finish_edits(self, p: dict[str, Any], t_end: float) -> None:
        before = Snapshot.from_json(p["before"])
        if not before.states:
            return
        after = Snapshot.take(list(before.tools.items()))
        for ev in before.diff(after, t=p["t"], t_end=t_end, command=p["command"], raw=True, command_id=p["id"]):
            ev["id"] = self._next_id("f")
            self.state["events"].append(ev)

    # -- stop: scrub everything, write, delete the spool ------------------------

    def stop(self, cast_path: str | os.PathLike | None = None, t: float | None = None, scrubber: Scrubber | None = None,
             carry: Sequence[dict] = (), cleanup: bool = True, header_extra: dict | None = None) -> Path:
        """Scrub everything, write the session, delete the spool.

        ``carry``: annotation / correction / explanation events already
        written (scrubbed) to the live file; kept when their target exists.
        ``cleanup=False``: leave the capture folder (and its live file) for
        the caller, which merges what was appended meanwhile first (the daemon).
        ``header_extra``: more header fields (ids and counts only, never recorded text)."""
        now = self._now(t)
        for s in self.state["suspended"]:
            self._finish_edits(s["pending"], now)
        self.state["suspended"] = []
        if self.state["pending"] is not None:  # shell exited mid-command
            p = self.state["pending"]
            self.state["events"].append(
                {"type": "command", "id": p["id"], "t": p["t"], "t_end": None, "duration": None,
                 "command": p["command"], "cwd": p["cwd"], "exit_code": None, "output": None,
                 "term": self.state["term"]}
            )
            self.state["pending"] = None

        cast = Path(cast_path) if cast_path else (self.raw_cast_path if self.raw_cast_path.exists() else None)
        scrubber = scrubber or Scrubber(self.state["extra_terms"])
        prov = self.state["provenance"]
        events = [dict(e) for e in self.state["events"]]
        start_term = None

        skipped = 0
        if cast is not None:
            term = self.state.get("start_term") or {}
            fallback = {"version": 2, "timestamp": self.state["started_epoch"],
                        "width": term.get("cols") or 80, "height": term.get("rows") or 24}
            rec, skipped = read_cast_lenient(cast.read_text(encoding="utf-8", errors="replace"), fallback)
            version = rec.header.get("version", 2)
            rec.header = {**rec.header, "version": 2}
            clean, scrubber = scrub_recording(
                rec, extra_terms=self.state["extra_terms"], mapping=scrubber.map,
                source=prov["source"], consent=prov["consent"], license=prov["license"],
            )
            start_term = term_size(clean.header)
            # align hook times (seconds since `start`) with the cast clock
            offset = 0.0
            if isinstance(clean.header.get("timestamp"), (int, float)):
                offset = self.state["started_epoch"] - clean.header["timestamp"]
            for e in events:
                e["t"] = round(e["t"] + offset, 6)
                if e.get("t_end") is not None:
                    e["t_end"] = round(e["t_end"] + offset, 6)
            for e in events:
                if e["type"] == "command":
                    e["output"], e["output_truncated"] = output_between(clean.events, e["t"], e["t_end"],
                                                                                  (start_term or {}).get("rows"))
            # resizes come from the cast when it has them (more exact than hooks)
            cast_resizes = [ev for ev in clean.events if len(ev) >= 3 and ev[1] == "r" and parse_resize(ev[2])]
            if cast_resizes:
                events = [e for e in events if e["type"] != "resize"]
                for i, ev in enumerate(cast_resizes, 1):
                    events.append({"type": "resize", "id": f"r_cast{i}", "t": float(ev[0]), **parse_resize(ev[2])})
            if version == 3:
                prev, rel = 0.0, []
                for ev in clean.events:
                    rel.append([round(ev[0] - prev, 6), *ev[1:]])
                    prev = ev[0]
                clean.events = rel
                clean.header["version"] = 3
            session_store.write_atomic(self._out(CAST_FILE), write_cast(clean))

        # commands and cwds: scrub together so values learned in one spread to all
        cmds = [e for e in events if e["type"] == "command"]
        if cast is None:  # with a .cast, its scrub already decided from the shell's own answer and the prompt
            _hide_unknown_commands(cmds, scrubber)
        texts = [e["command"] for e in cmds] + [e["cwd"] or "" for e in cmds]
        clean_texts = scrubber.scrub_texts(texts) if texts else []
        for e, c, w in zip(cmds, clean_texts[: len(cmds)], clean_texts[len(cmds) :]):
            e["command"] = c
            e["cwd"] = w if e["cwd"] is not None else None
        edits = scrub_edits([e for e in events if e["type"] == "file_edit"], scrubber)
        edit_by_id = {e["id"]: e for e in edits}
        events = [edit_by_id.get(e["id"], e) if e["type"] == "file_edit" else e for e in events]
        events.sort(key=lambda e: (e["t"], {"resize": 0, "command": 1, "file_edit": 2}.get(e["type"], 3)))
        ids = {e["id"] for e in events}
        for e in carry:  # annotations first, then what refers to them
            if e.get("type") in ("annotation", "explanation") and e.get("target") in ids and e.get("id") not in ids:
                events.append(e)
                ids.add(e["id"])
        for e in carry:
            if e.get("type") == "correction" and e.get("target") in ids and e.get("id") not in ids:
                events.append(e)
                ids.add(e["id"])

        header = {
            "type": "session",
            "schema": SCHEMA_VERSION,
            "id": self.state["id"],
            "origin": "live",
            "started": dt.datetime.fromtimestamp(self.state["started_epoch"], dt.timezone.utc).isoformat(),
            "shell": self.state["shell"],
            "term": start_term or self.state.get("start_term"),
            "provenance": prov,
            "redaction": {"version": _version(), "replaced": scrubber.map.counts()},
        }
        if skipped:
            header["capture"] = {"cast_lines_skipped": skipped}
        for key, value in (header_extra or {}).items():
            header[key] = {**header[key], **value} if isinstance(header.get(key), dict) else value
        out = self._out(EVENTS_FILE)
        session_store.write_atomic(out, dumps_session(header, events))  # a reader never sees half a session
        remove_raw(self.spool)
        if cleanup and self.state.get("store"):
            self.remove_capture_dir()
        return out

    def _out(self, name: str) -> Path:
        """Where a finished file goes: the capture folder, or the store under the session id."""
        store = self.state.get("store")
        if not store:
            return self.dir / name
        session_store.make_private_dir(store)
        if name == CAST_FILE:
            return session_store.cast_path(store, self.state["id"])
        return session_store.session_path(store, self.state["id"])

    def remove_capture_dir(self, live_files: Sequence[Path] | None = None) -> list[str]:
        """The live stream is merged into the final file, so it goes, and the capture folder with it
        when nothing else was left there (a user's own files are never deleted). A file that can't
        be deleted (on Windows, one another program has open) is kept: returns the names left."""
        left = []
        for f in [self.dir / session_store.LIVE_FILE] if live_files is None else live_files:
            try:
                f.unlink(missing_ok=True)
            except OSError:
                left.append(str(f))
        try:
            self.dir.rmdir()
        except OSError:
            pass
        return left


COMMAND_NOT_FOUND = 127  # what bash, zsh and sh exit with for a line they couldn't run


def _hide_unknown_commands(cmds: list[dict], scrubber: Scrubber) -> None:
    """A one-word command the shell couldn't run is likely a password typed at the wrong moment
    (KAN-157). The recording's output already names it when a .cast was recorded; this covers the
    hooks alone. The value goes into the shared map, so the scrub that follows replaces it in every
    command and directory, the same as a password learned from the recording."""
    from capture.scrubbing.detect import PASSWORD
    from capture.scrubbing.typed import hide_unknown_command

    lines = [(e, (e.get("command") or "").strip()) for e in cmds]
    dirs = {e.get("cwd") or "" for e in cmds}
    for e, word in lines:
        if e.get("exit_code") != COMMAND_NOT_FOUND or not word or any(ch.isspace() for ch in word):
            continue
        elsewhere = any(word in c for other, c in lines if c != word) or any(word in d for d in dirs)
        as_command = any(c.split()[:1] == [word] and len(c.split()) > 1 or f"install {word}" in c for _, c in lines)
        if scrubber.map.lookup(word) is None and hide_unknown_command(word, used_elsewhere=elsewhere,
                                                                      used_as_command=as_command):
            scrubber.map.get(PASSWORD, word)


def _version() -> str:
    from capture.scrubbing import REDACTION_VERSION

    return REDACTION_VERSION
