"""Event schema v1 validator (KAN-102)."""

from __future__ import annotations

import copy
import random

import pytest

from contracts import (
    dumps_session,
    evidence_id,
    loads_session,
    parse_evidence_id,
    validate_event,
    validate_session,
    validate_session_header,
)

HEADER = {"type": "session", "schema": "events-v1", "id": "s1", "origin": "mock",
          "provenance": {"source": "t"}, "redaction": {"version": "x", "replaced": {}}}
CMD = {"type": "command", "id": "c1", "t": 1.0, "t_end": 2.0, "duration": 1.0, "command": "ls", "cwd": "/",
       "exit_code": 0, "output": ""}
EDIT = {"type": "file_edit", "id": "f1", "t": 1.0, "t_end": 2.0, "path": "/a", "tool": "vim", "command": "vim /a",
        "change": "modified", "is_config": False, "diff": "--- a/a\n+++ b/a\n", "binary": False, "truncated": False,
        "redaction": "scrub-0.2.0"}
ANN = {"type": "annotation", "id": "a1", "target": "c1", "goal": "g", "result": "success"}


# -- the validator --------------------------------------------------------------


def test_good_session_validates():
    assert validate_session(HEADER, [CMD, EDIT, ANN]) == []


@pytest.mark.parametrize("field", [k for k in CMD if k != "type"])
def test_missing_required_command_field(field):
    ev = {k: v for k, v in CMD.items() if k != field}
    assert validate_event(ev)


@pytest.mark.parametrize("ev,needle", [
    ({**CMD, "exit_code": True}, "bool"),
    ({**CMD, "t": "1"}, "type str"),
    ({**CMD, "t": -1}, "negative"),
    ({**CMD, "t_end": 0.5}, "before"),
    ({**EDIT, "change": "renamed"}, "change"),
    ({**EDIT, "diff": None}, "neither binary"),
    ({**ANN, "result": "maybe"}, "result"),
    ({"type": "resize", "id": "r", "t": 1, "cols": 0, "rows": 5}, "positive"),
    ({**CMD, "term": {"cols": 80}}, "rows"),
    ({"type": "nope", "id": "x"}, "unknown type"),
    ([1, "o", "x"], "not an object"),
])
def test_bad_events(ev, needle):
    errs = validate_event(ev)
    assert errs and any(needle in e for e in errs), errs


def test_extra_fields_are_allowed():
    assert validate_event({**CMD, "x_custom": [1, 2]}) == []


def test_header_rules():
    assert validate_session_header(HEADER) == []
    assert validate_session_header({**HEADER, "schema": "events-v0"})
    assert validate_session_header({**HEADER, "origin": "elsewhere"})
    assert any("not scrubbed" in e for e in validate_session_header({**HEADER, "redaction": {}}))


def test_duplicate_ids_and_dangling_references():
    errs = validate_session(HEADER, [CMD, CMD, {**ANN, "target": "c99"}, {**EDIT, "command_id": "c42"}])
    assert any("duplicate" in e for e in errs)
    assert any("'c99' does not exist" in e for e in errs)
    assert any("'c42' does not exist" in e for e in errs)


def test_round_trip_and_tolerant_loading():
    text = dumps_session(HEADER, [CMD, EDIT])
    assert loads_session(text) == (HEADER, [CMD, EDIT])
    broken = text + "{oops\n[1,2]\n"
    with pytest.raises(ValueError):
        loads_session(broken)
    h, evs = loads_session(broken, strict=False)
    assert h["_skipped_lines"] == 2 and len(evs) == 2
    with pytest.raises(ValueError):
        loads_session("")


def test_evidence_ids():
    eid = evidence_id("live-abc", "c3")
    assert eid == "live-abc#c3" and parse_evidence_id(eid) == ("live-abc", "c3")
    with pytest.raises(ValueError):
        parse_evidence_id("no-hash")


# -- consumers: a reader must survive what producers emit ---------------------------


def test_reader_survives_corrupted_session_file():
    text = dumps_session(HEADER, [CMD, EDIT, ANN])
    lines = text.splitlines()
    corrupted = "\n".join(lines[:2] + ["\x00\x00garbage", lines[2][:20]] + lines[3:])
    h, evs = loads_session(corrupted, strict=False)
    assert h["_skipped_lines"] == 2
    assert [e["id"] for e in evs] == ["c1", "a1"]


def test_validator_never_crashes_on_mutations():
    rng = random.Random(7)
    values = [None, 0, -1, 1.5, True, "", "x", [], {}, {"cols": "a"}]
    for _ in range(500):
        ev = copy.deepcopy(rng.choice([CMD, EDIT, ANN]))
        for _ in range(rng.randint(1, 3)):
            k = rng.choice(list(ev))
            if rng.random() < 0.3:
                ev.pop(k)
            else:
                ev[k] = rng.choice(values)
        assert isinstance(validate_event(ev), list)
