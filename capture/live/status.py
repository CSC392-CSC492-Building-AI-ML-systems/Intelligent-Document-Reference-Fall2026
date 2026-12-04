"""The status line a recorded terminal shows on its bottom row (hooks/status.sh draws it).

The line is drawn in the terminal being recorded, so asciinema records it with everything
else. It is not something the user ran or a program printed: :func:`strip_status` takes
every drawing of it out of the raw cast before anything is scrubbed, rendered or stored, so
a session's outputs and its saved .cast are the same with the line on or off.

Each drawing is one write that starts with :data:`STATUS_START` (save cursor, then a colour
setting written in a form programs don't use) and ends with the next restore cursor. The first drawing at a
prompt has :data:`STATUS_ROOM` in front of it, which frees the bottom row.
"""

from __future__ import annotations

from typing import Any, Sequence

STATUS_START = "\x1b7\x1b[0;27;7m"
STATUS_END = "\x1b8"
STATUS_ROOM = "\x1bD\x1bM"  # index, reverse index: scrolls one line only when the cursor is on the bottom row
_OPENERS = (STATUS_ROOM + STATUS_START, STATUS_START)


def _held_tail(data: str) -> int:
    """How many characters at the end of ``data`` may be the start of a drawing that the next event finishes."""
    for n in range(min(len(data), len(_OPENERS[0]) - 1), 0, -1):
        tail = data[-n:]
        if any(o.startswith(tail) for o in _OPENERS):
            return n
    return 0


def strip_status(events: Sequence[Sequence[Any]]) -> list[list[Any]]:
    """``events`` ([time, code, data]) without the status line's drawings. A drawing cut in two by the
    recorder's read buffer is removed as well. Output events left empty are dropped; nothing else changes."""
    out: list[list[Any]] = []
    inside = False
    held, held_t = "", 0.0

    def flush() -> None:
        nonlocal held
        if held and not inside:
            if out and out[-1][1] == "o" and out[-1][0] == held_t:
                out[-1][2] += held  # it was the end of that event, and no drawing followed
            else:
                out.append([held_t, "o", held])
        held = ""

    for ev in events:
        if len(ev) < 3 or ev[1] != "o" or not isinstance(ev[2], str):
            flush()
            out.append(list(ev))
            continue
        data = ev[2]
        if held:
            joined = held + data
            if inside or any(joined.startswith(o) or o.startswith(joined) for o in _OPENERS):
                data, held = joined, ""
            else:
                flush()  # the last event only looked like the start of a drawing
        kept: list[str] = []
        while data:
            if inside:
                end = data.find(STATUS_END)
                if end < 0:
                    held = "\x1b" if data.endswith("\x1b") else ""
                    break
                data, inside = data[end + len(STATUS_END):], False
                continue
            start = data.find(STATUS_START)
            if start < 0:
                n = _held_tail(data)
                kept.append(data[: len(data) - n])
                held = data[len(data) - n:] if n else ""
                break
            head = data[:start]
            kept.append(head[: -len(STATUS_ROOM)] if head.endswith(STATUS_ROOM) else head)
            data, inside = data[start + len(STATUS_START):], True
        held_t = ev[0]
        text = "".join(kept)
        if text:
            out.append([ev[0], "o", text, *ev[3:]])
    flush()
    return out


def reply_line(commands: int | None, hidden: int | None) -> str:
    """What ``hook post --status`` prints for the shell: ``status <commands> <values hidden, or ->``."""
    return f"status {int(commands or 0)} {'-' if hidden is None else int(hidden)}"
