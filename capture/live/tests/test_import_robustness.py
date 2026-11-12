"""Importer regressions from the PR audit (F32) and the review of #16 (bad records)."""

from __future__ import annotations

import json

from capture.live.importer import import_cast, load_cast_tolerant
from contracts import validate_session


def _cast(events, header=None) -> str:
    h = header or {"version": 2, "width": 80, "height": 24}
    return "\n".join(json.dumps(x) for x in [h, *events]) + "\n"


def test_records_with_non_text_data_are_skipped_not_copied():
    text = _cast([[1.0, "o", 17], [1.1, "o", {"secret": "x"}], [1.2, "o", "$ ls\r\n"]])
    header, events, skipped = load_cast_tolerant(text)
    assert skipped == 2 and all(isinstance(e[2], str) for e in events)
    _, _, clean, _ = import_cast(text, source="t", consent="synthetic", license="none")
    assert "17" not in clean.split("\n", 1)[1] and "secret" not in clean


def test_absurd_times_are_skipped_and_never_crash():
    text = _cast([[1e30, "o", "x"], [1e300, "o", "y"], [0.5, "o", "$ ls\r\n"]],
                 header={"version": 2, "width": 80, "height": 24, "timestamp": 1e30})
    header, evs, cast, _ = import_cast(text, source="t", consent="synthetic", license="none")
    assert header["started"] is None
    assert validate_session(header, evs) == []
    nan_line = '{"version": 2, "width": 80, "height": 24}\n[NaN, "o", "x"]\n[-3, "o", "y"]\n[0.1, "o", "$ ls\\r\\n"]\n'
    _, events, skipped = load_cast_tolerant(nan_line)
    assert skipped == 2 and len(events) == 1


def test_documentation_on_screen_is_not_a_command():
    """F32: with input recorded, only lines the user pressed Enter on are commands."""
    events = [[0.1, "o", "$ "]] + [[0.2 + i * 0.01, "i", ch] for i, ch in enumerate("cat README.md")] + [
        [0.4, "i", "\r"], [0.41, "o", "cat README.md\r\n"],
        [0.5, "o", "# Install\r\n$ pip install demo\r\n"], [0.6, "o", "$ "]]
    header, evs, _, _ = import_cast(_cast(events), source="t", consent="synthetic", license="none")
    cmds = [e["command"] for e in evs if e["type"] == "command"]
    assert cmds == ["cat README.md"]
    assert "pip install demo" in next(e for e in evs if e["type"] == "command")["output"]


def test_without_input_commands_are_marked_as_inferred():
    header, evs, _, _ = import_cast(_cast([[0.1, "o", "$ ls\r\nfile\r\n$ "]]), source="t", consent="c", license="l")
    assert [e["command"] for e in evs if e["type"] == "command"] == ["ls"]
    assert "no input recorded" in header["import"]["commands"]


def test_huge_integer_times_are_skipped_not_raised():
    """T16 (second review): 10**1000 is legal JSON that math.isfinite can't convert."""
    big = "1" + "0" * 1000
    text = ('{"version": 2, "width": 80, "height": 24, "timestamp": ' + big + '}\n'
            '[' + big + ', "o", "x"]\n[0.5, "o", "$ ls\\r\\n"]\n')
    header, evs, _, _ = import_cast(text, source="t", consent="synthetic", license="none")
    assert header["started"] is None and validate_session(header, evs) == []
    _, events, skipped = load_cast_tolerant(text)
    assert skipped == 1 and len(events) == 1
    _, _, skipped = load_cast_tolerant('{"version": 2}\n[' + "9" * 5000 + ', "o", "x"]\n')  # too long to parse
    assert skipped == 1


def _typed(t, text):
    return [[t + i * 0.001, "i", ch] for i, ch in enumerate(text)]


def _commands(events):
    _, evs, _, _ = import_cast(_cast(events), source="t", consent="synthetic", license="none")
    return [e["command"] for e in evs if e["type"] == "command"]


def test_documentation_followed_by_a_quick_command():
    """F32 (second review): the next real Enter is matched by what was typed, not just by time."""
    events = [[0.1, "o", "$ "], *_typed(0.11, "cat README.md"), [0.2, "i", "\r"], [0.21, "o", "cat README.md\r\n"],
              [0.3, "o", "# Install\r\n$ pip install demo\r\n"], [0.35, "o", "$ "], *_typed(0.36, "pwd"),
              [0.5, "i", "\r"], [0.51, "o", "pwd\r\n/home\r\n"], [0.6, "o", "$ "]]
    assert _commands(events) == ["cat README.md", "pwd"]


def test_password_enter_is_not_matched_to_the_next_command():
    events = [[0.1, "o", "$ "], *_typed(0.11, "sudo ls"), [0.2, "i", "\r"], [0.21, "o", "sudo ls\r\n[sudo] password: "],
              *_typed(0.3, "hunter22"), [0.4, "i", "\r"], [0.45, "o", "\r\nfile\r\n$ "], *_typed(0.5, "whoami"),
              [0.6, "i", "\r"], [0.61, "o", "whoami\r\nroot\r\n$ "]]
    assert _commands(events) == ["sudo ls", "whoami"]


def test_history_recall_falls_back_to_timing():
    events = [[0.1, "o", "$ "], [0.2, "i", "\x1b[A"], [0.21, "o", "make test"], [0.3, "i", "\r"],
              [0.31, "o", "\r\nok\r\n$ "]]
    assert _commands(events) == ["make test"]


def test_documentation_matching_the_next_command_is_not_that_command():
    """F32 (round 3): `$ pwd` shown in a README, then the user types pwd: the README line stays output,
    and the real pwd starts when it was typed."""
    events = [[0.1, "o", "$ "], *_typed(0.11, "cat README.md"), [0.2, "i", "\r"], [0.21, "o", "cat README.md\r\n"],
              [0.3, "o", "Usage:\r\n$ pwd\r\n"], [0.35, "o", "$ "], *_typed(0.36, "pwd"),
              [0.5, "i", "\r"], [0.51, "o", "pwd\r\n/home\r\n"], [0.6, "o", "$ "]]
    _, evs, _, _ = import_cast(_cast(events), source="t", consent="synthetic", license="none")
    cmds = [e for e in evs if e["type"] == "command"]
    assert [c["command"] for c in cmds] == ["cat README.md", "pwd"]
    assert "$ pwd" in cmds[0]["output"] and cmds[1]["t"] >= 0.5 and "/home" in cmds[1]["output"]
