"""Maps real sessions to the events the tools work on (KAN-91).

    events = load_event_sessions(Path("runs"))     # every *.events.jsonl under runs/

Sessions are in the shared format (events-v1, contracts/events.py): capture (Group 1)
writes the commands and file edits, and tagging (Group 2) adds annotations.

- An event's id is its evidence id, "<session_id>#<event_id>".
- A human correction overrides the model's annotation it corrects.
- Annotations follow AnnotationStandard v1.0: `mistake` is a category ("none" when
  there is none), `result` becomes a tag, and `depth` gives the goal tree (-1 opens a
  subgoal, 0 continues, N closes N levels after the event).
- An annotation's `secrets` signs become secret tags, so those events stay out of the index.
- A session with no redaction record was never scrubbed, so it is skipped. The schema
  says never to store one.
"""
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from .events import Event
from .mock import load_sessions

log = logging.getLogger(__name__)

SCHEMA = "events-v1"
LIVE_FILE = "live.events.jsonl"  # what capture's daemon appends to while a session runs
SPOOL = ".spool"
# The session store (KAN-124): the same default as contracts/store.py, which knowledge/ can't import because it runs
# from its own folder. contracts/tests/test_store.py checks the two agree.
STORE_ENV = "AUTODOCS_SESSIONS"
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")  # contracts.store.safe_name, repeated: knowledge/ can't import contracts


def _store_name(session_id: str) -> str:
    """The file name the session store gives a session id (``contracts.store.safe_name`` + suffix)."""
    return (_UNSAFE.sub("_", session_id).lstrip(".") or "session") + ".events.jsonl"


def _preference(path: Path, session_id: str, root: Path) -> tuple:
    """Same rule as ``contracts.store.preference`` (lower wins), with a live stream always last:
    the store's own file, then the newest copy."""
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        mtime = 0
    return (path.name == LIVE_FILE, path != root / _store_name(session_id), -mtime, str(path))
NO_START = datetime(1970, 1, 1, tzinfo=timezone.utc)  # times are then seconds from the start of the recording
RESULT_TAGS = {"success": "successResult", "failure": "successFailure",
               "partial": "successUnknown", "unknown": "successUnknown"}
SECRET_SIGN_TAGS = {"password_prompt": "passwordPrompt", "credential_in_output": "secret"}


def read_session(path: Path) -> Optional[tuple[dict, list[dict]]]:
    """The header and events of one session file, or None if it must not or can't be used.
    Lines no reader can use (broken JSON, an event with fields of the wrong type) are skipped with a warning."""
    try:  # bytes that aren't UTF-8 (a file cut inside a character) only break their own line
        text = path.read_bytes().decode("utf-8", errors="replace")
    except OSError as exc:
        log.warning("skipping %s: %s", path.name, exc)
        return None
    lines = [line for line in text.splitlines() if line.strip()]
    objects = []
    for n, line in enumerate(lines, 1):
        try:
            objects.append(json.loads(line))
        except json.JSONDecodeError:
            log.warning("%s: skipping broken line %d", path.name, n)
    header = objects[0] if objects else None
    if not isinstance(header, dict) or header.get("type") != "session" or not isinstance(header.get("id"), str):
        log.warning("skipping %s: no session header", path.name)
    elif header.get("schema") != SCHEMA:
        log.warning("skipping %s: schema %r, not %s", path.name, header.get("schema"), SCHEMA)
    elif not isinstance(header.get("redaction"), dict) or "version" not in header["redaction"]:
        log.warning("skipping %s: it has no redaction record, so it was never scrubbed", path.name)
    elif header.get("started") is not None and start_time(header) is None:
        log.warning("skipping %s: its start time %r is not a date", path.name, header.get("started"))
    else:
        events = [o for o in objects[1:] if usable(o)]
        if len(events) < len(objects) - 1:
            log.warning("%s: skipping %d event(s) with missing or wrongly typed fields", path.name,
                        len(objects) - 1 - len(events))
        return header, events
    return None


def start_time(header: dict) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(header["started"])
    except (TypeError, ValueError):
        return None


_TEXT = {"command": ("command", "cwd", "output"), "file_edit": ("path", "diff", "command"),
         "annotation": ("target", "goal", "summary", "tool", "mistake_note"), "explanation": ("target", "answer")}
_REQUIRED = {"command": ("command",), "file_edit": ("path",), "explanation": ("target", "answer")}
_NOTES = ("goal", "summary", "tool", "mistake_note")  # annotation fields that become notes (text only)


def usable(event) -> bool:
    """Whether adapt() can read this event: the fields it uses have the right types. Value rules are not checked."""
    if not isinstance(event, dict) or not isinstance(event.get("id"), str):
        return False
    kind = event.get("type")
    if kind in ("command", "file_edit"):
        t = event.get("t")
        if not isinstance(t, (int, float)) or isinstance(t, bool) or not 0 <= t <= 1e9:  # also rules out NaN
            return False
        code = event.get("exit_code")
        if code is not None and (not isinstance(code, int) or isinstance(code, bool)):
            return False
    if kind == "correction":
        new = event.get("new")
        return (isinstance(event.get("field"), str) and "new" in event
                and (event["field"] not in _NOTES or new is None or isinstance(new, str)))
    if any(not isinstance(event.get(f), str) for f in _REQUIRED.get(kind, ())):
        return False
    return all(event.get(f) is None or isinstance(event[f], str) for f in _TEXT.get(kind, ()))


def corrected_annotations(events: list[dict]) -> dict[str, dict]:
    """Annotations by id, with corrections applied in order."""
    annotations = {e["id"]: dict(e) for e in events if e.get("type") == "annotation"}
    for e in events:
        if e.get("type") == "correction" and e.get("target") in annotations:
            annotations[e["target"]][e["field"]] = e["new"]
    return annotations


def goal_paths(annotations: dict[str, dict]) -> dict[str, list[str]]:
    """Each annotation's goals, outermost first, from the depth transitions in file order. This is the same walk as
    contracts.annotation_v1.goal_tree: the first annotation opens a goal, and one that opens a goal belongs to it."""
    paths: dict[str, list[str]] = {}
    stack: list[str] = []
    for annotation in annotations.values():
        depth = annotation.get("depth")
        depth = depth if isinstance(depth, int) and not isinstance(depth, bool) else 0
        if not stack or depth == -1:
            stack.append(annotation.get("goal") or annotation["id"])
        paths[annotation["id"]] = list(stack)
        del stack[max(len(stack) - max(depth, 0), 0):]  # closes at most what is open
    return paths


def is_mistake(annotation: dict) -> bool:
    """Any mistake category but "none". True also counts, from files written before the categories."""
    return annotation.get("mistake") not in (None, False, "", "none")


def tags_for(annotation: dict) -> list[str]:
    tags = ["mistake"] if is_mistake(annotation) else []
    if annotation.get("result") in RESULT_TAGS:
        tags.append(RESULT_TAGS[annotation["result"]])
    signs = annotation.get("secrets")
    # An unknown sign still means a secret: leaving the event out is the safe reading.
    return tags + [SECRET_SIGN_TAGS.get(sign, "secret") for sign in (signs if isinstance(signs, list) else [])]


def notes_for(annotation: dict, whys: list[str]) -> dict[str, str]:
    notes = {name: annotation[name] for name in ("goal", "summary", "tool") if annotation.get(name)}
    if is_mistake(annotation):
        if isinstance(annotation["mistake"], str):
            notes["mistake"] = annotation["mistake"]
        reason = annotation.get("mistake_note") or annotation.get("summary")
        if reason:
            notes["mistakeReason"] = reason
    if whys:
        notes["why"] = " ".join(whys)
    return notes


def adapt(header: dict, events: list[dict]) -> list[Event]:
    """The commands and file edits of one session, each with what its annotation says about it."""
    session_id = header["id"]
    started = start_time(header) if header.get("started") else NO_START
    if started is not None and started.tzinfo is None:  # no timezone means UTC; a naive time can't be sorted next to an aware one
        started = started.replace(tzinfo=timezone.utc)
    annotations = corrected_annotations(events)
    # A session tagged again (dashboard, KAN-154) keeps every earlier tag in its file. The latest tag of a step
    # is the one in force, and the goal paths are walked over those alone, in the order of the steps' first tags.
    by_target = {a["target"]: a for a in annotations.values() if a.get("target")}
    paths = goal_paths({a["id"]: a for a in by_target.values()})
    whys: dict[str, list[str]] = {}
    for e in events:
        if e.get("type") == "explanation" and e.get("target"):
            whys.setdefault(e["target"], []).append(e["answer"])

    adapted = []
    for e in events:
        if e.get("type") not in ("command", "file_edit"):
            continue
        # An edit with no annotation of its own belongs to the command that made it.
        annotation = by_target.get(e["id"]) or by_target.get(e.get("command_id")) or {}
        adapted.append(Event(
            id=f"{session_id}#{e['id']}", session_id=session_id, ts=started + timedelta(seconds=e["t"]),
            kind=e["type"], goal_path=paths.get(annotation.get("id"), []), tags=tags_for(annotation),
            notes=notes_for(annotation, whys.get(e["id"], [])), command=e.get("command"), cwd=e.get("cwd"),
            exit_code=e.get("exit_code"), output_tail=e.get("output") or "", path=e.get("path"), diff=e.get("diff")))
    return adapted


def session_files(directory: Path) -> list[Path]:
    """Every *.events.jsonl under a folder, except in capture's spool, which holds raw data until it's scrubbed."""
    return [p for p in sorted(Path(directory).rglob("*.events.jsonl")) if SPOOL not in p.parts]


def load_event_sessions(directory: Path) -> list[Event]:
    """Every event from every usable session file under a folder. When capture stops it writes a session again in
    full, next to the live stream it was appending to, so the live file only counts until the final one exists.
    When one id is in several finished files, the store's own file wins, then the newest copy."""
    sessions: dict[str, tuple[Path, dict, list[dict]]] = {}
    root = Path(directory)
    for path in session_files(directory):
        session = read_session(path)
        if session:
            header, body = session
            sid, known = header["id"], sessions.get(header["id"])
            if known is None or _preference(path, sid, root) < _preference(known[0], sid, root):
                sessions[sid] = (path, header, body)
    events = [event for _, header, body in sessions.values() for event in adapt(header, body)]
    return sorted(events, key=lambda e: (e.session_id, e.ts))


def default_session_dir() -> Path:
    """Where capture puts finished sessions unless told otherwise: $AUTODOCS_SESSIONS, else ~/.autodocs/sessions."""
    env = os.environ.get(STORE_ENV)
    return Path(env).expanduser() if env else Path.home() / ".autodocs" / "sessions"


def has_sessions(directory: Path) -> bool:
    """Whether a folder holds at least one session file, finished or live (a spool doesn't count)."""
    return bool(session_files(directory))


def resolve_session_dir(directory: Optional[Path] = None) -> Optional[Path]:
    """The folder to read: the one given, else the session store if it holds a session file (finished or live),
    else None (the mock sessions). A store with nothing in it yet, say only an empty live/, is not worth showing."""
    if directory is not None:
        return Path(directory)
    store = default_session_dir()
    return store if has_sessions(store) else None


def load_events(directory: Optional[Path] = None) -> list[Event]:
    """Real sessions from a folder (by default the session store), or the mock sessions if there is none."""
    directory = resolve_session_dir(directory)
    if directory is None:
        log.info("no session folder given and no sessions in the store at %s, so using the mock sessions", default_session_dir())
        return load_sessions()
    return load_event_sessions(directory)
