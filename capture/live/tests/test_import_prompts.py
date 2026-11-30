"""The importer finds commands behind prompts of any theme (KAN-155).

bash from 5.1 and zsh turn bracketed paste on with every prompt; the importer learns the prompt
from that mark. Older bash does not mark it, so a few more prompt shapes are recognised from text.
The scored check is ``python -m model0.steps`` on ``data/samples/SYNTHETIC_steps_v1`` (runtime/)."""

from __future__ import annotations

from capture.live.importer import _PROMPTS, segment
from capture.live.text import render

PASTE = "\x1b[?2004h"
TERM = {"cols": 100, "rows": 30}


def _typed(t: float, text: str) -> list[list]:
    """Keys typed one by one, each echoed, then Enter."""
    out = []
    for i, ch in enumerate(text):
        out += [[t + i * 0.05, "i", ch], [t + i * 0.05 + 0.001, "o", ch]]
    end = t + len(text) * 0.05
    return out + [[end, "i", "\r"]]


def _commands(events) -> list[str]:
    return [e["command"] for e in segment(events, initial_term=TERM) if e["type"] == "command"]


def test_cr_cr_newline_keeps_the_line():
    """zsh answers Enter with "\\r\\r\\n"; the second carriage return must not wipe the line."""
    text, _ = render([[0.0, "o", "host% ls"], [0.1, "o", "\r\r\nfile\r\n"]])
    assert text.splitlines()[0] == "host% ls"


def test_zsh_prompt_with_right_prompt_is_learned():
    """A zsh prompt drawn after bracketed paste turns on, with a right-hand prompt, is learned exactly,
    so the command does not start with the right prompt's text."""
    prompt = "\r\x1b[J\x1b[1mdev@devbox\x1b[0m:~% \x1b[K\x1b[82C[0]\x1b[85D" + PASTE
    events = [[0.0, "o", prompt], *_typed(1.0, "cd proj"), [1.5, "o", "\x1b[?2004l\r\r\n"],
              [1.6, "o", prompt.replace("~", "~/proj")], *_typed(2.0, "ls"), [2.2, "o", "\x1b[?2004l\r\r\napp.py\r\n"],
              [2.3, "o", prompt.replace("~", "~/proj")]]
    assert _commands(events) == ["cd proj", "ls"]


def test_bash_marked_prompt_of_unknown_shape():
    """bash 5.2 prints the mark before its prompt; a two-line prompt the patterns don't know still works."""
    prompt = PASTE + "┌─ dev in ~/proj\r\n╰─‣ "  # a second line no prompt pattern matches
    events = [[0.0, "o", prompt], *_typed(1.0, "git status"), [1.6, "o", "\x1b[?2004l\r\nclean\r\n"],
              [1.7, "o", prompt]]
    assert _commands(events) == ["git status"]


def test_continuation_prompt_is_not_learned_as_a_prompt():
    """bash marks its PS2 prompt "> " too; those lines belong to the command above."""
    events = [[0.0, "o", PASTE + "$ "], *_typed(1.0, "echo 'a"), [1.5, "o", "\r\n" + PASTE + "> "],
              *_typed(2.0, "b'"), [2.2, "o", "\x1b[?2004l\r\na\r\nb\r\n" + PASTE + "$ "]]
    assert _commands(events) == ["echo 'a\nb'"]


def test_unmarked_prompt_shapes():
    """Shapes for shells that don't mark their prompts (bash 4.4 and 5.0)."""
    def cmd(line):
        m = next((p.match(line) for p in _PROMPTS if p.match(line)), None)
        return m and (line[m.end("p"):], m.groupdict().get("cwd"))

    assert cmd("[0] proj > git status") == ("git status", "proj")
    assert cmd("[130] ~/proj $ make") == ("make", "~/proj")
    assert cmd("dev@devbox ~/proj % ls") == ("ls", "~/proj")
    assert cmd("└─▶ cd proj") == ("cd proj", None)
    assert cmd("❯ ls") == ("ls", None)
    for output in ("- an item", "50% done", "> a quoted line", "[INFO] started", "total: 41"):
        assert cmd(output) is None, output
