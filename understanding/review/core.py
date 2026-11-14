"""Human review and correction of tags (KAN-39).

Corrections are **appended** as ``correction`` events; nothing is edited in
place (docs/KAN-16-training-records.md section 1). Works on finished
sessions and on a daemon's ``live.events.jsonl`` while it is still growing.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

from contracts import every_object, read_session, validate_event
from contracts.events import CORRECTABLE, MISTAKES, RESULTS, annotation_errors, apply_corrections, is_mistake

FIELDS = CORRECTABLE  # every AnnotationStandard field, plus `reviewed`
_LISTS = ("subtools", "secrets")
_TEXT = ("goal", "summary", "mistake_note")
_AUTHOR = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")


class ReviewError(ValueError):
    pass


def load(path: Path) -> tuple[dict, list[dict]]:
    """The session, or ReviewError if it can't be read or was never scrubbed (corrections must not be stored there)."""
    try:
        header, events = read_session(path)
    except (OSError, ValueError) as e:
        raise ReviewError(f"{Path(path).name}: {e}") from None
    if "version" not in (header.get("redaction") or {}):
        raise ReviewError(f"{Path(path).name}: not scrubbed (no redaction record)")
    return header, events


def coerce(field: str, value: Any, events: list[dict] | None = None) -> Any:
    """Turn CLI text into the right type for the field, or raise ReviewError."""
    if field not in FIELDS:
        raise ReviewError(f"field must be one of {', '.join(FIELDS)}")
    if field == "reviewed":
        if isinstance(value, bool):
            return value
        v = str(value).strip().lower()
        if v in ("true", "yes", "y", "1"):
            return True
        if v in ("false", "no", "n", "0"):
            return False
        raise ReviewError("reviewed must be true or false")
    if field == "result" and value not in RESULTS:
        raise ReviewError(f"result must be one of {', '.join(sorted(RESULTS))}")
    if field == "mistake" and value not in MISTAKES:
        raise ReviewError(f"mistake must be one of {', '.join(MISTAKES)} (AnnotationStandard v1.0)")
    if field == "depth":
        try:
            value = int(str(value).strip())
        except ValueError:
            raise ReviewError("depth must be an integer: -1 starts a subtask, 0 continues, N finishes N levels") from None
    elif field in _LISTS:
        value = value if isinstance(value, list) else [s.strip() for s in str(value).split(",") if s.strip()]
    elif field == "mistake_note" and str(value).strip() == "":
        return None  # removes the note
    elif not isinstance(value, str) or not value.strip():
        raise ReviewError(f"{field} can't be empty")
    else:
        value = value.strip()
    errs = annotation_errors({field: value}, field)
    if errs:
        raise ReviewError("; ".join(errs))
    return value


def rows(events: list[dict], *, unreviewed: bool = False, mistakes: bool = False) -> list[dict]:
    """Annotations with their (corrected) labels and the event they describe."""
    corrected = apply_corrections(events)
    by_id = {e["id"]: e for e in corrected}
    out = []
    for a in corrected:
        if a.get("type") != "annotation":
            continue
        if unreviewed and a.get("reviewed"):
            continue
        if mistakes and not (is_mistake(a) or a.get("result") == "failure"):
            continue
        tgt = by_id.get(a["target"], {})
        what = tgt.get("command") if tgt.get("type") == "command" else f"{tgt.get('change', '')} {tgt.get('path', '')}".strip()
        out.append({"id": a["id"], "target": a["target"], "event": what, "goal": a.get("goal"), "tool": a.get("tool"),
                    "subtools": a.get("subtools", []), "result": a.get("result"), "mistake": a.get("mistake"),
                    "mistake_note": a.get("mistake_note"), "secrets": a.get("secrets", []),
                    "summary": a.get("summary"), "depth": a.get("depth", 0), "reviewed": bool(a.get("reviewed")),
                    "changed": a.get("changed_fields", [])})
    return out


def _scrubber(header: dict, events: list[dict]):
    """A scrubber that continues the session's placeholder numbering (in memory only)."""
    from capture.scrubbing import PlaceholderMap, Scrubber

    return Scrubber(mapping=PlaceholderMap.after(header, events))


def _next_id(events: list[dict]) -> str:
    used = {e.get("id") for e in events}
    n = sum(1 for e in events if e.get("type") == "correction") + 1
    while f"x{n}" in used:
        n += 1
    return f"x{n}"


def make_corrections(path: Path, annotation_id: str, changes: dict[str, Any], author: str,
                     now: str | None = None) -> list[dict]:
    """Append one correction per field. Returns the events written."""
    if not _AUTHOR.match(author or ""):
        raise ReviewError("author must be a short handle (letters, digits, _ . -), not a full name")
    header, events = load(path)
    current = {a["id"]: a for a in apply_corrections(events) if a.get("type") == "annotation"}
    if annotation_id not in current:
        raise ReviewError(f"{annotation_id!r} is not an annotation in this session")
    stamp = now or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    # Ids and placeholder numbers come from every object in the file, not only the events
    # read_session keeps: a damaged event a reader skips still owns its id and its <IP_1>.
    every = every_object(path)
    # Free text from a person is scrubbed before it is stored: a pasted token
    # must not reach the session file, the dashboard or training data.
    scrubber = _scrubber(header, every)
    new_values = {f: coerce(f, raw, events) for f, raw in changes.items()}
    text = [f for f in new_values if f in _TEXT and isinstance(new_values[f], str)]
    for f, clean in zip(text, scrubber.scrub_texts([new_values[f] for f in text]) if text else []):
        new_values[f] = clean
    # tool names can't hold a placeholder (lowercase names only): a secret there is refused, not stored
    names = [new_values["tool"]] if isinstance(new_values.get("tool"), str) else []
    names += [s for s in new_values.get("subtools") or [] if isinstance(s, str)]
    if names and scrubber.scrub_texts(names) != names:
        raise ReviewError("tool/subtools look like they contain a secret; not stored")
    after = {**current[annotation_id], **new_values}
    errs = annotation_errors({k: v for k, v in after.items() if v is not None}, annotation_id)
    if errs:  # the corrected annotation as a whole must still be valid
        raise ReviewError("; ".join(errs))
    written = []
    all_events = list(every)
    for field, new in new_values.items():
        old = current[annotation_id].get(field)
        if isinstance(old, str) and field in _TEXT:
            old = scrubber.scrub_text(old)
        ev = {"type": "correction", "id": _next_id(all_events), "target": annotation_id, "field": field,
              "old": old, "new": new, "author": author, "t_created": stamp}
        errs = validate_event(ev)
        if errs:
            raise ReviewError("; ".join(errs))
        all_events.append(ev)
        written.append(ev)
    with Path(path).open("a", encoding="utf-8") as fh:
        for ev in written:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return written


def accept(path: Path, annotation_id: str, author: str, now: str | None = None) -> list[dict]:
    """A person checked the labels and agrees: recorded, not silently assumed."""
    return make_corrections(path, annotation_id, {"reviewed": True}, author, now)
