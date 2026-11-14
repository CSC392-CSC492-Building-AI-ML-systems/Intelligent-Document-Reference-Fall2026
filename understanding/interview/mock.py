"""Group 6's mock sessions as schema-v1 sessions, so the interviewer can run on them (KAN-141).

The acceptance tests A1-A8 (docs/KAN-10-interviewer.md) were written against
``data/samples/mock_events/sessions/*.json``, Group 6's own format. The
interviewer reads schema v1 only, so this maps one mock session onto it; it is
the reverse of ``contracts/group6.py``:

* ``t`` = seconds since the session's first ``ts``; ``started`` = that ts.
* every command and file edit gets an annotation: ``goal`` = the last entry of
  ``goal_path``; ``result`` = failure for a ``mistake`` or ``successFailure``
  tag or a non-zero exit code (130 is Ctrl-C, not a failure); ``mistake`` =
  ``other`` for a ``mistake`` tag (the mock data has no categories); a
  ``secret`` or password tag becomes ``secrets: ["credential_in_output"]``.
* each run of events with the same ``goal_path`` is one top-level goal (the
  last event of a run closes it with ``depth: 1``), so chains stay inside the
  subgoal the mock author grouped them under.

Ids are kept (``evt_nginx_04``), so an answer key written against the mock
files still names the same events.
"""

from __future__ import annotations

import datetime as dt

from contracts.events import SCHEMA_VERSION, normalize_tool

SECRET_TAGS = frozenset({"password", "passwordPrompt", "passwordAgain", "secret"})
_WRAPPERS = {"sudo", "env", "time", "nohup", "command", "doas"}


def _ts(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def _tool(command: str | None) -> str:
    words = (command or "").split()
    while words and (words[0] in _WRAPPERS or words[0].startswith("-")):
        words = words[1:]  # also drops sudo's own options (-u postgres keeps "postgres": close enough for a tag)
    return normalize_tool(words[0]) if words else "none"


def _failed(ev: dict) -> bool:
    tags = set(ev.get("tags") or ())
    return bool(tags & {"mistake", "successFailure"}) or (
        ev["kind"] == "command" and ev.get("exit_code") not in (0, None, 130))


def from_mock(session: dict) -> tuple[dict, list[dict]]:
    """(header, events) in schema v1 for one Group 6 mock session object."""
    raw = sorted(session["events"], key=lambda e: e["ts"])
    t0 = _ts(raw[0]["ts"]) if raw else dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
    header = {
        "type": "session", "schema": SCHEMA_VERSION, "id": session["session_id"], "origin": "mock",
        "started": t0.isoformat(),
        "provenance": {"source": "data/samples/mock_events", "consent": "synthetic", "license": "CC0-1.0"},
        "redaction": {"version": "synthetic", "replaced": {}},
    }
    events: list[dict] = []
    anns: list[dict] = []
    for i, ev in enumerate(raw):
        t = (_ts(ev["ts"]) - t0).total_seconds()
        if ev["kind"] == "command":
            events.append({"type": "command", "id": ev["id"], "t": t, "t_end": None, "duration": None,
                           "command": ev["command"], "cwd": ev.get("cwd"), "exit_code": ev.get("exit_code"),
                           "output": ev.get("output_tail") or ""})
        else:
            events.append({"type": "file_edit", "id": ev["id"], "t": t, "t_end": None, "path": ev["path"],
                           "tool": "editor", "command": ev.get("command") or "", "change": "modified",
                           "is_config": True, "diff": ev.get("diff") or "", "binary": False, "truncated": False,
                           "redaction": "synthetic"})
        tags = set(ev.get("tags") or ())
        nxt = raw[i + 1] if i + 1 < len(raw) else None
        ann = {"type": "annotation", "id": f"a_{ev['id']}", "target": ev["id"], "goal": ev["goal_path"][-1],
               "tool": _tool(ev.get("command")) if ev["kind"] == "command" else "none",
               "result": "failure" if _failed(ev) else "success",
               "mistake": "other" if "mistake" in tags else "none",
               "depth": 1 if nxt is None or nxt["goal_path"] != ev["goal_path"] else 0}
        if tags & SECRET_TAGS:
            ann["secrets"] = ["credential_in_output"]
        anns.append(ann)
    return header, events + anns
