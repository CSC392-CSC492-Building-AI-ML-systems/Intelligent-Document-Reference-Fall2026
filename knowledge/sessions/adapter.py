"""Maps real sessions to the events the tools work on (KAN-91).

    events = load_event_sessions(Path("runs"))     # every *.events.jsonl under runs/

Sessions are in the shared format (events-v1, contracts/events.py): capture (Group 1)
writes the commands and file edits, and tagging (Group 2) adds annotations.

- An event's id is its evidence id, "<session_id>#<event_id>".
- A human correction overrides the model's annotation it corrects.
- `mistake` and `result` become AnnotationStandard tags. Tags on an annotation or an
  event are kept, so secret-tagged events stay out of the index.
- A session with no redaction record was never scrubbed, so it is skipped. The schema
  says never to store one.
"""
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from .events import Event
from .mock import load_sessions

log = logging.getLogger(__name__)

SCHEMA = "events-v1"
LIVE_FILE = "live.events.jsonl"  # what capture's daemon appends to while a session runs
SPOOL = ".spool"
NO_START = datetime(1970, 1, 1, tzinfo=timezone.utc)  # times are then seconds from the start of the recording
RESULT_TAGS = {"success": "successResult", "failure": "successFailure",
               "partial": "successUnknown", "unknown": "successUnknown"}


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


def goal_path(annotation: dict, annotations: dict[str, dict]) -> list[str]:
    """The goals above an annotation, outermost first. A root is in its own goal, so it shares a path with its children."""
    chain, seen = [], set()
    parent = annotations.get(annotation.get("parent"))
    while parent and parent["id"] not in seen:
        seen.add(parent["id"])
        chain.insert(0, parent.get("goal") or parent["id"])
        parent = annotations.get(parent.get("parent"))
    return chain or ([annotation["goal"]] if annotation.get("goal") else [])


def tags_for(annotation: dict, event: dict) -> list[str]:
    tags = []
    if annotation.get("mistake"):
        tags.append("mistake")
    if annotation.get("result") in RESULT_TAGS:
        tags.append(RESULT_TAGS[annotation["result"]])
    return tags + [t for t in [*annotation.get("tags", ()), *event.get("tags", ())] if t not in tags]


def notes_for(annotation: dict, whys: list[str]) -> dict[str, str]:
    notes = {name: annotation[name] for name in ("goal", "summary", "tool") if annotation.get(name)}
    if annotation.get("mistake") and annotation.get("summary"):
        notes["mistakeReason"] = annotation["summary"]
    if whys:
        notes["why"] = " ".join(whys)
    return notes


def adapt(header: dict, events: list[dict]) -> list[Event]:
    """The commands and file edits of one session, each with what its annotation says about it."""
    session_id = header["id"]
    started = datetime.fromisoformat(header["started"]) if header.get("started") else NO_START
    annotations = corrected_annotations(events)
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
            kind=e["type"], goal_path=goal_path(annotation, annotations), tags=tags_for(annotation, e),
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


def load_events(directory: Optional[Path] = None) -> list[Event]:
    """Real sessions from a folder, or the mock sessions if none is given."""
    if directory is None:
        log.info("no session folder given, so using the mock sessions")
        return load_sessions()
    return load_event_sessions(directory)
