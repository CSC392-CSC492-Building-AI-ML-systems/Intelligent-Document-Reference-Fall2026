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
NO_START = datetime(1970, 1, 1, tzinfo=timezone.utc)  # times are then seconds from the start of the recording
RESULT_TAGS = {"success": "successResult", "failure": "successFailure",
               "partial": "successUnknown", "unknown": "successUnknown"}
SECRET_SIGN_TAGS = {"password_prompt": "passwordPrompt", "credential_in_output": "secret"}


def read_session(path: Path) -> Optional[tuple[dict, list[dict]]]:
    """The header and events of one session file, or None if it must not or can't be used."""
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    objects = []
    for n, line in enumerate(lines, 1):
        try:
            objects.append(json.loads(line))
        except json.JSONDecodeError:
            log.warning("%s: skipping broken line %d", path.name, n)
    header = objects[0] if objects else None
    if not isinstance(header, dict) or header.get("type") != "session":
        log.warning("skipping %s: no session header", path.name)
    elif header.get("schema") != SCHEMA:
        log.warning("skipping %s: schema %r, not %s", path.name, header.get("schema"), SCHEMA)
    elif "version" not in (header.get("redaction") or {}):
        log.warning("skipping %s: it has no redaction record, so it was never scrubbed", path.name)
    else:
        return header, [o for o in objects[1:] if isinstance(o, dict) and "id" in o]
    return None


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
    started = datetime.fromisoformat(header["started"]) if header.get("started") else NO_START
    annotations = corrected_annotations(events)
    paths = goal_paths(annotations)
    by_target = {a["target"]: a for a in annotations.values() if a.get("target")}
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
    full, next to the live stream it was appending to, so the live file only counts until the final one exists."""
    sessions: dict[str, tuple[Path, dict, list[dict]]] = {}
    for path in session_files(directory):
        session = read_session(path)
        if session:
            header, body = session
            known = sessions.get(header["id"])
            if known is None or known[0].name == LIVE_FILE:
                sessions[header["id"]] = (path, header, body)
    events = [event for _, header, body in sessions.values() for event in adapt(header, body)]
    return sorted(events, key=lambda e: (e.session_id, e.ts))


def default_session_dir() -> Path:
    """Where capture puts finished sessions unless told otherwise: $AUTODOCS_SESSIONS, else ~/.autodocs/sessions."""
    env = os.environ.get(STORE_ENV)
    return Path(env).expanduser() if env else Path.home() / ".autodocs" / "sessions"


def resolve_session_dir(directory: Optional[Path] = None) -> Optional[Path]:
    """The folder to read: the one given, else the session store if it exists, else None (the mock sessions)."""
    if directory is not None:
        return Path(directory)
    store = default_session_dir()
    return store if store.is_dir() else None


def load_events(directory: Optional[Path] = None) -> list[Event]:
    """Real sessions from a folder (by default the session store), or the mock sessions if there is none."""
    directory = resolve_session_dir(directory)
    if directory is None:
        log.info("no session folder given and no session store at %s, so using the mock sessions", default_session_dir())
        return load_sessions()
    return load_event_sessions(directory)
