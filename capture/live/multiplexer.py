"""Commands typed in a shell that runs on the alternate screen: inside ``screen`` or ``tmux`` (KAN-159).

A terminal multiplexer runs the shell on the alternate screen and keeps the real terminal up to date the
cheapest way it can: it moves the cursor over text that is already right (``CSI n C``), to absolute
positions (``CSI row;col H``), inserts and deletes characters in the middle of a row (``CSI n @``,
``CSI n P``), scrolls a region and redraws a recalled history line in pieces. The importer reads
commands off its light renderer (``text.render``) of the scrubbed output, a stream of lines, which is
right for a plain shell but not for this:

* a line edited or recalled at the prompt comes out cut short: on one of the mentors' recordings made
  inside ``screen``, 15 of its 51 commands read differently on the screen than in the stream;
* on the alternate screen the scrubber keeps one placeholder per value, where the value was last seen
  whole, and removes its other draws (``capture.scrubbing.screen``), so most prompts read ``@:~# `` and
  are not recognised: read that way, a made-up session in tmux 3.5a gave 3 of its 8 commands (6 with
  this module; the other 2 were typed while no prompt was on screen).

So inside a stretch of the alternate screen, a command is found the way live capture finds one: every
Enter typed there (``importer.typed_lines``) whose screen row starts with a shell prompt is a command.
Its output is the rows the screen showed between its line and the next command line, rows that
scrolled away included. The screen is rendered with pyte (a capture dependency) from the **raw**
recording, in memory, and every line and output read is scrubbed at once with the session's own
scrubber (the same placeholder map that scrubbed the recording, so a value hidden anywhere in it is
hidden here too, under the same placeholder): the way live capture treats the command lines its shell
hooks report. Rendering the scrubbed recording instead puts every cursor move after a placeholder in
the wrong column (``<USER_1>`` is wider than the name it replaced).

Nothing is read when the scrubber had to blank a full-screen segment (``<SCREEN_n>``): its cells couldn't
be trusted, so neither could a line read there. Nothing changes for a recording that shows no prompt on
the alternate screen (a plain shell, vim or less opened from it) or that has no input recorded. A
command the importer found that no screen line answers (readline's reverse search shows its own line,
not the prompt) is kept as the importer read it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from .text import parse_resize, trim_output

try:  # optional, as for the scrubber's full-screen pass: without it the importer's commands stay
    import pyte
except ImportError:  # pragma: no cover - pyte is in capture/requirements.txt
    pyte = None

_ALT = re.compile(r"\x1b\[\?(?:1049|1047|47)([hl])")
# screen's window-name string (ESC k name ESC \): pyte doesn't know it and would draw the name as text
_SCREEN_NAME = re.compile(r"\x1bk[^\x1b]*(?:\x1b\\)?")
_BREAK = re.compile(r"[\r\n]")
ECHO_SLACK = 0.05  # as in the importer: an echo can be logged a moment before its keystroke
ANSWER_WAIT = 0.5  # an Enter with no line break after it this long: read the screen as it is
SAME_COMMAND_S = 0.5  # an importer command this close to a screen line is that line
MAX_WRAPPED_ROWS = 20  # rows a long command may wrap over


@dataclass
class Line:
    """What the screen showed at an Enter: the text after the prompt, the prompt's directory, the time it
    was read, and (once the next command line or the end of the alternate screen is reached) the rows
    shown after it. All raw: scrub before keeping."""

    command: str
    cwd: str | None
    t: float
    output: str = ""


def alternate_screen_spans(events: Sequence[Sequence[Any]]) -> list[tuple[float, float]]:
    """(from, to) times the output was on the alternate screen; ``to`` is infinite if it never left."""
    spans, on = [], None
    for ev in events:
        if len(ev) < 3 or ev[1] != "o" or not isinstance(ev[2], str):
            continue
        for m in _ALT.finditer(ev[2]):
            if m.group(1) == "h" and on is None:
                on = float(ev[0])
            elif m.group(1) == "l" and on is not None:
                spans.append((on, float(ev[0])))
                on = None
    if on is not None:
        spans.append((on, float("inf")))
    return spans


if pyte is not None:

    class _Screen(pyte.Screen):
        """A pyte screen that keeps the text of every row scrolled off the top of the scroll region, so a
        row has one number for good: ``len(gone) + y`` while it is on screen at row y."""

        def __init__(self, columns: int, lines: int) -> None:
            super().__init__(columns, lines)
            self.gone: list[str] = []

        def index(self) -> None:
            top, bottom = self.margins or (0, self.lines - 1)
            if self.cursor.y == bottom:
                row = self.buffer[top]
                self.gone.append("".join(row[x].data for x in range(self.columns)).rstrip())
            super().index()

        def row(self, n: int) -> str:
            """The text of row number ``n`` (see the class docstring)."""
            if n < len(self.gone):
                return self.gone[n]
            y = n - len(self.gone)
            return self.display[y].rstrip() if 0 <= y < self.lines else ""


def _line_at_cursor(screen, match: Callable[[str], Any]) -> tuple[str, str | None, int] | None:
    """(command, directory, row the prompt starts on) at the prompt the cursor is on: the cursor's row
    joined with the full rows above it, read from the nearest one that starts with a prompt. None when no
    prompt is found."""
    display = screen.display  # every row, padded to the width
    y = min(screen.cursor.y, len(display) - 1)
    rows = [display[y]]
    for top in range(y, max(y - MAX_WRAPPED_ROWS, -1), -1):
        if top < y:
            above = display[top]
            if len(above.rstrip()) != screen.columns:  # not full: the line didn't wrap from it
                return None
            rows.insert(0, above)
        line = "".join(rows).rstrip() + " "  # a prompt ends in a space; an empty line was cut there
        m = match(line)
        if m is not None:
            cwd = m.groupdict().get("cwd")
            return line[m.end("p"):].strip(), cwd.strip() if cwd else None, top
    return None


def lines_at_enter(events: Sequence[Sequence[Any]], enters: Sequence[float], match: Callable[[str], Any],
                   initial_term: dict | None) -> dict[float, Line | None]:
    """{Enter time: what the screen showed at that Enter} for each time in ``enters``; None where the
    cursor's row was not a shell prompt (a password prompt, a program's own input).

    The screen is read when the output that answers the Enter starts: at its first line break (the
    shell echoes Enter as ``\\r\\n``), or at the next keystroke, or ``ANSWER_WAIT`` on if neither came.
    A line's output is filled in at the next prompt line, or when the alternate screen is left. Given raw
    events, everything returned is raw: scrub it before it goes anywhere."""
    size = initial_term or {}
    screen = _Screen(max(int(size.get("cols") or 80), 1), max(int(size.get("rows") or 24), 1))
    stream = pyte.Stream(screen)
    pending = sorted(set(enters))  # pasted lines share one time: the screen is read once for them
    out: dict[float, Line | None] = {}
    k = 0
    drawn = True  # output since the last read: a screen nothing was drawn on since (screen's C-a s
    # stops output) still shows the line before, which is not what this Enter ran
    last: tuple[Line, int] | None = None  # the open line and the number of its last row

    def close(upto: int | None = None) -> None:
        """Fill the open line's output with the rows after it, up to row number ``upto`` (not included);
        by default up to the cursor's row, and that row too unless it is the next prompt."""
        nonlocal last
        if last is not None:
            line, bottom = last
            if upto is None:
                here = len(screen.gone) + screen.cursor.y
                upto = here if match(screen.display[screen.cursor.y].rstrip() + " ") else here + 1
            line.output = "\n".join(screen.row(n) for n in range(bottom + 1, upto))
        last = None

    def read(t: float) -> None:
        nonlocal k, drawn, last
        found = _line_at_cursor(screen, match) if drawn else None
        line = None
        if found:
            line = Line(found[0], found[1], max(t, pending[k]))
            close(len(screen.gone) + found[2])
            last = (line, len(screen.gone) + screen.cursor.y)
        out[pending[k]] = line
        k += 1
        drawn = False

    for ev in events:
        if len(ev) < 3 or not isinstance(ev[2], str):
            continue
        t, code, data = float(ev[0]), ev[1], ev[2]
        while k < len(pending) and t > pending[k] + ANSWER_WAIT:
            read(pending[k])
        if code == "r":
            if new := parse_resize(data):
                screen.resize(new["rows"], new["cols"])
        elif code == "i":
            if k < len(pending) and t > pending[k] + ECHO_SLACK:
                read(pending[k])  # the next keystroke came before any answer
        elif code == "o":
            if k < len(pending) and t >= pending[k] and (cut := _BREAK.search(data)) is not None:
                stream.feed(_SCREEN_NAME.sub("", data[: cut.start()]))
                drawn = drawn or cut.start() > 0
                read(t)
                data = data[cut.start():]
            if last is not None and (off := next((m for m in _ALT.finditer(data) if m.group(1) == "l"), None)):
                # leaving the alternate screen: the last command's output is what it showed until then
                stream.feed(_SCREEN_NAME.sub("", data[: off.start()]))
                close()
                data = data[off.start():]
            stream.feed(_SCREEN_NAME.sub("", data))
            drawn = drawn or bool(data)
    while k < len(pending):
        read(pending[k])
    close()
    return out


# Programs that take the alternate screen for themselves: a stretch one of them opened is the program's,
# not a shell's, so a line in it that starts like a prompt (`$ make` in a README in vim) is not a command.
# The importer's own command just before the stretch says which program opened it.
NOT_A_SHELL = frozenset({"vi", "vim", "nvim", "view", "vimdiff", "emacs", "nano", "pico", "micro", "joe", "less", "more",
                         "most", "man", "info", "top", "htop", "btop", "atop", "watch", "mc", "ranger", "tig", "lazygit",
                         "git", "journalctl", "systemctl", "mutt", "lynx", "w3m", "nmtui", "alsamixer", "iftop"})


def _opener(commands: Sequence[dict], at: float) -> str | None:
    """The program of the last command started before ``at`` (past sudo), if any."""
    before = [c for c in commands if c.get("type") == "command" and c["t"] <= at]
    words = (before[-1].get("command") or "").split() if before else []
    while words and words[0] in ("sudo", "doas", "env", "nohup", "time"):
        words = words[1:]
    return words[0].rsplit("/", 1)[-1] if words else None


def commands_on_screen(raw_events: Sequence[Sequence[Any]], typed: Sequence[tuple[float, str | None, float]] | None,
                       match: Callable[[str], Any], initial_term: dict | None,
                       scrub: Callable[[str], str], stream_commands: Sequence[dict] = ()) -> list[dict]:
    """Command events (without ids) for every Enter typed on the alternate screen at a shell prompt, read
    off the raw screen and scrubbed with ``scrub`` (see the module docstring). ``typed`` is
    ``importer.typed_lines`` of the scrubbed recording (only its times are used); ``match`` finds a
    prompt at the start of a line, as the importer does. ``stream_commands`` are the commands the importer
    read from the stream: a stretch opened by an editor, pager or monitor among them (NOT_A_SHELL) is
    left alone."""
    if pyte is None or not typed:
        return []
    spans = [(a, b) for a, b in alternate_screen_spans(raw_events) if _opener(stream_commands, a) not in NOT_A_SHELL]
    firsts: dict[float, float] = {}  # Enter time -> first keystroke of its line
    for t, _, first in typed:
        if any(a < t < b for a, b in spans):
            firsts.setdefault(t, first)
    inside = sorted(firsts.items())
    if not inside:
        return []
    seen = lines_at_enter(raw_events, [t for t, _ in inside], match, initial_term)
    at_prompt = [(t, first, seen[t]) for t, first in inside if seen.get(t) is not None]
    sizes = [(0.0, initial_term)] + [(float(ev[0]), s) for ev in raw_events
                                     if len(ev) >= 3 and ev[1] == "r" and (s := parse_resize(ev[2]))]
    end_time = float(raw_events[-1][0]) if raw_events else 0.0
    out = []
    for k, (t_enter, _, line) in enumerate(at_prompt):
        if not line.command:
            continue  # Enter on an empty prompt: nothing ran
        # it ran until the next command line was started (its first keystroke) or the screen was left
        span_end = next(b for a, b in spans if a < t_enter < b)
        nxt = at_prompt[k + 1][1] if k + 1 < len(at_prompt) else None
        t_end = max(min(x for x in (nxt, span_end, end_time) if x is not None), line.t)
        output, truncated = trim_output(scrub(line.output)) if line.output.strip() else ("", False)
        out.append({
            "type": "command",
            "t": round(line.t, 6),
            "t_end": round(t_end, 6),
            "duration": round(t_end - line.t, 6),
            "command": scrub(line.command),
            "cwd": scrub(line.cwd) if line.cwd else None,
            "exit_code": None,
            "output": output,
            "output_truncated": truncated,
            "term": next((s for st, s in reversed(sizes) if st <= line.t), initial_term),
        })
    return out


def merge(events: list[dict], on_screen: list[dict]) -> list[dict]:
    """The importer's events with each command that a screen line answers replaced by that line's command.
    Commands are numbered again in time order. Unchanged when ``on_screen`` is empty."""
    if not on_screen:
        return events
    times = [c["t"] for c in on_screen]
    kept = [e for e in events
            if not (e["type"] == "command" and any(abs(e["t"] - t) <= SAME_COMMAND_S for t in times))]
    merged = sorted(kept + [dict(c) for c in on_screen], key=lambda e: (e["t"], e["type"] != "resize"))
    n = 0
    for e in merged:
        if e["type"] == "command":
            n += 1
            e["id"] = f"c{n}"
    return merged
