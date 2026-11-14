"""Contract tests for readers (KAN-137): every reader handles every fixture and every damaged file.

test_contracts.py checks the writers. This is the other half: each component that
reads session files gets the six schema-v1 fixtures plus truncated, malformed and
unscrubbed files, and must never crash. A reader either uses a file (a damaged one
with its broken parts skipped) or refuses it and says so: a message on stderr or
in the log, an error page, or a "format problems" mark on the dashboard.

Readers, each called the way its users call it:

* knowledge adapter: ``sessions.adapter.load_event_sessions`` (Group 6's search and hints);
* dashboard: ``render_home`` and ``render_session`` (web.dashboard);
* post-mortem: ``python -m artifacts.postmortem SESSION --json``;
* training export: ``python -m artifacts.trainrec export DIR`` and ``dataset DIR``;
* procedures: ``python -m understanding.procedures merge SESSION --json``;
* review: ``python -m understanding.review list SESSION --json``.

The writers that append to a session (review's ``correct``, the interview's ``answer``) are checked too: they must
not reuse an id or a placeholder number that a damaged event, skipped by readers, already holds.
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pytest

from contracts.fixtures import DATA

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = sorted(DATA.glob("*.events.jsonl"))
BASE = DATA / "mock-python-venv.events.jsonl"  # has non-ASCII output, so byte cuts can split a character


# -- inputs ----------------------------------------------------------------------------


def _lines() -> list[str]:
    return BASE.read_text(encoding="utf-8").splitlines()


def _with(events: list[dict]) -> str:
    """The base session with these extra events after its own."""
    return "\n".join(_lines() + [json.dumps(e) for e in events]) + "\n"


def _header() -> dict:
    return json.loads(_lines()[0])


def _damaged() -> dict[str, bytes]:
    raw = BASE.read_bytes()
    text = raw.decode("utf-8")
    lines = _lines()
    cut_char = raw.index("×".encode()) + 1  # inside the two bytes of a UTF-8 character
    unscrubbed = {k: v for k, v in _header().items() if k != "redaction"}
    out = {
        "empty": b"",
        "blank_lines": b"\n\n  \n",
        "truncated_mid_line": text[: len(text) * 2 // 3].encode(),
        "truncated_mid_character": raw[:cut_char],
        "truncated_mid_header": lines[0][:40].encode(),
        "header_only": (lines[0] + "\n").encode(),
        "garbage_lines": "\n".join(lines[:2] + ["{not json", "[1, 2]", "null", "42", '"text"'] + lines[2:]).encode(),
        "no_header": "\n".join(lines[1:]).encode(),
        "header_is_an_event": "\n".join(lines[1:2] + lines[1:]).encode(),
        "header_not_an_object": "\n".join(["[]"] + lines[1:]).encode(),
        "header_wrong_types": "\n".join([json.dumps({**_header(), "id": 7, "started": 5, "redaction": "yes",
                                                      "provenance": [], "term": "big"})] + lines[1:]).encode(),
        "header_bad_values": "\n".join([json.dumps({**_header(), "started": "yesterday", "term": {"cols": -1}})]
                                       + lines[1:]).encode(),
        "binary": bytes(range(256)) * 4,
        "wrong_field_types": _with([
            {"type": "command", "id": "c90", "t": "soon", "t_end": None, "duration": "long", "command": 42,
             "cwd": ["x"], "exit_code": "1", "output": {"a": 1}, "output_truncated": "no", "term": None},
            {"type": "file_edit", "id": "f91", "t": 1e309, "path": None, "diff": 5, "change": 3, "is_config": "y"},
            {"type": "annotation", "id": "a92", "target": "c90", "goal": None, "tool": 1, "result": "maybe",
             "mistake": ["typo"], "summary": {}, "depth": "x"},
            {"type": "correction", "id": "x93", "target": "a92", "field": "depth", "old": 0, "new": "deep"},
        ]).encode(),
        "missing_fields": _with([
            {"type": "command"}, {"type": "file_edit", "id": "f94"}, {"type": "annotation", "id": "a95"},
            {"type": "correction", "id": "x96"}, {"id": "c97"}, {},
        ]).encode(),
        "dangling_references": _with([
            {"type": "annotation", "id": "a98", "target": "nope", "goal": "g", "tool": "t", "result": "success",
             "mistake": "none", "summary": "s", "depth": 99},
            {"type": "correction", "id": "x99", "target": "a-missing", "field": "summary", "old": "a", "new": "b",
             "author": "r", "t_created": "2026-11-01T12:00:00+00:00"},
        ]).encode(),
        "duplicate_ids": "\n".join(lines + lines[1:]).encode(),
        "unknown_types": _with([{"type": "telemetry", "id": "z1", "t": 1.0}, {"type": 5, "id": "z2"}]).encode(),
        "unscrubbed": "\n".join([json.dumps(unscrubbed)] + lines[1:]).encode(),
    }
    return out


DAMAGED = _damaged()
CASES = [(p.name.removesuffix(".events.jsonl"), p.read_bytes()) for p in FIXTURES] + sorted(DAMAGED.items())
VALID = {p.name.removesuffix(".events.jsonl") for p in FIXTURES}
# damaged files whose readable part is still usable: a reader that uses one must say it skipped something
PARTLY_DAMAGED = {"truncated_mid_line", "truncated_mid_character", "garbage_lines", "wrong_field_types", "missing_fields"}


# -- readers -----------------------------------------------------------------------------


@dataclass
class Outcome:
    used: bool  # the reader produced its normal output from the file
    message: str  # what it said about the file (stderr, log, error page)


def _cli(main: Callable[[list[str]], int], argv: list[str]) -> tuple[int, str, str]:
    class _Out(io.StringIO):  # the CLIs call sys.stdout.reconfigure(encoding="utf-8")
        def reconfigure(self, **_):
            pass

    out, err = _Out(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as e:  # argparse
            code = e.code if isinstance(e.code, int) else 1
    return code or 0, out.getvalue(), err.getvalue()


def _knowledge(path: Path, tmp: Path, caplog) -> Outcome:
    pytest.importorskip("pydantic")
    if str(ROOT / "knowledge") not in sys.path:
        sys.path.append(str(ROOT / "knowledge"))
    from sessions.adapter import adapt, load_event_sessions, read_session

    with caplog.at_level(logging.WARNING, logger="sessions.adapter"):
        session = read_session(path)
        events = load_event_sessions(path.parent)  # what search, hints and ask load
    if session is None:
        assert events == []
        return Outcome(False, caplog.text)
    assert len(events) == len(adapt(*session))
    return Outcome(True, caplog.text)


def _dashboard(path: Path, tmp: Path, caplog) -> Outcome:
    from web.dashboard.pages import render_home, render_session

    home = render_home(path.parent)
    assert path.name in home or "<td><a href=\"/session/" in home, "the dashboard lost the file"
    page = render_session(path)
    flagged = any(s in home for s in ("format problems", "unreadable", "not scrubbed"))
    used = "<table>" in page and "<th>Event</th>" in page
    return Outcome(used and not flagged, home if flagged else page)


def _postmortem(path: Path, tmp: Path, caplog) -> Outcome:
    from artifacts.postmortem.__main__ import main

    code, out, err = _cli(main, [str(path), "--json"])
    if code == 0:
        json.loads(out)
    return Outcome(code == 0, err)


def _trainrec(path: Path, tmp: Path, caplog) -> Outcome:
    from artifacts.trainrec.__main__ import main

    code, _, err = _cli(main, ["export", str(path.parent), "-o", str(tmp / "out.jsonl")])
    report = json.loads(err.strip().splitlines()[-1]) if code == 0 else {}
    code2, _, err2 = _cli(main, ["dataset", str(path.parent), "-o", str(tmp / "ds")])
    assert code2 == code, (err, err2)
    if code != 0 or report.get("skipped"):
        return Outcome(False, err)
    return Outcome(True, json.dumps(report["damaged"]) if report.get("damaged") else "")


def _procedures(path: Path, tmp: Path, caplog) -> Outcome:
    from understanding.procedures.__main__ import main

    code, out, err = _cli(main, ["merge", str(path), "--json"])
    if code == 0:
        json.loads(out)
    return Outcome(code == 0, err)


def _review(path: Path, tmp: Path, caplog) -> Outcome:
    from understanding.review.__main__ import main

    code, out, err = _cli(main, ["list", str(path), "--json"])
    if code == 0:
        json.loads(out)
    return Outcome(code == 0, err)


READERS = {"knowledge_adapter": _knowledge, "dashboard": _dashboard, "postmortem": _postmortem,
           "training_export": _trainrec, "procedures": _procedures, "review": _review}


@pytest.mark.parametrize("case,data", CASES, ids=[c for c, _ in CASES])
@pytest.mark.parametrize("reader", sorted(READERS))
def test_reader_never_crashes(reader, case, data, tmp_path, caplog):
    d = tmp_path / "sessions"
    d.mkdir()
    path = d / f"{case}.events.jsonl"
    path.write_bytes(data)
    try:
        got = READERS[reader](path, tmp_path, caplog)
    except (pytest.skip.Exception, AssertionError):
        raise
    except Exception as e:  # noqa: BLE001 - that is the point
        pytest.fail(f"{reader} crashed on {case}: {type(e).__name__}: {e}")
    if case in VALID:
        assert got.used, f"{reader} did not use the valid fixture {case}: {got.message}"
    elif case == "unscrubbed":  # the schema says never to store one: every reader refuses or flags it
        assert not got.used and "scrub" in got.message.lower(), f"{reader} used an unscrubbed session"
    elif got.used and case in PARTLY_DAMAGED:
        assert got.message.strip(), f"{reader} used {case} without saying it skipped damaged lines"
    elif not got.used:
        assert got.message.strip(), f"{reader} refused {case} without saying why"


# -- writers that append to a session with lines readers skip (review R6-security-5/6) ---------------


def _damaged_session(tmp: Path, damage: Callable[[dict], None]) -> tuple[Path, str, str]:
    """A session whose one command holds <IP_1>, with one event damaged so read_session skips it."""
    from contracts.fixtures.build import S

    s = S("rv")
    c = s.cmd("ssh admin@<IP_1> uptime", "up 3 days", 0)
    a = s.ann(c, "Check the server", "ssh", "success", "Checked uptime on the server")
    s.correct(a, "summary", "Checked uptime on the server", "Checked uptime")
    lines = []
    for line in s.dumps().splitlines():
        ev = json.loads(line)
        damage(ev)
        lines.append(json.dumps(ev))
    path = tmp / "rv.events.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path, a, c


def _ids(path: Path) -> list[str]:
    return [json.loads(line).get("id") for line in path.read_text(encoding="utf-8").splitlines()[1:]]


def _correct(path: Path, annotation: str, value: str) -> None:
    from understanding.review.__main__ import main

    code, _, err = _cli(main, ["correct", str(path), annotation, "--author", "reviewer-2", "--set", value])
    assert code == 0, err


def test_review_never_reuses_the_id_of_a_skipped_event(tmp_path):
    def bad_author(ev):  # the earlier correction has a wrong type: readers skip it, but it keeps id x1
        if ev.get("type") == "correction":
            ev["author"], ev["id"] = 7, "x1"

    path, a, _ = _damaged_session(tmp_path, bad_author)
    _correct(path, a, "goal=Check the box")
    ids = _ids(path)
    assert len(ids) == len(set(ids)), ids


def test_review_never_reuses_a_placeholder_number_a_skipped_event_holds(tmp_path):
    def bad_time(ev):  # the command holding <IP_1> has a damaged time, and the header counts nothing
        if ev.get("type") == "command":
            ev["t"] = "3.0"
        if ev.get("type") == "session":
            ev["redaction"]["replaced"] = {}

    path, a, _ = _damaged_session(tmp_path, bad_time)
    _correct(path, a, "summary=Checked db7.fakeSensitiveMarker123.example.com and 10.9.8.7")
    new = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])["new"]
    assert "10.9.8.7" not in new and "<IP_1>" not in new, new


def test_interview_never_reuses_an_id_or_placeholder_a_skipped_event_holds(tmp_path):
    from understanding.interview.core import answer

    def damage(ev):
        if ev.get("type") == "command":
            ev["t"] = "3.0"
        if ev.get("type") == "session":
            ev["redaction"]["replaced"] = {}

    path, _, c = _damaged_session(tmp_path, damage)
    with path.open("a", encoding="utf-8") as fh:  # an earlier explanation, damaged: it keeps id e1
        fh.write(json.dumps({"type": "explanation", "id": "e1", "target": 5, "question": "q", "answer": "a"}) + "\n")
        fh.write(json.dumps({"type": "command", "id": "c9", "t": 9.0, "t_end": 10.0, "duration": 1.0, "command": "ls",
                             "cwd": "/", "exit_code": 0, "output": "", "output_truncated": False}) + "\n")
    ev = answer(path, "c9", "why?", "to check 10.9.8.7", "me")
    ids = _ids(path)
    assert len(ids) == len(set(ids)) and "<IP_1>" not in ev["answer"] and "10.9.8.7" not in ev["answer"], (ids, ev)
