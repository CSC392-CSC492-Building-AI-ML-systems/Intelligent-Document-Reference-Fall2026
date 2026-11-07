"""Contract tests (KAN-108): every component that writes events writes valid schema v1,
even from broken recordings. When a new producer lands, add it here.
"""

from __future__ import annotations

import json
import random

import pytest

from capture.live import Session, import_cast
from capture.scrubbing.planted_set import build_cases
from contracts import loads_session, validate_session
from contracts.fixtures import load_sessions

# -- producers: everything that writes events must write valid schema v1 ---------


def _broken_variants(cast_text: str, seed: int) -> list[str]:
    """Realistic damage: truncated file, garbage lines, missing fields, bad times."""
    rng = random.Random(seed)
    lines = cast_text.splitlines()
    out = [
        "\n".join(lines[: max(2, len(lines) // 2)]) + '\n[3.5, "o", "half a li',  # recorder killed mid-write
        "\n".join(lines[:1] + ["not json", "[]", '["x", "o", "y"]', "{}"] + lines[1:]),
        "\n".join(lines[:1] + [json.dumps([rng.random() * 100, "o", "jump"])] + lines[1:]),  # time out of order
        "\n".join(lines[:1] + [json.dumps([1.0, "r", "garbage-size"]), json.dumps([1.0, "r", "0x0"])] + lines[1:]),
        lines[0] + "\n",  # header only
    ]
    return out


CASTS = [(c.name, c.cast) for c in build_cases()]


@pytest.mark.parametrize("name,text", CASTS, ids=[n for n, _ in CASTS])
def test_importer_output_is_valid_even_when_broken(name, text):
    for i, variant in enumerate([text] + _broken_variants(text, hash(name) & 0xFFFF)):
        h, evs, _, _ = import_cast(variant, source="t", consent="synthetic", license="none")
        errs = validate_session(h, evs)
        assert errs == [], f"variant {i}: {errs[:3]}"


def test_live_session_output_is_valid(tmp_path):
    s = Session.start(tmp_path / "s", source="t", consent="c", license="l", cols=80, rows=24, now=0.0, memory=False)
    (tmp_path / "x.txt").write_text("a\n")
    for i, (cmd, code) in enumerate([("vim x.txt", 0), ("make", 2), ("", 0)]):
        Session.load(s.dir).preexec(cmd, str(tmp_path), t=i + 0.1)
        (tmp_path / "x.txt").write_text(f"v{i}\n")
        Session.load(s.dir).precmd(code, t=i + 0.5, cols=80 + i, rows=24)
    out = Session.load(s.dir).stop(t=9)
    assert validate_session(*loads_session(out.read_text(encoding="utf-8"))) == []


def test_fixtures_are_valid():
    sessions = load_sessions()
    assert len(sessions) >= 6
    for sid, (h, evs) in sessions.items():
        assert validate_session(h, evs) == [], sid
