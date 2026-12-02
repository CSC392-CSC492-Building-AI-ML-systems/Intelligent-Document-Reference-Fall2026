"""A recording worked inside `tmux` imports with its commands (KAN-159).

tmux 3.5 and later ask the terminal for its colour scheme on start (``CSI ? 996 n``), a private device-status
query. pyte passes it to ``report_device_status`` with ``private=True`` and raised, so the scrubber's
full-screen pass stopped the whole import. ``data/inside-tmux.cast`` is a real tmux 3.8 recording of a made-up
session (``data/record_tmux.py`` made it).
"""

from __future__ import annotations

import json
from pathlib import Path

from capture.live import import_cast

CAST = Path(__file__).parent / "data" / "inside-tmux.cast"


def test_a_session_recorded_inside_tmux_is_imported_with_its_commands():
    header, events, cast, _ = import_cast(CAST.read_text(), source="test", consent="yes", license="none")
    cmds = [(e["command"], e["cwd"]) for e in events if e["type"] == "command"]
    assert "SCREEN" not in header["redaction"]["replaced"]
    assert cmds[1:7] == [("ls", "~/proj"), ("echo hello from tmux", "~/proj"), ("mkdir demo && cd demo", "~/proj"),
                         ("git init -q", "~/proj/demo"), ("git status --short", "~/proj/demo"), ("cd ..", "~/proj/demo")]
    assert cmds[0][0] == "cd proj" and cmds[-1][0] == "exit"
    out = {e["command"]: e["output"] for e in events if e["type"] == "command"}
    assert "README.md" in out["ls"] and out["echo hello from tmux"] == "hello from tmux"
    assert "box" not in cast  # the made-up host on every prompt row is scrubbed


def test_a_private_device_status_query_on_the_alternate_screen_does_not_stop_the_import():
    ev = [[0.1, "o", "\x1b[?1049h\x1b[?996n\x1b[H\x1b[2J$ "], [0.2, "i", "l"], [0.21, "o", "l"], [0.3, "i", "s"],
          [0.31, "o", "s"], [0.4, "i", "\r"], [0.42, "o", "\r\nnotes.txt\r\n$ "], [0.5, "o", "\x1b[?1049l"]]
    rec = "\n".join(json.dumps(x) for x in [{"version": 2, "width": 60, "height": 12}, *ev]) + "\n"
    _, events, _, _ = import_cast(rec, source="test", consent="yes", license="none")
    assert [e["command"] for e in events if e["type"] == "command"] == ["ls"]
