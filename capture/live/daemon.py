"""Capture daemon: live streaming of scrubbed events (KAN-27).

One process per session keeps the session state, file snapshots and the
placeholder map **in memory**, so nothing raw is written between hooks
(only asciinema's own raw.cast, deleted at stop). Each closed command is
scrubbed immediately with the session's map and:

* appended to ``<dir>/live.events.jsonl`` (header first; scrubbed only),
  which tagging (Group 2) and the goal tree can tail;
* fed to an in-process ``StreamingAnnotator`` (optional), whose annotations
  are appended to the same file.

At ``stop`` the whole session is written again (``session.events.jsonl`` and
``session.cast``, or ``<store>/<session id>.events.jsonl`` and ``.cast`` for a
session started with a store, KAN-124) with the same map, so placeholders
match the live stream, and every annotation, correction and explanation in the
live file (from the annotator, a reviewer or the interviewer) is carried into
the final file. With a store the live file is then deleted: one file per
session, each event in it once.

The cast is re-scrubbed **from the start** each time, never batch by batch: a
secret whose characters arrive across two hook calls is still seen whole, so
the part that arrives later is removed, not streamed raw. Events already in
the live file are scrubbed again too, on every update and once more at stop
(even if no command closed since the last hook); if one changes (the first
half of a token that only became recognisable later), the live file is
rewritten in place, keeping every line other writers added, so no earlier
fragment stays on disk and live and final placeholders agree. Labels
(annotations, corrections, explanations) are scrubbed again as well, with any
run of 8+ characters of a known secret removed, and so are the annotator's
own history and labels, so a fragment can't reach a later prompt.

A stopped or hung model (or router) never holds up a hook (KAN-139): the
annotator's model calls are bounded (``understanding.modelio.Bounded``), an
annotator error never stops the stream, and the final header lists the events
left unannotated (``annotation.unannotated``) so they can be annotated later.
If the daemon itself dies, hooks note what they would have sent and ``stop``
rebuilds the session from the live file (``capture/live/recover.py``).

Protocol: the hooks connect to 127.0.0.1:<port> and send one JSON line
``{"token": ..., "op": "pre"|"post"|"stop"|"ping", ...}``; the reply is one
JSON line. Port and token are in ``<dir>/.spool/daemon.json`` (mode 0600).
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import socketserver
import threading
import time
from pathlib import Path
from typing import Any, Callable

from contracts import SCHEMA_VERSION, dumps_session, loads_session
from contracts.store import write_atomic, write_private
from capture.fileedit.snapshot import scrub_edits
from capture.scrubbing import REDACTION_VERSION, Recording, Scrubber, scrub_recording
from capture.scrubbing.core import PLACEHOLDER
from capture.scrubbing.detect import SECRET_KINDS

from .session import SPOOL, Session, read_cast_lenient
from .text import output_between, term_size

# Events other tools append to the live file while the capture runs; kept at stop.
CARRIED = ("annotation", "correction", "explanation")
# label fields that are ids or names, never free text
_LABEL_IDS = frozenset({"type", "id", "target", "schema_version", "model", "author", "t_created", "field", "source",
                        "result", "mistake", "secrets", "depth", "reviewed", "t", "t_end"})
FRAGMENT = 8  # this many characters of a known secret are treated as the secret


def _redact_fragments(text: str, value: str, placeholder: str) -> str:
    """Replace every maximal run of >= FRAGMENT characters that also occurs in ``value``."""
    out, i = [], 0
    while i < len(text):
        best = 0
        if i + FRAGMENT <= len(text) and text[i : i + FRAGMENT] in value:
            best = FRAGMENT
            while i + best < len(text) and text[i : i + best + 1] in value:
                best += 1
        if best:
            out.append(placeholder)
            i += best
        else:
            out.append(text[i])
            i += 1
    return "".join(out)

def _outside_placeholders(text: str, fn: Callable[[str], str]) -> str:
    """Apply ``fn`` to the text between placeholders, never inside one: a secret
    containing "PASSWORD" must not turn "<PASSWORD_1>" into "<<PASSWORD_1>_1>"."""
    out, i = [], 0
    for m in PLACEHOLDER.finditer(text):
        out += [fn(text[i : m.start()]), m.group()]
        i = m.end()
    out.append(fn(text[i:]))
    return "".join(out)


DAEMON_FILE = "daemon.json"
LIVE_FILE = "live.events.jsonl"
STOPPING = ".stopping"  # the live file while stop runs (KAN-124)


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return -1


class CaptureDaemon:
    def __init__(self, session: Session, annotator_factory: Callable[[dict], Any] | None = None,
                 model_timeout_s: float | None = 2.0, model_retry_s: float = 30.0) -> None:
        self.session = session
        self.scrubber = Scrubber(session.state["extra_terms"])
        self.lock = threading.Lock()
        self.emitted = 0  # raw events already streamed
        self.cast_seen_t = 0.0  # cast time already scrubbed
        self.cast_events: list[list] = []  # scrubbed cast events (absolute times)
        self.live_path = session.dir / LIVE_FILE
        self.header = self._header()
        write_private(self.live_path, json.dumps(self.header) + "\n")
        self.annotator = annotator_factory(self.header) if annotator_factory else None
        if model_timeout_s is not None and getattr(self.annotator, "model", None) is not None:
            # every annotation happens inside a hook the shell is waiting for: bound it (KAN-139)
            from understanding.modelio import Bounded

            if not isinstance(self.annotator.model, Bounded):
                self.annotator.model = Bounded(self.annotator.model, model_timeout_s, model_retry_s)
        self.unannotated: list[str] = []  # events the annotator failed on (its own list is merged at stop)
        self.stopped: Path | None = None
        self.streamed: list[dict] = []  # session events streamed so far, time-shifted, unscrubbed (memory only)
        self.written: dict[str, dict] = {}  # id -> the scrubbed version currently in the live file

    def _header(self) -> dict:
        import datetime as dt

        st = self.session.state
        return {"type": "session", "schema": SCHEMA_VERSION, "id": st["id"], "origin": "live",
                "started": dt.datetime.fromtimestamp(st["started_epoch"], dt.timezone.utc).isoformat(),
                "shell": st["shell"], "term": st.get("start_term"), "provenance": st["provenance"],
                "redaction": {"version": REDACTION_VERSION, "replaced": {}, "streaming": True}}

    # -- cast tailing -------------------------------------------------------------

    def _tail_cast(self) -> None:
        """Re-scrub the whole cast so far (same map) and keep the scrubbed events.

        Scrubbing only the new part would lose the context of a secret that
        started in the previous part; the rescan costs a little time, never a leak."""
        raw = self.session.raw_cast_path
        if not raw.exists():
            return
        try:
            rec, _ = read_cast_lenient(raw.read_text(encoding="utf-8", errors="replace"))
        except (ValueError, OSError):
            return  # no header yet: asciinema is starting
        events = rec.events  # already absolute
        if not events:
            return
        clean, _ = scrub_recording(Recording({**rec.header, "version": 2}, events),
                                   extra_terms=self.session.state["extra_terms"], mapping=self.scrubber.map)
        self.cast_events = clean.events
        self.cast_rows = (term_size(rec.header) or {}).get("rows")  # a pager's repaint needs the height (KAN-148)
        self.cast_seen_t = events[-1][0]
        ts = rec.header.get("timestamp")
        self.offset = self.session.state["started_epoch"] - ts if isinstance(ts, (int, float)) else 0.0

    def _live_extras(self) -> list[dict]:
        """Annotations, corrections and explanations in the live file (any writer)."""
        try:
            _, events = loads_session(self.live_path.read_text(encoding="utf-8"), strict=False)
        except (OSError, ValueError):
            return []
        return [e for e in events if e.get("type") in CARRIED]

    def _reserve_external_placeholders(self) -> None:
        """A reviewer's scrubbed correction may already use <TOKEN_3>: never give that number to another value."""
        counts: dict[str, int] = {}
        for e in self._live_extras():
            for v in e.values():
                for m in PLACEHOLDER.finditer(v if isinstance(v, str) else ""):
                    kind, n = m.group()[1:-1].rsplit("_", 1)
                    counts[kind] = max(counts.get(kind, 0), int(n))
        self.scrubber.map.reserve(counts)

    # -- streaming --------------------------------------------------------------------

    def _scrub(self, ev: dict) -> dict:
        ev = dict(ev)
        if ev["type"] == "command":
            c, w = self.scrubber.scrub_texts([ev["command"], ev["cwd"] or ""])
            ev["command"], ev["cwd"] = c, (w if ev["cwd"] is not None else None)
            if self.cast_events:
                ev["output"], ev["output_truncated"] = output_between(self.cast_events, ev["t"], ev["t_end"],
                                                                            getattr(self, "cast_rows", None))
        elif ev["type"] == "file_edit":
            ev = scrub_edits([ev], self.scrubber)[0]
        return ev

    def _emit_new(self, final: bool = False) -> list[dict]:
        """Stream the newly closed events. Every call (and ``final``, at stop, even
        with nothing new) first re-scrubs everything already in the live file with
        what is known now and rewrites the lines that change."""
        raw = self.session.state["events"][self.emitted :]
        self.emitted = len(self.session.state["events"])
        if not raw and not final:
            return []
        self._reserve_external_placeholders()
        self._tail_cast()
        offset = getattr(self, "offset", 0.0)
        for ev in raw:
            ev = dict(ev)
            ev["t"] = round(ev["t"] + offset, 6)
            if ev.get("t_end") is not None:
                ev["t_end"] = round(ev["t_end"] + offset, 6)
            self.streamed.append(ev)
        # everything streamed so far, scrubbed with what is known now
        now = [self._scrub(ev) for ev in self.streamed]
        changed = {e["id"]: e for e in now[: len(now) - len(raw)] if self.written.get(e["id"]) != e}
        out = now[len(now) - len(raw):]
        self.written.update({e["id"]: e for e in now})
        self._rewrite(changed)
        anns = []
        if self.annotator is not None:
            try:
                self._refresh_annotator()
                for ev in out:
                    anns += self.annotator.feed(ev)
                anns += self.annotator.flush()
                anns = [self._scrub_label(a) for a in anns]
            except Exception:  # an annotator bug or outage must not cost the events themselves
                annotated = {a.get("target") for a in anns}
                self.unannotated += [e["id"] for e in out if e["type"] in ("command", "file_edit")
                                     and e["id"] not in annotated]
                anns = [self._scrub_label(a) for a in anns]
        self._append(out + anns)
        return out + anns

    def _annotation_header(self) -> dict:
        """``annotation`` for the final header: which model streamed labels and which events it skipped."""
        if self.annotator is None:
            return {}
        missing = list(dict.fromkeys(self.unannotated + list(getattr(self.annotator, "unannotated", []))))
        return {"annotation": {"model": getattr(self.annotator, "model_name", None), "unannotated": missing}}

    def _secret_values(self) -> list[tuple[str, str]]:
        """(placeholder, value) for secrets the map knows, longest first (memory only)."""
        out = []
        for kind, value in self.scrubber.map.known():
            if kind in SECRET_KINDS and len(value) >= FRAGMENT:
                out.append((self.scrubber.map.lookup(value), value))
        return sorted(out, key=lambda pv: -len(pv[1]))

    def _scrub_string(self, text: str, secrets: list[tuple[str, str]]) -> str:
        """Scrub with the session map, then remove any run of FRAGMENT+ characters of a
        known secret: a label written while only the first half of a token had
        arrived ("Read ghp_A1b2C3d4") holds no full value for the scrubber to find."""
        text = self.scrubber.scrub_text(text)
        for ph, value in secrets:
            text = _outside_placeholders(text, lambda part: _redact_fragments(part, value, ph))
        return text

    def _scrub_label(self, ev: dict, secrets: list[tuple[str, str]] | None = None) -> dict:
        """An annotation / correction / explanation with every free-text value scrubbed again.
        A tool name can't hold a placeholder: a tool that changes becomes "unknown",
        a subtool that changes is dropped."""
        secrets = self._secret_values() if secrets is None else secrets
        out = dict(ev)
        for k, v in ev.items():
            if k in _LABEL_IDS:
                continue
            if isinstance(v, str):
                clean = self._scrub_string(v, secrets)
                if clean != v:
                    out[k] = "unknown" if k == "tool" else clean
            elif isinstance(v, list) and all(isinstance(x, str) for x in v):
                clean = [self._scrub_string(x, secrets) for x in v]
                if clean != v:
                    out[k] = [x for x, c in zip(v, clean) if x == c] if k == "subtools" else clean
        return out

    def _refresh_annotator(self) -> None:
        """The annotator's own history and labels hold earlier scrubbed text: update them
        too, so a fragment can't reach a later prompt."""
        a = self.annotator
        if not hasattr(a, "history"):
            return
        a.history = [self.written.get(e.get("id"), e) for e in a.history]
        if getattr(a, "_held", None) is not None:
            a._held = self.written.get(a._held.get("id"), a._held)
        secrets = self._secret_values()
        a.labels = {k: self._scrub_label(v, secrets) for k, v in a.labels.items()}

    def _rewrite(self, changed: dict[str, dict]) -> None:
        """Replace earlier streamed events whose scrubbed form changed, and scrub every
        label line (any writer's) again; keep every other line as is. Writes only if
        something changed."""
        secrets = self._secret_values()
        for _ in range(5):
            before = self.live_path.read_bytes()
            lines, dirty = [], False
            for line in before.decode("utf-8").splitlines():
                try:
                    obj = json.loads(line)
                except ValueError:
                    obj = None
                new = obj
                if isinstance(obj, dict) and obj.get("type") in ("command", "file_edit") and obj.get("id") in changed:
                    new = changed[obj["id"]]
                elif isinstance(obj, dict) and obj.get("type") in CARRIED:
                    new = self._scrub_label(obj, secrets)
                if new is not obj and new != obj:
                    line, dirty = json.dumps(new, ensure_ascii=False), True
                lines.append(line)
            if not dirty:
                return
            tmp = self.live_path.with_suffix(".tmp")
            write_private(tmp, "\n".join(lines) + "\n")
            if self.live_path.read_bytes() == before:  # nobody appended meanwhile
                os.replace(tmp, self.live_path)
                return
            tmp.unlink(missing_ok=True)
        raise RuntimeError("live file kept changing while it was being rewritten")

    def _append(self, events: list[dict]) -> None:
        if not events:
            return
        with self.live_path.open("a", encoding="utf-8") as fh:
            for ev in events:
                fh.write(json.dumps(ev, ensure_ascii=False) + "\n")

    # -- stop -----------------------------------------------------------------------------

    def _freeze_live(self) -> bool:
        """Move the live file aside, so a reviewer or interviewer that writes to it from now on
        gets an error (no such file) instead of an append that stop would never read. A writer
        that already had it open still appends to the moved file, which is read again after the
        final file is written. On Windows the move fails while another program has the file
        open: retried briefly, then stop goes on with the file where it is."""
        frozen = self.live_path.with_name(LIVE_FILE + STOPPING)
        for _ in range(20):
            try:
                os.replace(self.live_path, frozen)
            except FileNotFoundError:
                return False
            except OSError:
                time.sleep(0.05)
                continue
            self.live_path = frozen
            return True
        return False

    @staticmethod
    def _extras_in(path: Path) -> list[dict] | None:
        """Carried events in a live file, line by line (a file a late writer created has no
        header). None when the file is gone."""
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError:
            return []
        out = []
        for line in text.splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict) and obj.get("type") in CARRIED and isinstance(obj.get("id"), str):
                out.append(obj)
        return out

    def _merge_late(self, out: Path) -> tuple[list[Path], list[str]]:
        """Labels written to the live file after stop read it (the whole stop can take
        seconds) are added to the final file, so nothing a writer was told it stored is
        deleted. Returns the live files to delete and the ones to keep: a late label that
        can't be merged (its id is taken by a different event, or its target is unknown)
        keeps its file on disk."""
        original = self.session.dir / LIVE_FILE
        seen = getattr(self, "_seen_at_stop", set())
        files = [self.live_path]
        keep: set[str] = set()
        for round_ in range(10):
            if self.live_path != original and original.exists():  # a writer created it again after the move
                moved = original.with_name(f"{LIVE_FILE}{STOPPING}.{round_}")
                try:
                    os.replace(original, moved)
                    files.append(moved)
                except OSError:
                    if original not in files:
                        files.append(original)
            sizes = {f: _size(f) for f in files}
            header, events = loads_session(out.read_text(encoding="utf-8"))
            by_id = {e["id"]: e for e in events}
            late: list[dict] = []
            for f in files:
                for raw in self._extras_in(f) or []:
                    if _label_key(raw) in seen:  # Session.stop already read it: merged or dropped on purpose
                        continue
                    e = self._scrub_label(raw)
                    if by_id.get(e["id"]) in (raw, e) or e in late:
                        continue
                    targets = set(by_id) | {x["id"] for x in late}
                    if e["id"] in by_id or e.get("target") not in targets:
                        keep.add(str(f))
                        continue
                    late.append(e)
            if late:
                header["redaction"]["replaced"] = self.scrubber.map.counts()
                write_atomic(out, dumps_session(header, events + late))
                continue
            if all(_size(f) == n for f, n in sizes.items()) and (self.live_path == original or not original.exists()):
                break  # nothing new since the last read
        return [f for f in files if str(f) not in keep], sorted(keep)

    def _stop(self, msg: dict) -> dict:
        self._emit_new(final=True)  # reconcile even when no command closed since the last hook
        if self.annotator is not None:
            try:
                self._append([self._scrub_label(a) for a in self.annotator.flush()])
            except Exception:
                pass  # the held event stays unannotated; stop must finish
        store = self.session.state.get("store")
        if store:  # the live file is deleted at the end: stop late writers from appending to it
            self._freeze_live()
        self._reserve_external_placeholders()
        # what stop itself is about to read: a label in here was merged or dropped on purpose by
        # Session.stop, so _merge_late must not count it as late (read first, so a label appended
        # in between is treated as late, the safe side)
        self._seen_at_stop = {_label_key(e) for e in self._extras_in(self.live_path) or []}
        out = self.session.stop(t=msg.get("t"), scrubber=self.scrubber, carry=self._live_extras(),
                                cleanup=False, header_extra=self._annotation_header())
        self.stopped = out  # the session is written: whatever happens to the live file now, stop worked
        reply: dict = {"ok": True, "events": str(out), "replaced": self.scrubber.map.counts()}
        if not store:  # the older per-folder layout keeps its live file
            return reply
        try:
            remove, keep = self._merge_late(out)
        except (OSError, ValueError) as e:  # never lose a label: keep every live file
            remove, keep = [], [str(self.live_path)]
            reply["warning"] = f"could not merge late labels ({type(e).__name__})"
        keep += self.session.remove_capture_dir(remove)
        if keep:
            reply["kept"] = keep
        return reply

    # -- operations ---------------------------------------------------------------------

    def handle(self, msg: dict) -> dict:
        op = msg.get("op")
        with self.lock:
            if self.stopped is not None:
                return {"ok": False, "error": "stopped"}
            if op == "ping":
                return {"ok": True}
            if op == "pre":
                self.session.preexec(msg.get("cmd", ""), msg.get("cwd") or "/", t=msg.get("t"))
                return {"ok": True}
            if op == "post":
                self.session.precmd(int(msg.get("exit", 0)), t=msg.get("t"), jobs=msg.get("jobs") or [],
                                    cols=msg.get("cols") or None, rows=msg.get("rows") or None)
                streamed = len(self._emit_new())
                return {"ok": True, "streamed": streamed,  # counts only, for the status line
                        "commands": sum(e.get("type") == "command" for e in self.session.state["events"]),
                        "hidden": sum(self.scrubber.map.counts().values())}
            if op == "stop":
                return self._stop(msg)
        return {"ok": False, "error": "unknown op"}


# -- server --------------------------------------------------------------------------


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        line = self.rfile.readline(1 << 20)
        try:
            msg = json.loads(line)
            if not secrets.compare_digest(str(msg.get("token", "")), self.server.token):  # type: ignore[attr-defined]
                reply = {"ok": False, "error": "bad token"}
            else:
                reply = self.server.daemon_obj.handle(msg)  # type: ignore[attr-defined]
        except Exception as e:  # never echo content back
            reply = {"ok": False, "error": type(e).__name__}
        self.wfile.write((json.dumps(reply) + "\n").encode())
        if reply.get("ok") and msg.get("op") == "stop":
            threading.Thread(target=self.server.shutdown, daemon=True).start()


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _label_key(event: dict) -> str:
    """A label's identity for comparing two reads of a live file: the whole event, not just its id."""
    return json.dumps(event, sort_keys=True, ensure_ascii=False)


def serve(daemon_obj: CaptureDaemon, ready: threading.Event | None = None) -> None:
    srv = _Server(("127.0.0.1", 0), _Handler)
    srv.token = secrets.token_hex(16)  # type: ignore[attr-defined]
    srv.daemon_obj = daemon_obj  # type: ignore[attr-defined]
    info = daemon_obj.session.spool / DAEMON_FILE
    tmp = info.with_suffix(".tmp")
    tmp.write_text(json.dumps({"port": srv.server_address[1], "token": srv.token, "pid": os.getpid()}), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, info)
    if ready:
        ready.set()
    try:
        srv.serve_forever(poll_interval=0.2)
    finally:
        srv.server_close()
        info.unlink(missing_ok=True)


def send(directory: str | os.PathLike, msg: dict, timeout: float = 5.0) -> dict:
    """Client used by the hooks: one request, one reply."""
    info = json.loads((Path(directory) / SPOOL / DAEMON_FILE).read_text(encoding="utf-8"))
    with socket.create_connection(("127.0.0.1", info["port"]), timeout=timeout) as s:
        s.sendall((json.dumps({**msg, "token": info["token"]}) + "\n").encode())
        f = s.makefile("rb")
        return json.loads(f.readline())


def running(directory: str | os.PathLike) -> bool:
    return (Path(directory) / SPOOL / DAEMON_FILE).exists()


def wait_until_running(directory: str | os.PathLike, timeout: float = 10.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if running(directory):
            try:
                return send(directory, {"op": "ping"}, timeout=1).get("ok", False)
            except OSError:
                pass
        time.sleep(0.05)
    return False
