"""events-v1 session -> Group 6's mock event format (data/samples/mock_events/README.md, KAN-89).

Group 6's search and tools (knowledge/sessions) read their own format: one
JSON file per session with ``session_id`` and ``events`` of ``{id, ts, kind,
goal_path, tags, notes, command, cwd, exit_code, output_tail, path, diff}``.
That README says an adapter will map real events onto it; this is it.

Mapping:

* ``ts`` = session ``started`` + event ``t`` (UTC). A session with no start
  date uses 1970-01-01 + t, so order is kept but dates are not real.
* ``goal_path`` = goal-tree path (top-level goal ... this event's goal), from
  the annotations' AnnotationStandard ``depth`` (contracts.annotation_v1).
  An event with no annotation gets ``["(untagged)"]``.
* ``tags`` / ``notes``: ``mistake`` + ``notes.mistakeReason`` (the category,
  plus the mistake_note) when the annotation has a mistake; ``successResult``
  for result success, ``successFailure`` for failure; ``secret`` when the
  annotation lists secrets.
* ``exit_code`` is required by Group 6 for commands; an imported command with
  an unknown exit code takes 0/1 from its annotation's result, and is left
  out (counted in ``dropped``) when there is no result to go on.
* ``output_tail`` = the last 500 characters of the (scrubbed) output; a file
  edit with no diff (binary or too large) is sent with ``diff: ""`` and a note.

Ids are ``<session id>#<event id>`` (evidence ids), unique across sessions.
"""

from __future__ import annotations

import datetime as dt
from typing import Sequence

from .annotation_v1 import goal_tree
from .events import apply_corrections, evidence_id, is_mistake

TAIL = 500


def _start(header: dict) -> dt.datetime:
    s = header.get("started")
    if isinstance(s, str):
        try:
            d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            pass
    return dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def to_group6(header: dict, events: Sequence[dict]) -> tuple[dict, list[str]]:
    """(Group 6 session object, ids of events that could not be mapped)."""
    evs = apply_corrections(events)
    steps = sorted((e for e in evs if e.get("type") in ("command", "file_edit")),
                   key=lambda e: (e["t"], 0 if e["type"] == "command" else 1, e["id"]))
    anns = {e["target"]: e for e in evs if e.get("type") == "annotation"}
    ordered = [anns[s["id"]] for s in steps if s["id"] in anns]
    nodes, node_of = goal_tree(ordered)
    by_node = {n["id"]: n for n in nodes}

    def path_of(ann: dict | None) -> list[str]:
        if ann is None:
            return ["(untagged)"]
        out, nid = [], node_of[ann["id"]]
        while nid is not None:
            out.append(by_node[nid]["goal"] or "(no goal)")
            nid = by_node[nid]["parent"]
        return out[::-1]

    t0 = _start(header)
    out_events, dropped = [], []
    for s in steps:
        a = anns.get(s["id"])
        tags, notes = [], {}
        if a is not None:
            if is_mistake(a):
                tags.append("mistake")
                notes["mistakeReason"] = a["mistake"] + (f": {a['mistake_note']}" if a.get("mistake_note") else "")
            if a.get("result") == "success":
                tags.append("successResult")
            elif a.get("result") == "failure":
                tags.append("successFailure")
            if a.get("secrets"):
                tags.append("secret")
        ev = {"id": evidence_id(header["id"], s["id"]), "ts": (t0 + dt.timedelta(seconds=float(s["t"]))).isoformat(),
              "kind": s["type"], "goal_path": path_of(a), "tags": tags, "notes": notes}
        if s["type"] == "command":
            code = s.get("exit_code")
            if code is None:
                result = (a or {}).get("result")
                code = 0 if result == "success" else 1 if result in ("failure", "partial") else None
                if code is None:
                    dropped.append(s["id"])
                    continue
                notes["exitCode"] = "inferred from the annotation (not recorded)"
            ev.update({"command": s["command"], "cwd": s.get("cwd"), "exit_code": int(code),
                       "output_tail": (s.get("output") or "")[-TAIL:]})
        else:
            ev.update({"path": s["path"], "diff": s.get("diff") or ""})
            if s.get("diff") is None:
                notes["diff"] = "binary or too large; not recorded"
        out_events.append(ev)
    return {"session_id": header["id"], "title": (ordered[0]["goal"] if ordered else header["id"]),
            "events": out_events}, dropped
