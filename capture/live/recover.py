"""When the capture daemon dies during a session (KAN-139).

The daemon keeps the session in memory, so if it is killed the hooks have nobody to
talk to. They must not hang or print anything, and the work done after the crash
must not be lost, so each hook that can't reach the daemon:

* appends what it would have sent to ``<dir>/.spool/missed.jsonl`` (mode 0600, raw,
  like spool mode's state; deleted by ``stop`` or ``purge``), and
* leaves a ``daemon.lost`` mark, so later hooks don't wait for a connection again
  (refused connections to localhost take about 2 s each on Windows).

Only a refused connection counts as a dead daemon. A timeout or any other one-off
error loses that one hook, but the daemon isn't written off. ``stop`` and ``purge``
ask the daemon itself (a ping) before they believe the mark: if it still answers,
``stop`` hands it the missed hooks and stops it as usual, so a live daemon holding
raw data is never left running with its spool deleted.

The ``--term`` names given at ``start`` live in the daemon's memory, so the daemon
also keeps them in ``<dir>/.spool/terms.json`` (0600) for a rebuild to scrub with.

``stop`` then rebuilds the session from what survived: the live file (already
scrubbed, with any annotations, corrections and explanations) plus the missed
commands, scrubbed now with the placeholder numbers the live file already used
kept apart. The header says so (``capture.daemon_lost``), and lists the rebuilt
commands as unannotated. What is lost: the output of the missed commands (the raw
cast is deleted, not scrubbed) and their file edits.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import time
from pathlib import Path

from contracts import loads_session
from capture.scrubbing import Scrubber
from capture.scrubbing.core import PLACEHOLDER

from .session import SPOOL, Session

MISSED = "missed.jsonl"
LOST = "daemon.lost"
TERMS = "terms.json"
STORE = "store.json"
LIVE_FILE = "live.events.jsonl"
CARRIED = ("annotation", "correction", "explanation")


def daemon_lost(directory: str | os.PathLike) -> bool:
    return (Path(directory) / SPOOL / LOST).exists()


def note_missed(directory: str | os.PathLike, msg: dict) -> None:
    """Keep a hook message the daemon didn't take; raw, so only in the private spool."""
    spool = Path(directory) / SPOOL
    (spool / LOST).touch()
    fd = os.open(spool / MISSED, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({**msg, "epoch": time.time()}) + "\n")


def save_terms(directory: str | os.PathLike, terms: list[str] | tuple) -> None:
    """Keep the session's extra scrub terms where a rebuild can read them (private: they are names)."""
    fd = os.open(Path(directory) / SPOOL / TERMS, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(list(terms), fh)


def saved_terms(directory: str | os.PathLike) -> list[str]:
    try:
        terms = json.loads((Path(directory) / SPOOL / TERMS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(t) for t in terms] if isinstance(terms, list) else []


def save_store(directory: str | os.PathLike, store: str | os.PathLike | None) -> None:
    """Keep the session store a daemon session goes to (KAN-124), so a rebuild writes there too.
    The daemon holds its state in memory only, so after a crash nothing else knows it."""
    if store is None:
        return
    fd = os.open(Path(directory) / SPOOL / STORE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(str(Path(store).resolve()), fh)


def saved_store(directory: str | os.PathLike) -> str | None:
    try:
        store = json.loads((Path(directory) / SPOOL / STORE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return store if isinstance(store, str) and store else None


def daemon_state(directory: str | os.PathLike, send, timeout: float = 5.0) -> str:
    """Ask the daemon itself: "alive" (it answers), "busy" (it took the connection but didn't answer) or "dead"."""
    # the timeout is over the ~2 s a refused connection to localhost takes on Windows
    try:
        reply = send(directory, {"op": "ping"}, timeout=timeout)
    except TimeoutError:
        return "busy"
    except (OSError, ValueError):
        return "dead"
    return "alive" if reply.get("ok") or reply.get("error") == "stopped" else "dead"


def replay_missed(directory: str | os.PathLike, send) -> int:
    """Give a daemon that turned out to be alive the hooks that were kept for a rebuild, in order."""
    d = Path(directory)
    try:
        header, _ = loads_session((d / LIVE_FILE).read_text(encoding="utf-8"), strict=False)
        started: float | None = dt.datetime.fromisoformat(header["started"]).timestamp()
    except (OSError, ValueError, KeyError):
        started = None
    missed = _missed(d / SPOOL)
    for m in missed:
        epoch = m.pop("epoch", None)
        if started is not None and epoch is not None:
            m["t"] = round(max(epoch - started, 0.0), 6)
        send(d, m, timeout=10)
    (d / SPOOL / MISSED).unlink(missing_ok=True)
    (d / SPOOL / LOST).unlink(missing_ok=True)
    return len(missed)


def _missed(spool: Path) -> list[dict]:
    try:
        lines = (spool / MISSED).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue  # a hook killed mid-write
    return out


def recover(directory: str | os.PathLike, extra_terms: list[str] | tuple = (),
            store: str | os.PathLike | None = None) -> Path:
    """Write ``session.events.jsonl`` from the live file and the missed hooks, and delete the spool.
    With ``store`` (a session started in the session store, KAN-124), write
    ``<store>/<session id>.events.jsonl`` instead and remove the capture folder, as ``stop`` does."""
    d = Path(directory)
    header, events = loads_session((d / LIVE_FILE).read_text(encoding="utf-8"), strict=False)
    base = [dict(e) for e in events if e.get("type") in ("command", "file_edit", "resize")]
    carry = [e for e in events if e.get("type") in CARRIED]
    started = dt.datetime.fromisoformat(header["started"]).timestamp()
    numbers = [int(e["id"][1:]) for e in base if str(e.get("id", ""))[1:].isdigit()]
    state = {
        "id": header["id"], "started_epoch": started, "shell": header.get("shell"),
        "term": header.get("term"), "start_term": header.get("term"), "provenance": header["provenance"],
        "extra_terms": list(extra_terms), "n": max(numbers, default=0) + 1,  # +1: the command in flight at the crash
        "pending": None, "suspended": [], "known_jobs": [], "events": base,
        "store": str(Path(store).resolve()) if store else None,
    }
    s = Session(d, state, memory=True)
    before = len(base)
    for m in _missed(s.spool):
        t = round(max(m.get("epoch", started) - started, 0.0), 6)
        if m.get("op") == "pre":
            s.preexec(str(m.get("cmd", "")), str(m.get("cwd") or "/"), t=t)
        elif m.get("op") == "post":
            s.precmd(int(m.get("exit") or 0), t=t, jobs=m.get("jobs") or [],
                     cols=m.get("cols") or None, rows=m.get("rows") or None)
    rebuilt = [e["id"] for e in state["events"][before:] if e["type"] == "command"]

    scrubber = Scrubber(list(extra_terms))
    counts: dict[str, int] = {}  # placeholders the live file already uses mean other values: don't reuse them
    for text in [json.dumps(e) for e in base + carry]:
        for m in PLACEHOLDER.finditer(text):
            kind, n = m.group()[1:-1].rsplit("_", 1)
            counts[kind] = max(counts.get(kind, 0), int(n))
    scrubber.map.reserve(counts)
    s.raw_cast_path.unlink(missing_ok=True)  # raw; its scrubbed copy would need the lost map to match the live file
    annotated = {e.get("target") for e in carry if e.get("type") == "annotation"}
    # a command whose file edit was annotated is labelled through the edit (the streaming annotator's rule)
    annotated |= {e.get("command_id") for e in base if e["type"] == "file_edit" and e["id"] in annotated}
    unannotated = [e["id"] for e in state["events"] if e["type"] == "command" and e["id"] not in annotated]
    if state["pending"] is not None:  # the shell exited mid-command; stop writes it without an exit code
        unannotated.append(state["pending"]["id"])
    extra: dict = {"capture": {"daemon_lost": True, "rebuilt_from_hooks": len(rebuilt)}}
    if annotated:  # the daemon was annotating: say which events still need it
        extra["annotation"] = {"model": None, "unannotated": unannotated}
    return s.stop(scrubber=scrubber, carry=carry, header_extra=extra)
