"""Turning raw asciicast output into readable text with per-character times."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Sequence

_ESC = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)?|[@-Z\\-_]|.)", re.S)

OUTPUT_HEAD = 1000
OUTPUT_TAIL = 3000


# A full repaint starts with one of these: clear screen (ED 2 / 3), home + clear to end, or a terminal reset.
_REPAINT = re.compile(r"\x1b\[[23]J|\x1b\[(?:1?;?1?)?H\x1b\[0?J|\x1bc")
# Entering or leaving the alternate screen (vim, less, htop): xterm 1049, 1047 and the old 47.
_ALT = re.compile(r"\x1b\[\?(?:1049|1047|47)[hl]")
# A repaint this soon after a resize (asciicast "r") is the program answering SIGWINCH,
# and it is drawn in one burst: output later than this after it started is new.
RESIZE_REDRAW_S = 1.0
# On the main screen a repaint is drawn in the same burst as its clear (git's pager, less -X): text
# drawn later than this after it is new (the shell's prompt and the next command after Ctrl-L).
MAIN_REPAINT_S = 0.1
# Absolute cursor moves (CUP / HVP): full-screen programs place rows with these instead of newlines.
_CUP = re.compile(r"\x1b\[(\d*)(?:;(\d*))?[Hf]")
_MAIN_KEEP = 500  # main-screen lines kept for comparison: more than any window is tall
# Bracketed paste turned on: bash from 5.1 and zsh print this with every prompt (bash before it, zsh after),
# and the line editor of some other programs (a Python REPL) does too.
PASTE_ON = "\x1b[?2004h"


def _norm(text: str) -> str:
    return "".join(text.split())


def _drawn_lines(data: str) -> Counter[str]:
    """The whole lines an output event draws (escapes dropped, whitespace removed), counted."""
    return Counter(n for seg in _ESC.sub("", data).split("\n") if (n := _norm(seg.rstrip("\r").split("\r")[-1])))


class _Terminal:
    """The state of :func:`render`: the text so far and the screen being drawn."""

    def __init__(self) -> None:
        self.out: list[str] = []
        self.times: list[float] = []
        self.line_start = 0
        self.pending_cr = False
        self.last_resize = float("-inf")
        self.drawn_since_resize = False  # text drawn after the last resize that no repaint drew
        self.alt = False  # on the alternate screen (less, vim, man)
        self.rows: int | None = None  # window height, when known (the header, then each resize)
        self.row: int | None = None  # alternate screen: the cursor's row, when known
        # main screen: the lines visible when the last resize came (the rows above the cursor's)
        self.visible: list[str] = []
        self.resize_unanswered = False  # a resize no screen has followed yet
        # lines drawn since the screen was last cleared, kept or not (the main screen: the last _MAIN_KEEP)
        self.screen: list[str] = []
        # while a resize repaint is drawn: the lines of the screens it replaces (every screen since
        # the resizes began, so shrink-then-grow doesn't record rows again), whitespace removed,
        # counted: each old line hides one repainted line, so new rows that repeat it are kept
        self.before: Counter[str] = Counter()
        self.repaint_until = float("-inf")

    def resize(self, t: float, size: dict | None = None) -> None:
        if not self.alt and self.rows:
            # what the window showed: every row above the cursor's (the screen is full when a pager runs)
            self.visible = self.screen[-(self.rows - 1):] if self.rows > 1 else []
        elif not self.alt:
            self.visible = []
        if size:
            self.rows = size["rows"]
        self.last_resize = t
        self.drawn_since_resize = False
        self.resize_unanswered = True

    def _shown(self) -> list[str]:
        """The lines the screen showed, which a repaint draws again."""
        return self.screen if self.alt else self.visible

    def move(self, row: int, col: int, t: float) -> None:
        """An absolute cursor move on the alternate screen. Moving to another row ends the line,
        as a newline would; moving to column 1 of the same row is a carriage return. vim and
        htop draw rows this way, so without it their rows run together into one line."""
        if self.row is not None and row == self.row:
            if col <= 1 and len(self.out) > self.line_start:
                self.pending_cr = True
            return
        if len(self.out) > self.line_start:
            self.pending_cr = False
            self.text("\n", t)
        self.row = row

    def output(self, t: float, data: str) -> None:
        """An output event. On the alternate screen, the first output right after a resize is
        the program's answer to it even when it doesn't clear first, if it draws every line the
        screen showed again: less on a taller window prints "...skipping..." and the page again
        from where the cursor is. Output that doesn't (a new row) is new. Each line is checked
        once, not counted: the screen list holds a line twice when less scrolls back (k draws
        the top row again), and the repaint draws it once."""
        shown = {n for n in map(_norm, self._shown()) if n}
        if (self.resize_unanswered and not self.drawn_since_resize and shown
                and t - self.last_resize <= RESIZE_REDRAW_S and shown <= set(_drawn_lines(data))):
            self.new_screen(t, cleared=True)

    def _drop_line_if_repainted(self, t: float) -> bool:
        line = "".join(self.out[self.line_start :])
        self.screen.append(line)
        if not self.alt and len(self.screen) > _MAIN_KEEP:
            del self.screen[: len(self.screen) - _MAIN_KEEP]
        if line:
            # the line belongs to the repaint if the repaint drew it: on the main screen all of it
            # (the shell's prompt drawn by Ctrl-L, then a command typed later, is a new line)
            t = self.times[self.line_start] if self.alt else self.times[-1]
        if t <= self.repaint_until and self.before[_norm(line)] > 0 and _norm(line):
            self.before[_norm(line)] -= 1
            del self.out[self.line_start :]
            del self.times[self.line_start :]
            return True
        return False

    def text(self, data: str, t: float) -> None:
        out, times = self.out, self.times
        for ch in data:
            if self.pending_cr and ch not in "\r\n":  # "\r\r\n" (zsh after Enter) still ends the line
                del out[self.line_start :]
                del times[self.line_start :]
            self.pending_cr = False
            if ch == "\r":
                self.pending_cr = True
            elif ch == "\n":
                if self.row is not None:
                    self.row += 1
                if not self._drop_line_if_repainted(t):
                    out.append("\n")
                    times.append(t)
                    self.line_start = len(out)
            elif ch in "\x08\x7f":
                if len(out) > self.line_start:
                    out.pop()
                    times.pop()
            elif ch == "\t" or ch >= " ":
                out.append(ch)
                times.append(t)
                if t > self.repaint_until and not ch.isspace():
                    self.drawn_since_resize = True

    def new_screen(self, t: float, cleared: bool) -> None:
        """A new screen: cleared (the line it interrupts ends, and a repaint that answers a
        resize leaves out what the cleared screens already showed) or the alternate screen
        entered or left (a different screen: nothing on it was drawn by a repaint).

        A clear is a repaint only when it comes soon after a resize and nothing was drawn in
        between: text typed or printed after the resize (`clear; make`) means the clear is a
        new command's, and its output is new even when it repeats the old screen. Only the
        alternate screen and a pager on the main screen repaint (git runs less with -X, which keeps it
        off the alternate screen). On the main screen the old lines are the rows the window showed,
        and the repaint is only what is drawn with the clear (MAIN_REPAINT_S): after Ctrl-L the
        shell's prompt and the next command are new."""
        if len(self.out) > self.line_start:  # a different screen: the line it interrupts ends there
            self.pending_cr = False
            self.text("\n", t)
        if cleared and t - self.last_resize <= RESIZE_REDRAW_S and not self.drawn_since_resize:
            old = Counter(n for n in map(_norm, self._shown()) if n)
            # a repaint inside the window of the one before (dragging, shrink then grow) adds to it
            self.before = self.before | old if t <= self.repaint_until else old
            if self.before:
                self.repaint_until = t + (RESIZE_REDRAW_S if self.alt else MAIN_REPAINT_S)
        else:
            self.before, self.repaint_until = Counter(), float("-inf")
        self.screen = []
        self.visible = []
        self.row = 1 if cleared else None
        self.resize_unanswered = False

    def end(self) -> None:
        if len(self.out) > self.line_start and self.times:
            self._drop_line_if_repainted(self.times[-1])


def render(events: Sequence[Sequence[Any]], code: str = "o", rows: int | None = None,
           prompts: list[str] | None = None) -> tuple[str, list[float]]:
    """A light terminal: drop escape sequences, apply backspace and carriage
    return (overwrite back to the start of the line). Returns (text, times)
    where times[i] is the time of the event that produced text[i].

    A cleared screen starts a new line. When a program repaints its whole
    screen on the alternate screen because the terminal was resized (less,
    vim and man do on SIGWINCH), the repaint is not new output: its lines that the screen
    already showed are left out, so a resize doesn't record the page again
    (KAN-147). Lines a bigger window shows for the first time are kept. The
    same holds for a pager on the main screen (git's default pager, less -X),
    when the window height is known: ``rows`` at the start, then each resize.
    On the alternate screen an absolute cursor move to another row ends the
    line, so rows vim places one by one are separate lines.

    ``prompts``, when given, collects the prompts a shell marked: after output that turns bracketed
    paste on, the text of the cursor's line when the next key is typed (``i`` events) is a prompt,
    whatever its shape. Nothing is collected from a recording without input or without that mark."""
    term = _Terminal()
    term.rows = rows
    armed = False  # bracketed paste was turned on and no key has been typed since
    for ev in events:
        if len(ev) < 3 or not isinstance(ev[2], str):
            continue
        t = float(ev[0])
        if ev[1] == "r":
            term.resize(t, parse_resize(ev[2]))
            continue
        if ev[1] == "i" and armed and prompts is not None:
            armed = False
            line = "" if term.pending_cr else "".join(term.out[term.line_start:])
            if line.strip() and line not in prompts:
                prompts.append(line)
        if ev[1] != code:
            continue
        data, pos = ev[2], 0
        if PASTE_ON in data:
            armed = True
        term.output(t, data)
        for m in _ESC.finditer(data):
            term.text(data[pos : m.start()], t)
            pos = m.end()
            if _REPAINT.match(data, m.start()):
                term.new_screen(t, cleared=True)
            elif term.alt and (cup := _CUP.fullmatch(m.group())):
                term.move(int(cup.group(1) or 1), int(cup.group(2) or 1), t)
            elif _ALT.fullmatch(m.group()):
                term.new_screen(t, cleared=False)
                term.alt = m.group().endswith("h")
        term.text(data[pos:], t)
    term.end()
    return "".join(term.out), term.times


def trim_output(text: str) -> tuple[str, bool]:
    text = text.strip("\n")
    if len(text) <= OUTPUT_HEAD + OUTPUT_TAIL:
        return text, False
    cut = len(text) - OUTPUT_HEAD - OUTPUT_TAIL
    return f"{text[:OUTPUT_HEAD]}\n[... {cut} characters trimmed ...]\n{text[-OUTPUT_TAIL:]}", True


def output_between(events: Sequence[Sequence[Any]], t0: float, t1: float | None,
                   rows: int | None = None) -> tuple[str, bool]:
    """Output printed after t0 and up to t1 (absolute times), rendered and trimmed. ``rows`` is
    the window height when the recording started; a resize before t0 overrides it."""
    for ev in events:
        if len(ev) >= 3 and ev[1] == "r" and ev[0] <= t0 and (size := parse_resize(ev[2])):
            rows = size["rows"]
    window = [ev for ev in events if len(ev) >= 3 and ev[0] > t0 and (t1 is None or ev[0] <= t1)]
    text, _ = render(window, rows=rows)
    return trim_output(text)


def absolute_times(header: dict, events: list[list[Any]]) -> list[list[Any]]:
    """asciicast v3 stores intervals; v2 stores absolute times. Return absolute."""
    if header.get("version") != 3:
        return [list(ev) for ev in events]
    t = 0.0
    out = []
    for ev in events:
        t += float(ev[0])
        out.append([round(t, 6), *ev[1:]])
    return out


def term_size(header: dict) -> dict[str, int] | None:
    term = header.get("term")
    if isinstance(term, dict) and isinstance(term.get("cols"), int) and isinstance(term.get("rows"), int):
        return {"cols": term["cols"], "rows": term["rows"]}
    if isinstance(header.get("width"), int) and isinstance(header.get("height"), int):
        return {"cols": header["width"], "rows": header["height"]}
    return None


def parse_resize(data: Any) -> dict[str, int] | None:
    m = re.fullmatch(r"\s*(\d+)\s*x\s*(\d+)\s*", data) if isinstance(data, str) else None
    if not m or int(m.group(1)) <= 0 or int(m.group(2)) <= 0:
        return None
    return {"cols": int(m.group(1)), "rows": int(m.group(2))}
