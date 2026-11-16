"""Event schema v1 (KAN-102): the shared format every component reads and writes.

A session is one JSONL file, ``<name>.events.jsonl``:

* line 1 is the ``session`` header;
* every other line is one event: ``command``, ``resize``, ``file_edit``,
  ``annotation``, ``explanation`` or ``correction``.

Every event has an ``id`` that is unique inside its session. Downstream
outputs (tags, goal-tree nodes, answers, post-mortems, trajectories) cite
events by **evidence id** = ``"<session_id>#<event_id>"``.

Times are seconds from the start of the recording (the same clock as the
.cast file), so events can be merged with the recording by time.

This module has no dependencies; ``validate_event`` and ``validate_session``
are what the contract tests (KAN-108) call. Unknown extra fields are allowed
(forward compatible); missing or wrongly typed required fields are errors.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Iterable, Iterator

SCHEMA_VERSION = "events-v1"

# field -> (accepted types, required)
_NUM = (int, float)
_OPT_STR = (str, type(None))
_OPT_NUM = (int, float, type(None))
_OPT_INT = (int, type(None))

_TERM = {"cols": ((int,), True), "rows": ((int,), True)}

SESSION_FIELDS: dict[str, tuple[tuple[type, ...], bool]] = {
    "type": ((str,), True),
    "schema": ((str,), True),
    "id": ((str,), True),
    "origin": ((str,), True),  # "live" | "import" | "mock"
    "started": (_OPT_STR, False),  # ISO 8601
    "shell": (_OPT_STR, False),
    "term": ((dict, type(None)), False),
    "provenance": ((dict,), True),  # source, consent, license
    "redaction": ((dict,), True),  # version, replaced counts; absent => never store
}

EVENT_FIELDS: dict[str, dict[str, tuple[tuple[type, ...], bool]]] = {
    "command": {
        "t": (_NUM, True),
        "t_end": (_OPT_NUM, True),
        "duration": (_OPT_NUM, True),
        "command": ((str,), True),
        "cwd": (_OPT_STR, True),
        "exit_code": (_OPT_INT, True),  # None when unknown (imported casts)
        "output": (_OPT_STR, True),  # ANSI-stripped, trimmed
        "output_truncated": ((bool,), False),
        "term": ((dict, type(None)), False),
    },
    "resize": {
        "t": (_NUM, True),
        "cols": ((int,), True),
        "rows": ((int,), True),
    },
    "file_edit": {
        "t": (_NUM, True),
        "t_end": (_OPT_NUM, True),
        "path": ((str,), True),
        "tool": ((str,), True),
        "command": ((str,), True),
        "command_id": (_OPT_STR, False),
        "change": ((str,), True),  # created | modified | deleted
        "is_config": ((bool,), True),
        "diff": (_OPT_STR, True),  # None when binary or truncated
        "binary": ((bool,), True),
        "truncated": ((bool,), True),
        "redaction": ((str,), True),
    },
    # Model 1 / tagging output for one event (Group 2 writes these). The body is
    # Group 2's AnnotationStandard v1.0 record (understanding/tagging/schema/
    # annotation_v1.schema.json); only its (recording_id, idx) pair is replaced
    # by `target`, an event id. contracts/annotation_v1.py converts both ways.
    "annotation": {
        "target": ((str,), True),  # event id being annotated
        "goal": ((str,), True),  # imperative phrase, 1-200 chars
        "tool": ((str,), True),  # normalized executable name, "none" if no command
        "subtools": ((list,), False),
        "result": ((str,), True),  # success | failure | partial | unknown
        "mistake": ((str,), True),  # MISTAKES category, "none" when there is no mistake
        "mistake_note": ((str,), False),
        "secrets": ((list,), False),  # password_prompt | credential_in_output
        "summary": ((str,), False),
        "depth": ((int,), False),  # goal-tree transition: -1 start subtask, 0 continue, N close N levels
        "schema_version": ((str,), False),
        "model": (_OPT_STR, False),
        "meta": ((dict,), False),
    },
    # The person's own answer to "why?" about an event (KAN-58/59): typed now, Whisper transcripts later.
    "explanation": {
        "target": ((str,), True),  # event id the question was about
        "question": ((str,), True),
        "answer": ((str,), True),  # scrubbed before it is stored
        "source": ((str,), True),  # typed | voice
        "author": ((str,), True),
        "t_created": (_OPT_STR, False),
        "confidence": (_OPT_NUM, False),  # transcription confidence for voice answers
    },
    # A human fixing a model output (KAN-103). Never edits in place.
    "correction": {
        "target": ((str,), True),  # annotation id being corrected
        "field": ((str,), True),
        "old": ((object,), False),
        "new": ((object,), True),
        "author": ((str,), True),
        "t_created": (_OPT_STR, False),
    },
}

EVENT_TYPES = frozenset(EVENT_FIELDS)
CHANGES = frozenset({"created", "modified", "deleted"})
ORIGINS = frozenset({"live", "import", "mock"})

# AnnotationStandard v1.0 (Group 2, KAN-37). Change only with a new schema_version.
ANNOTATION_STANDARD = "1.0"
RESULTS = frozenset({"success", "failure", "partial", "unknown"})
MISTAKES = ("none", "typo", "wrong_usage", "permission", "missing_dependency", "version_mismatch",
            "environment", "other")
SECRET_SIGNS = frozenset({"password_prompt", "credential_in_output"})
TOOL_PATTERN = r"^[a-z0-9][a-z0-9._+-]{0,39}$"
_TOOL_RE = re.compile(TOOL_PATTERN)


def is_mistake(annotation: dict | None) -> bool:
    """True when an annotation records a mistake (any category but "none")."""
    return bool(annotation) and annotation.get("mistake") not in (None, "none")


def normalize_tool(name: Any) -> str:
    """A command word as an AnnotationStandard tool name ("Python3.11" -> "python3.11")."""
    s = re.sub(r"[^a-z0-9._+-]", "", str(name or "").strip().lower().rsplit("/", 1)[-1])
    s = s.lstrip("._+-")[:40]
    return s or "none"


def evidence_id(session_id: str, event_id: str) -> str:
    return f"{session_id}#{event_id}"


def parse_evidence_id(eid: str) -> tuple[str, str]:
    session, sep, event = eid.rpartition("#")
    if not sep or not session or not event:
        raise ValueError(f"not an evidence id: {eid!r}")
    return session, event


def _check(obj: dict, fields: dict[str, tuple[tuple[type, ...], bool]], where: str) -> list[str]:
    errs = []
    for name, (types, required) in fields.items():
        if name not in obj:
            if required:
                errs.append(f"{where}: missing field {name!r}")
            continue
        v = obj[name]
        if object in types:
            continue
        # bool is an int subclass; don't let True pass as a number
        if isinstance(v, bool) and bool not in types:
            errs.append(f"{where}: {name!r} must not be a bool")
        elif not isinstance(v, types):
            errs.append(f"{where}: {name!r} has type {type(v).__name__}")
    return errs


def _check_term(term: Any, where: str) -> list[str]:
    if term is None:
        return []
    if not isinstance(term, dict):
        return [f"{where}: 'term' must be an object"]
    errs = _check(term, _TERM, where + ".term")
    if not errs and (term["cols"] <= 0 or term["rows"] <= 0):
        errs.append(f"{where}.term: size must be positive")
    return errs


def validate_session_header(h: Any) -> list[str]:
    if not isinstance(h, dict):
        return ["header: not an object"]
    errs = _check(h, SESSION_FIELDS, "header")
    if errs:
        return errs
    if h["type"] != "session":
        errs.append("header: type must be 'session'")
    if h["schema"] != SCHEMA_VERSION:
        errs.append(f"header: schema {h['schema']!r} != {SCHEMA_VERSION!r}")
    if h["origin"] not in ORIGINS:
        errs.append(f"header: origin {h['origin']!r} not in {sorted(ORIGINS)}")
    if "version" not in h["redaction"]:
        errs.append("header: redaction.version missing (recording was not scrubbed)")
    errs += _check_term(h.get("term"), "header")
    return errs


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def finite(v: Any) -> bool:
    """A real, finite number. Never raises: ``10**1000`` is a legal JSON integer
    that ``math.isfinite`` can't convert (OverflowError)."""
    if not _number(v):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:
        return False


def _check_times(ev: dict, where: str) -> list[str]:
    """Time rules for any event, including extension fields on types that do not declare them."""
    errs = []
    for k in ("t", "t_end", "duration"):
        v = ev.get(k)
        if v is None:
            continue
        if not _number(v):
            errs.append(f"{where}: {k!r} must be a number")
        elif not finite(v):
            errs.append(f"{where}: {k!r} is not finite")
        elif v < 0:
            errs.append(f"{where}: {k} is negative")
    if errs:
        return errs
    if ev.get("t_end") is not None:
        if ev.get("t") is None:
            errs.append(f"{where}: t_end without t")
        elif ev["t_end"] < ev["t"]:
            errs.append(f"{where}: t_end before t")
    return errs


def annotation_errors(ann: dict, where: str = "annotation") -> list[str]:
    """AnnotationStandard v1.0 value rules (types are checked by the field table)."""
    errs = []
    goal = ann.get("goal")
    if isinstance(goal, str) and not (1 <= len(goal.strip()) and len(goal) <= 200):
        errs.append(f"{where}: goal must be 1-200 characters")
    tool = ann.get("tool")
    if isinstance(tool, str) and not _TOOL_RE.match(tool):
        errs.append(f"{where}: tool {tool!r} is not a normalized executable name")
    subtools = ann.get("subtools")
    if isinstance(subtools, list):
        if not all(isinstance(s, str) and _TOOL_RE.match(s) for s in subtools) or len(set(map(str, subtools))) != len(subtools):
            errs.append(f"{where}: subtools must be unique normalized tool names")
    if isinstance(ann.get("result"), str) and ann["result"] not in RESULTS:
        errs.append(f"{where}: result {ann['result']!r} not in {sorted(RESULTS)}")
    if isinstance(ann.get("mistake"), str) and ann["mistake"] not in MISTAKES:
        errs.append(f"{where}: mistake {ann['mistake']!r} not in {list(MISTAKES)}")
    note = ann.get("mistake_note")
    if isinstance(note, str) and len(note) > 300:
        errs.append(f"{where}: mistake_note longer than 300 characters")
    secrets = ann.get("secrets")
    if isinstance(secrets, list) and (not set(map(str, secrets)) <= SECRET_SIGNS or len(set(map(str, secrets))) != len(secrets)):
        errs.append(f"{where}: secrets must be unique values from {sorted(SECRET_SIGNS)}")
    depth = ann.get("depth")
    if isinstance(depth, int) and not isinstance(depth, bool) and depth < -1:
        errs.append(f"{where}: depth must be -1 or more")
    if isinstance(ann.get("summary"), str) and not ann["summary"].strip():
        errs.append(f"{where}: summary is empty")
    if "schema_version" in ann and ann["schema_version"] != ANNOTATION_STANDARD:
        errs.append(f"{where}: schema_version {ann['schema_version']!r} != {ANNOTATION_STANDARD!r}")
    return errs


# Annotation fields a correction may change, and `reviewed` (a human accepting the labels).
CORRECTABLE = ("goal", "tool", "subtools", "result", "mistake", "mistake_note", "secrets", "summary", "depth", "reviewed")


def correction_errors(field: Any, new: Any, where: str = "correction") -> list[str]:
    """Whether ``new`` is a valid value for ``field`` once applied to an annotation."""
    if field not in CORRECTABLE:
        return [f"{where}: field {field!r} cannot be corrected (one of {list(CORRECTABLE)})"]
    if field == "reviewed":
        return [] if isinstance(new, bool) else [f"{where}: reviewed must be true or false"]
    types, _ = EVENT_FIELDS["annotation"][field]
    if new is None and field in ("goal", "tool", "result", "mistake"):
        return [f"{where}: {field} cannot be removed"]
    if new is not None and (not isinstance(new, types) or isinstance(new, bool)):
        return [f"{where}: {field} has type {type(new).__name__}"]
    return annotation_errors({field: new}, where) if new is not None else []


def validate_event(ev: Any) -> list[str]:
    if not isinstance(ev, dict):
        return ["event: not an object"]
    kind = ev.get("type")
    if not isinstance(kind, str) or kind not in EVENT_TYPES:
        return [f"event: unknown type {kind!r}"]
    where = f"{kind} {ev.get('id', '?')}"
    errs = _check(ev, {"id": ((str,), True)}, where) + _check(ev, EVENT_FIELDS[kind], where)
    errs += _check_times(ev, where)
    if "term" in ev:
        errs += _check_term(ev["term"], where)
    if errs:
        return errs
    if kind == "command" and ev.get("duration") is not None and ev.get("t_end") is not None:
        if abs(ev["duration"] - (ev["t_end"] - ev["t"])) > 1.0:
            errs.append(f"{where}: duration does not match t_end - t")
    if kind == "file_edit":
        if ev["change"] not in CHANGES:
            errs.append(f"{where}: change {ev['change']!r} not in {sorted(CHANGES)}")
        if ev["diff"] is None and not (ev["binary"] or ev["truncated"]):
            errs.append(f"{where}: diff is null but file is neither binary nor truncated")
    if kind == "annotation":
        errs += annotation_errors(ev, where)
    if kind == "correction":
        errs += correction_errors(ev["field"], ev["new"], where)
    if kind == "resize" and (ev["cols"] <= 0 or ev["rows"] <= 0):
        errs.append(f"{where}: terminal size must be positive")
    return errs


# Which event types each reference may point at.
_REF_TARGETS = {
    ("annotation", "target"): {"command", "file_edit"},
    ("explanation", "target"): {"command", "file_edit"},
    ("correction", "target"): {"annotation"},
    ("file_edit", "command_id"): {"command"},
}


def validate_session(header: Any, events: Iterable[Any]) -> list[str]:
    """Header + events, plus cross-event rules (unique ids, references to the right event types)."""
    errs = validate_session_header(header)
    events = list(events)
    by_id: dict[str, str] = {}
    for ev in events:
        errs += validate_event(ev)
        eid = ev.get("id") if isinstance(ev, dict) else None
        if isinstance(eid, str):
            if eid in by_id:
                errs.append(f"duplicate event id {eid!r}")
            by_id[eid] = ev.get("type")
    for ev in events:
        if not isinstance(ev, dict):
            continue
        for (kind, ref), allowed in _REF_TARGETS.items():
            r = ev.get(ref)
            if ev.get("type") != kind or not isinstance(r, str):
                continue
            if r == ev.get("id"):
                errs.append(f"{kind} {ev.get('id')}: {ref} points at itself")
            elif r not in by_id:
                errs.append(f"{kind} {ev.get('id')}: {ref} {r!r} does not exist")
            elif by_id[r] not in allowed:
                errs.append(f"{kind} {ev.get('id')}: {ref} {r!r} is a {by_id[r]}, expected {'/'.join(sorted(allowed))}")
    return errs


def apply_corrections(events: Iterable[dict]) -> list[dict]:
    """Events with the latest valid correction per (annotation, field) applied.

    Corrections never edit in place; this builds corrected copies. A correction
    whose value would make the annotation invalid is ignored, so the result
    always satisfies ``annotation_errors``. ``new: null`` removes an optional field.
    """
    events = list(events)
    latest: dict[tuple[str, str], tuple[str, int, Any]] = {}
    for i, e in enumerate(events):
        if e.get("type") == "correction" and isinstance(e.get("target"), str) and "new" in e:
            if correction_errors(e.get("field"), e["new"]):
                continue
            key = (e["target"], e["field"])
            stamp = (str(e.get("t_created") or ""), i)
            if key not in latest or stamp >= latest[key][:2]:
                latest[key] = (*stamp, e["new"])
    out = []
    for e in events:
        if e.get("type") == "annotation":
            fixes = {f: v for (t, f), (_, _, v) in latest.items() if t == e["id"]}
            if fixes:
                changed = sorted(f for f, v in fixes.items() if f != "reviewed" and e.get(f) != v)
                e = {**e, **fixes, "corrected_fields": sorted(fixes), "changed_fields": changed, "reviewed": True}
                e = {k: v for k, v in e.items() if v is not None or k in ("model",)}
        out.append(e)
    return out


# -- reading and writing ----------------------------------------------------


def dumps_session(header: dict, events: Iterable[dict]) -> str:
    lines = [json.dumps(header, ensure_ascii=False)]
    lines += [json.dumps(e, ensure_ascii=False) for e in events]
    return "\n".join(lines) + "\n"


def iter_lines(text: str) -> Iterator[tuple[int, Any]]:
    """Yield (line_no, obj) for each non-blank line; obj is None if the line is broken."""
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            yield n, json.loads(line)
        except json.JSONDecodeError:
            yield n, None


# Fields that readers index without checking, per event type (KAN-137).
_INDEXED = {"command": ("t", "command"), "file_edit": ("t", "path"), "resize": ("t", "cols", "rows"),
            "annotation": ("target",), "explanation": ("target", "answer"), "correction": ("target", "field", "new")}


def usable_event(ev: Any) -> bool:
    """Whether a reader can use this event: an object with a string id and type, the fields readers index, and
    every known field of the right type with finite times. Value rules (a goal's length, a known mistake
    category) are left to ``validate_event``: a reader can still use an event that breaks them."""
    if not isinstance(ev, dict) or not isinstance(ev.get("id"), str) or not isinstance(ev.get("type"), str):
        return False
    fields = EVENT_FIELDS.get(ev["type"])
    if fields is None:
        return True  # a type from a newer schema: readers pass over types they don't know
    present = {k: (types, k in _INDEXED[ev["type"]]) for k, (types, _) in fields.items()}
    return not _check(ev, present, "") and not _check_times(ev, "") and not _check_term(ev.get("term"), "")


def _header_problem(h: dict) -> str | None:
    if h.get("type") != "session" or not isinstance(h.get("id"), str):
        return "the first line is not a session header"
    present = {k: f for k, f in SESSION_FIELDS.items() if k in h}
    errs = _check(h, present, "header") + _check_term(h.get("term"), "header")
    return "; ".join(errs) or None


def loads_session(text: str, *, strict: bool = True) -> tuple[dict, list[dict]]:
    """Parse a session file. With ``strict=False`` broken lines, and events no reader can use
    (``usable_event``), are skipped and counted in ``header["_skipped_lines"]`` instead of raising;
    a missing or damaged header still raises ValueError, because then nothing in the file is usable."""
    items = list(iter_lines(text))
    if not items or not isinstance(items[0][1], dict):
        raise ValueError("session file has no header line")
    header = items[0][1]
    if not strict and _header_problem(header):
        raise ValueError(f"bad session header: {_header_problem(header)}")
    events, skipped = [], 0
    for n, obj in items[1:]:
        if not isinstance(obj, dict) or (not strict and not usable_event(obj)):
            if strict:
                raise ValueError(f"line {n}: not a JSON object")
            skipped += 1
            continue
        events.append(obj)
    if skipped:
        header = {**header, "_skipped_lines": skipped}
    return header, events


def every_object(path: str | Path) -> list[dict]:
    """Every JSON object after a session file's header line, including events ``read_session`` skips.

    For writers that append to a session (review, interview): a new id or placeholder number must not
    collide with one a damaged event already uses, even though readers ignore that event."""
    text = Path(path).read_bytes().decode("utf-8", errors="replace")
    return [obj for _, obj in list(iter_lines(text))[1:] if isinstance(obj, dict)]


def read_session(path: str | Path) -> tuple[dict, list[dict]]:
    """Read a session file leniently, the way every reader should (KAN-137).

    Bytes that aren't UTF-8 (a file cut inside a character, or not a session at all) become U+FFFD, so the
    damage stays on its own line and is skipped there. Raises OSError if the file can't be read and
    ValueError if it has no usable session header: a reader reports either one and goes on."""
    return loads_session(Path(path).read_bytes().decode("utf-8", errors="replace"), strict=False)
