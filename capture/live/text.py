"""Turning raw asciicast output into readable text with per-character times."""

from __future__ import annotations

import re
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


def _norm(text: str) -> str:
    return "".join(text.split())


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
        self.resize_unanswered = False  # a resize no screen has followed yet
        self.screen: list[str] = []  # lines drawn since the screen was last cleared, kept or not
        # while a resize repaint is drawn: the lines of the screens it replaces (every screen since
        # the resizes began, so shrink-then-grow doesn't record rows again), whitespace removed
        self.before: set[str] = set()
        self.repaint_until = float("-inf")

    def resize(self, t: float) -> None:
        self.last_resize = t
        self.drawn_since_resize = False
        self.resize_unanswered = True

    def output(self, t: float) -> None:
        """An output event. On the alternate screen, the first output right after a resize is
        the program's answer to it even when it doesn't clear first: less on a taller window
        prints "...skipping..." and the page again from where the cursor is."""
        if (self.alt and self.resize_unanswered and not self.drawn_since_resize
                and t - self.last_resize <= RESIZE_REDRAW_S):
            self.new_screen(t, cleared=True)

    def _drop_line_if_repainted(self, t: float) -> bool:
        line = "".join(self.out[self.line_start :])
        self.screen.append(line)
        if line:
            t = self.times[self.line_start]  # the line belongs to the repaint if it was drawn by it
        if t <= self.repaint_until and _norm(line) and _norm(line) in self.before:
            del self.out[self.line_start :]
            del self.times[self.line_start :]
            return True
        return False

    def text(self, data: str, t: float) -> None:
        out, times = self.out, self.times
        for ch in data:
            if self.pending_cr and ch != "\n":
                del out[self.line_start :]
                del times[self.line_start :]
            self.pending_cr = False
            if ch == "\r":
                self.pending_cr = True
            elif ch == "\n":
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
        new command's, and its output is new even when it repeats the old screen."""
        if cleared and len(self.out) > self.line_start:
            self.pending_cr = False
            self.text("\n", t)
        if cleared and t - self.last_resize <= RESIZE_REDRAW_S and not self.drawn_since_resize:
            old = {n for n in map(_norm, self.screen) if n}
            # a repaint inside the window of the one before (dragging, shrink then grow) adds to it
            self.before = self.before | old if t <= self.repaint_until else old
            if self.before:
                self.repaint_until = t + RESIZE_REDRAW_S
        else:
            self.before, self.repaint_until = set(), float("-inf")
        self.screen = []
        self.resize_unanswered = False

    def end(self) -> None:
        if len(self.out) > self.line_start and self.times:
            self._drop_line_if_repainted(self.times[-1])


def render(events: Sequence[Sequence[Any]], code: str = "o") -> tuple[str, list[float]]:
    """A light terminal: drop escape sequences, apply backspace and carriage
    return (overwrite back to the start of the line). Returns (text, times)
    where times[i] is the time of the event that produced text[i].

    A cleared screen starts a new line. When a program repaints its whole
    screen because the terminal was resized (less, vim, man and git's pager
    do on SIGWINCH), the repaint is not new output: its lines that the screen
    already showed are left out, so a resize doesn't record the page again
    (KAN-147). Lines a bigger window shows for the first time are kept."""
    term = _Terminal()
    for ev in events:
        if len(ev) < 3 or not isinstance(ev[2], str):
            continue
        t = float(ev[0])
        if ev[1] == "r":
            term.resize(t)
            continue
        if ev[1] != code:
            continue
        data, pos = ev[2], 0
        term.output(t)
        for m in _ESC.finditer(data):
            term.text(data[pos : m.start()], t)
            pos = m.end()
            if _REPAINT.match(data, m.start()):
                term.new_screen(t, cleared=True)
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


def output_between(events: Sequence[Sequence[Any]], t0: float, t1: float | None) -> tuple[str, bool]:
    """Output printed after t0 and up to t1 (absolute times), rendered and trimmed."""
    window = [ev for ev in events if len(ev) >= 3 and ev[0] > t0 and (t1 is None or ev[0] <= t1)]
    text, _ = render(window)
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
