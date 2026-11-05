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
