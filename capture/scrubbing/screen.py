"""Find secrets that full-screen programs draw in pieces (KAN-146).

vim, less and htop switch to the alternate screen and draw with cursor
moves, so a secret on screen may never sit in the output as one string:
``ESC[5;10Hghp_ab`` ... ``ESC[5;16Hcd12`` shows one token but the regex
rules see two short pieces. Here each alternate-screen segment of the
output is rendered with a terminal emulator (pyte), every screen cell
remembers the raw output offset that drew it, and the rendered screen is
scanned with the usual detectors at each event boundary. A finding is
mapped back to the raw offsets of its cells.

The result is a list of :class:`Cover` objects: raw output ranges to remove,
with the placeholder to put at the start of each. Cells shifted by insert or
delete-character codes (readline and ``screen`` editing a line in the middle)
carry their raw offsets with them (KAN-159). When a finding can't be mapped
back exactly (a cell erased under it or never drawn, or pyte isn't
installed), the whole segment's text is blanked and replaced with one
``<SCREEN_n>``: losing a vim screen is better than leaking a key. A shell
session run inside ``screen`` or ``tmux`` is one long segment, so the
fallback costs the whole session there: it is kept for what can't be mapped.

Text outside the alternate screen is not touched here: the normal path
already scans it.

Resizes (asciicast ``r`` events) are applied to the emulator at the point in
the output where they happened. Without that, a program redrawn for a wider
window would be rendered at the old width: anything drawn past the old right
edge piles up in the last column and a secret drawn there is never seen.
"""

from __future__ import annotations

import re
import threading
from bisect import bisect_right
from collections import defaultdict
from functools import lru_cache
from itertools import accumulate
from dataclasses import dataclass, field

from . import progress
from .core import scrubbed_already as _already_scrubbed
from .detect import Finding, LineMemo, detect_all, detect_lines

SCREEN = "SCREEN"

# Enter/leave the alternate screen: xterm 1049 (with cursor save), 1047, and the old 47.
_ALT_ON = re.compile(r"\x1b\[\?(?:1049|1047|47)h")
_ALT_OFF = re.compile(r"\x1b\[\?(?:1049|1047|47)l")
_ONLY_PLACEHOLDERS = re.compile(r"\s*(?:<[A-Z]+(?:_[A-Z]+)*_\d+>[\s:@/.,;'\"]*)+")
_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)?|[@-Z\\-_]|.)")
# Earlier raw offsets kept per screen cell (to remove a secret's earlier draws).
_HISTORY = 16
# Texts whose findings are remembered while one segment is scanned (wrapped rows, single rows), at most.
_MEMO_MAX = 50_000
# Overdrawn earlier text is removed where it shares this many characters in a row with the secret.
_SHARED_RUN = 4
# A row that fills the last column may continue on the next row behind a blank
# number gutter (vim :set number) or a showbreak marker ("> ", "↪ ").
_GUTTER = re.compile(r" {1,12}(?=\S)")
_GUTTER_HEAD = re.compile(r" *\d* ")
_CONTINUATION = re.compile(r"[^\s:;,|'\"()\[\]{}<>]+")
_SHOWBREAK = re.compile(r"[^\w\s]{1,3} (?=\S)")


def _norm(value: str) -> str:
    return "".join(value.split())


try:  # optional at import time, so capture still loads without it (see fallback)
    import pyte

    HAVE_PYTE = True
except ImportError:  # pragma: no cover - exercised by test with a monkeypatch
    pyte = None
    HAVE_PYTE = False


@dataclass
class Cover:
    """Raw positions to remove, and placeholders (kind, value) to put at ``anchor``."""

    positions: list[int]
    anchor: int
    kind: str
    value: str
    priority: int = 5


@dataclass
class ScreenScan:
    findings: list[Finding] = field(default_factory=list)  # (value, kind) pairs to learn; offsets unused
    covers: list[Cover] = field(default_factory=list)


def alt_screen_segments(raw: str) -> list[tuple[int, int]]:
    """(start, end) of each alternate-screen segment in the output stream."""
    out = []
    pos = 0
    while True:
        on = _ALT_ON.search(raw, pos)
        if not on:
            return out
        off = _ALT_OFF.search(raw, on.end())
        end = off.start() if off else len(raw)
        out.append((on.end(), end))
        pos = off.end() if off else len(raw)


if HAVE_PYTE:

    class _Line(pyte.screens.StaticDefaultDict):
        """A screen row that keeps its text until one of its cells changes (KAN-160).

        pyte marks every row dirty when the screen scrolls, and a terminal multiplexer or a long log
        scrolls on nearly every event, but a row that only moved holds the same cells: its text is
        not built again. Every way pyte changes a row goes through a method below, and each one
        forgets the text."""

        def __init__(self, default) -> None:
            self.text: tuple[int, str] | None = None  # (columns, text) as last built
            super().__init__(default)

        @property
        def default(self):
            return self._default

        @default.setter
        def default(self, value) -> None:
            self._default = value
            self.text = None

        def __setitem__(self, key, value) -> None:
            dict.__setitem__(self, key, value)
            self.text = None

        def __delitem__(self, key) -> None:
            dict.__delitem__(self, key)
            self.text = None

        def pop(self, *args):
            self.text = None
            return dict.pop(self, *args)

        def popitem(self):
            self.text = None
            return dict.popitem(self)

        def clear(self) -> None:
            self.text = None
            dict.clear(self)

        def update(self, *args, **kwargs) -> None:
            self.text = None
            dict.update(self, *args, **kwargs)

        def setdefault(self, key, default=None):
            self.text = None
            return dict.setdefault(self, key, default)

        def __ior__(self, other):
            self.text = None
            return dict.__ior__(self, other)

    class _TrackingScreen(pyte.Screen):
        """A pyte screen whose cells remember the raw offset that drew them."""

        def __init__(self, columns: int, lines: int) -> None:
            super().__init__(columns, lines)
            self.buffer = defaultdict(lambda: _Line(self.default_char))  # rows that keep their text
            self.pos = -1
            # id(line) -> (line, {column: raw offset now shown}, {column: earlier raw offsets})
            self._origin: dict[int, tuple[dict, dict[int, int], dict[int, list[int]]]] = {}

        def _entry(self, line: dict) -> tuple[dict, dict[int, int], dict[int, list[int]]]:
            entry = self._origin.get(id(line))
            if entry is None or entry[0] is not line:
                entry = (line, {}, {})  # holding the line keeps its id from being reused
                self._origin[id(line)] = entry
            return entry

        def origins(self, line: dict) -> dict[int, int]:
            return self._entry(line)[1]

        def select_graphic_rendition(self, *attrs: int, private: bool = False) -> None:
            """``CSI > 4 ; 2 m`` (xterm modifyOtherKeys, which vim 9 sends on start) is not SGR:
            pyte 0.8.2 passes it here as ``private`` and the base method raises. It draws nothing."""
            if not private:
                super().select_graphic_rendition(*attrs)

        def report_device_status(self, *args: int, private: bool = False) -> None:
            """``CSI ? 996 n`` (tmux 3.5 asks the terminal for its colour scheme on start) is a private
            device-status query: pyte passes it as ``private`` and the base method raises, which
            stopped the import of any recording made inside tmux (KAN-159). It draws nothing."""
            if not private:
                super().report_device_status(*args)

        def history(self, line: dict) -> dict[int, list[int]]:
            """Raw offsets that drew a cell before the one it shows now (the last few)."""
            return self._entry(line)[2]

        def draw(self, data: str) -> None:
            pos, entries, draw = self.pos - 1, self._origin, super().draw
            for ch in data:
                pos += 1  # data is one character, or a run of plain text that starts at self.pos
                draw(ch)
                x = self.cursor.x - 1
                if 0 <= x < self.columns:
                    line = self.buffer[self.cursor.y]
                    entry = entries.get(id(line))
                    if entry is None or entry[0] is not line:
                        entry = self._entry(line)
                    origins = entry[1]
                    old = origins.get(x)
                    if old is not None and old != pos:
                        h = entry[2].get(x)
                        if h is None:
                            entry[2][x] = [old]
                        else:
                            if len(h) >= _HISTORY:
                                del h[0]
                            h.append(old)
                    origins[x] = pos

        def insert_characters(self, count: int | None = None) -> None:
            """ICH (``CSI n @``, and insert mode while drawing) shifts the rest of the row right:
            each cell's raw offset moves with its character. readline and screen insert this way
            when a typed line is edited in the middle (KAN-159); without following the shift, every
            cell right of the cursor pointed at the wrong raw character and the whole segment was
            blanked, which for a session run inside ``screen`` is the whole session."""
            n = max(count or 1, 1)
            _, origins, history = self._entry(self.buffer[self.cursor.y])
            for d in (origins, history):
                for x in sorted((x for x in d if x >= self.cursor.x), reverse=True):
                    v = d.pop(x)
                    if x + n < self.columns:  # pushed past the right edge: no longer on screen
                        d[x + n] = v
            super().insert_characters(count)

        def delete_characters(self, count: int | None = None) -> None:
            """DCH (``CSI n P``) removes cells at the cursor and shifts the rest of the row left,
            each cell's raw offset with it. The removed characters are no longer on screen but
            they are in the recording: their offsets join the history of the column they were
            in, where a secret drawn there later still finds them (``overdrawn_earlier``)."""
            n = max(count or 1, 1)
            x0 = self.cursor.x
            _, origins, history = self._entry(self.buffer[self.cursor.y])
            removed = {x: [*history.get(x, ()), *([origins[x]] if x in origins else [])]
                       for x in range(x0, min(x0 + n, self.columns))}
            for d in (origins, history):
                moved = {x - n: d.pop(x) for x in sorted(x for x in d if x >= x0 + n)}
                for x in [x for x in d if x >= x0]:
                    del d[x]
                d.update(moved)
            for x, offs in removed.items():
                if offs:
                    history[x] = [*offs, *history.get(x, ())][-_HISTORY:]
            super().delete_characters(count)

        def reset(self) -> None:
            super().reset()
            self._origin = {}

        def resize(self, lines: int | None = None, columns: int | None = None) -> None:
            super().resize(lines, columns)
            for _, origins, history in self._origin.values():  # cells cut off on the right are gone
                for d in (origins, history):
                    for x in [x for x in d if x >= self.columns]:
                        del d[x]


def _row_text(screen, y: int) -> str:
    """Row y as text, trailing blanks dropped: each column's character, a blank where none was drawn.

    Built from the cells the row holds, not by asking for every column (most are never drawn), and a
    row that has not changed since (a :class:`_Line`) gives back the text it built last time."""
    line = screen.buffer[y]
    columns = screen.columns
    kept = getattr(line, "text", None)
    if kept is not None and kept[0] == columns:
        return kept[1]
    cells = [line.default.data or " "] * columns
    for x, char in dict.items(line):
        if 0 <= x < columns:
            cells[x] = char.data or " "
    text = "".join(cells).rstrip()
    if isinstance(line, _Line):
        line.text = (columns, text)
    return text


def _cell_at(row_starts: list[int], i: int) -> tuple[int, int]:
    """(row, col) of character ``i`` of the joined screen text; (-1, -1) for a row break."""
    y = bisect_right(row_starts, i) - 1
    x = i - row_starts[y]
    return (y, x)


def _blank_segment(raw: str, start: int, end: int) -> Cover:
    """Every printable character of the segment, escape codes kept."""
    positions = []
    pos = start
    for m in _ESCAPE.finditer(raw, start, end):
        positions.extend(i for i in range(pos, m.start()) if raw[i] not in "\r\n")
        pos = m.end()
    positions.extend(i for i in range(pos, end) if raw[i] not in "\r\n")
    anchor = positions[0] if positions else start
    return Cover(positions, anchor, SCREEN, f"alt-screen@{start}")


def scan_alt_screens(
    raw: str,
    bounds: list[tuple[int, int]],
    columns: int = 80,
    lines: int = 24,
    resizes: list[tuple[int, int, int]] | tuple = (),
) -> ScreenScan:
    """Scan every alternate-screen segment of ``raw`` (the joined output stream).

    ``bounds`` are the event boundaries in ``raw``: the screen is scanned after
    each event that changed it, so a secret shown only briefly is still seen.
    ``columns``/``lines`` are the size at the start of the recording and
    ``resizes`` are ``(offset, columns, lines)``: the terminal took that size
    just before ``raw[offset]``.
    """
    result = ScreenScan()
    segments = alt_screen_segments(raw)
    if not segments:
        return result
    ends = {b for _, b in bounds}
    total, done = sum(max(b - a, 0) for a, b in segments), 0  # full-screen characters, for progress.report
    for start, end in segments:
        if start >= end:
            continue
        progress.report("screens", done, total)
        _done_before.value = (done, total)
        done += end - start
        if not HAVE_PYTE:
            result.covers.append(_blank_segment(raw, start, end))
            continue
        rel_ends = tuple(sorted(e - start for e in ends if start < e <= end))
        cols0, lines0 = columns, lines
        for off, c, r in sorted(resizes):
            if off <= start:
                cols0, lines0 = c, r
        inside = tuple((off - start, c, r) for off, c, r in sorted(resizes) if start < off < end)
        covers, found, ok = _scan_segment_cached(raw[start:end], rel_ends, cols0, lines0, inside)
        covers = [Cover([p + start for p in c.positions], c.anchor + start, c.kind, c.value, c.priority) for c in covers]
        if ok:
            result.covers.extend(covers)
            result.findings.extend(found)
        else:
            result.covers.append(_blank_segment(raw, start, end))
            result.findings.extend(found)  # still learned, so contiguous copies elsewhere go too
    progress.report("screens", total, total)
    return result


# (characters of full-screen output done before the segment being scanned, all of them): what
# _scan_segment adds its own share to when it reports progress. Per thread, like progress's callback.
_done_before = threading.local()
_TELL_SHARE = 1 / 200  # of a segment, at least _TELL_MIN_CHARS characters apart
_TELL_MIN_CHARS = 16384


@lru_cache(maxsize=16)
def _scan_segment_cached(segment: str, ends: tuple[int, ...], columns: int, lines: int, resizes: tuple = ()):
    """The live daemon re-scrubs the whole recording each time it grows. A
    finished full-screen segment doesn't change, so it is rendered once.
    In memory only, like the placeholder map."""
    covers, found, ok = _scan_segment(segment, 0, len(segment), set(ends), columns, lines, resizes)
    return tuple(covers), tuple(found), ok


def _scan_segment(raw, start, end, ends, columns, lines, resizes=()):
    screen = _TrackingScreen(max(columns, 1), max(lines, 1))
    stream = pyte.Stream(screen)
    covers: list[Cover] = []
    found: list[Finding] = []  # every finding of every scan: what the fallback learns from
    found_cells: list[frozenset] = []  # the screen cells (row, column) of each finding
    also_learn: list[Finding] = []  # row values cut at the edge when a join is not certain
    seen_screens: set[str] = set()
    # Rows that wrap at the right edge are read joined, and the same joined rows come back screen after
    # screen as the screen scrolls: what the detectors find in a text is the same every time (KAN-160).
    joined_found: dict[str, tuple[Finding, ...]] = {}
    line_memo = LineMemo()
    ok = True
    plain: bytearray | None = None

    def detect_joined(joined: str) -> tuple[Finding, ...]:
        found = joined_found.get(joined)
        if found is None:
            if len(joined_found) >= _MEMO_MAX:
                joined_found.clear()
            found = joined_found[joined] = tuple(detect_all(joined))
        return found

    rows = [""] * screen.lines

    def is_plain(q: int) -> bool:
        """raw[q] is a printable character, not part of an escape code."""
        nonlocal plain
        if plain is None:
            plain = bytearray(b"\x01") * len(raw)
            for m in _ESCAPE.finditer(raw):
                plain[m.start() : m.end()] = bytes(m.end() - m.start())
        return plain[q] == 1 and " " < raw[q] < "\x7f"

    def overdrawn_neighbours(placed: list[tuple[int, int, int]]) -> list[int]:
        """Raw characters written in the same run as a secret's visible cells and
        then drawn over (``Secret42`` at column 21, then ``…=fakeScreen`` up to
        column 22 hides its ``Se``). They are no longer on screen, but they are
        still in the recording, and a re-scrub would see them next to the
        placeholder. Visible text, spaces and escape codes end the run."""
        have = {p for p, _, _ in placed}
        extra = []
        for p, y, x in placed:
            origins = screen.origins(screen.buffer[y])
            for step in (-1, 1):
                q, cx = p + step, x + step
                while (0 <= q < len(raw) and 0 <= cx < screen.columns and q not in have
                       and is_plain(q) and origins.get(cx) != q):
                    extra.append(q)
                    have.add(q)
                    q, cx = q + step, cx + step
        return extra

    def overdrawn_earlier(placed: list[tuple[int, int, int]], value: str) -> list[int]:
        """Raw characters that drew the secret's cells *before* the draw now shown
        (the value drawn before its key, then the whole line redrawn: review
        R6-scrub-9). Such a character is removed when it is the character the
        cell shows now, and its raw run is removed where it shares
        ``_SHARED_RUN`` characters in a row with the value (a piece drawn one
        cell off), so the key and other text drawn in the same run stay."""
        v = _norm(value)
        if len(v) < _SHARED_RUN:
            return []
        have = {p for p, _, _ in placed}
        earlier = set()
        out: set[int] = set()
        for p, y, x in placed:
            for q in screen.history(screen.buffer[y]).get(x, ()):
                if q not in have and is_plain(q):
                    earlier.add(q)
                    if raw[q] == raw[p]:  # the same character drawn there before: a piece of it
                        out.add(q)
        done: set[int] = set()
        for q in sorted(earlier):
            if q in done:
                continue
            a, b = q, q + 1
            while a > 0 and q - a < len(v) and is_plain(a - 1):
                a -= 1
            while b < len(raw) and b - q <= len(v) and is_plain(b):
                b += 1
            done.update(range(a, b))
            run = raw[a:b]
            for i in range(len(run) - _SHARED_RUN + 1):
                if run[i : i + _SHARED_RUN] in v:
                    out.update(range(a + i, a + i + _SHARED_RUN))
        return sorted(out - have)

    def place(f: Finding, text: str, row_starts: list[int], row_of, x_offs=None) -> bool:
        """Map a finding on the rendered text back to the raw offsets that drew
        its cells. False when that can't be done exactly. ``x_offs`` are the
        columns cut from the start of each row (a gutter) before it was joined."""
        placed, cells, mapped = [], set(), True
        for i in range(f.start, f.end):
            ch = text[i]
            if ch == "\n":
                continue  # the row break inside a multi-row finding (a PEM body)
            r, x = _cell_at(row_starts, i)
            y = row_of[r]
            x += x_offs[r] if x_offs else 0
            cells.add((y, x))
            if not mapped:
                continue
            origin = screen.origins(screen.buffer[y]).get(x)
            if origin is None:
                if ch != " ":  # padding never drawn, e.g. between PEM rows, is fine
                    mapped = False
            elif raw[origin] != ch:
                mapped = False  # the cell shows what its raw offset didn't draw (erased over, a charset): unsafe
            else:
                placed.append((origin, y, x))
        found.append(Finding(0, 0, f.kind, f.value, f.priority))
        found_cells.append(frozenset(cells))
        if mapped and placed:
            positions = [p for p, _, _ in placed] + overdrawn_neighbours(placed) + overdrawn_earlier(placed, f.value)
            # the placeholder goes where the value starts on screen now, so a
            # re-render shows it after the key (earlier pieces are only removed)
            covers.append(Cover(sorted(set(positions)), placed[0][0], f.kind, f.value, f.priority))
        return mapped

    def autowrapped(y: int) -> bool:
        """Row y+1 is the terminal's own wrap of row y: drawn by the next raw character."""
        o1 = screen.origins(screen.buffer[y]).get(screen.columns - 1)
        o2 = screen.origins(screen.buffer[y + 1]).get(0)
        return o1 is not None and o2 == o1 + 1

    def scan() -> bool:
        if len(rows) != screen.lines:
            rows[:] = [""] * screen.lines  # resized: every row is dirty
        for y in screen.dirty:
            if 0 <= y < screen.lines:
                rows[y] = _row_text(screen, y)
        text = "\n".join(rows)
        if text in seen_screens:
            return True
        seen_screens.add(text)
        row_starts, pos = [], 0
        for r in rows:
            row_starts.append(pos)
            pos += len(r) + 1
        good = True
        all_rows = range(len(rows))
        at_edge: dict[int, list[Finding]] = {}  # row -> findings that end in its last column
        for f in detect_lines(text, line_memo):  # detect_all(text), with each row's own findings remembered
            if f.value.strip() and not _already_scrubbed(f.value):
                good = place(f, text, row_starts, all_rows) and good
                y, x = _cell_at(row_starts, f.end - 1)
                if x == screen.columns - 1:
                    at_edge.setdefault(y, []).append(f)
        # A value that wraps at the right edge sits on two rows. Rows that fill the
        # last column and run on into the next row are also read joined, without
        # the row break (and without a blank number gutter or showbreak marker at
        # the start of the next row). Only findings across a join are new.
        for group, offs in _wrapped_rows(rows, screen.columns):
            joined = "".join(rows[y][k:] for y, k in zip(group, offs))
            starts = list(accumulate([0] + [len(rows[y]) - k for y, k in zip(group[:-1], offs[:-1])]))
            for f in detect_joined(joined):
                crossed = [g for g in range(1, len(group)) if f.start < starts[g] < f.end]
                if not crossed or not f.value.strip() or _already_scrubbed(f.value):
                    continue
                # The next row may be another line that only happens to follow a full
                # row (less -S, a table: review R6-scrub-10). Unless the terminal
                # wrapped it itself, the part on the next row must look like the rest
                # of a value (no ':' ',' ';' quotes or brackets), and the value as it
                # stands on its own row is learned too, so it is replaced wherever it
                # shows up even if the join was wrong.
                g = crossed[0]
                certain = offs[g] == 0 and autowrapped(group[g - 1])
                if not certain and not _CONTINUATION.fullmatch(joined, starts[g], f.end):
                    continue
                good = place(f, joined, starts, group, offs) and good
                if not certain:
                    head = _norm(joined[f.start : starts[g]])
                    for e in at_edge.get(group[g - 1], ()):
                        if e.kind == f.kind and _norm(e.value) and head.endswith(_norm(e.value)):
                            also_learn.append(Finding(0, 0, e.kind, e.value, e.priority))
        return good

    pending = sorted(resizes)
    stops = sorted({e for e in ends if start < e < end} | {off for off, _, _ in pending if start < off < end} | {end})
    text_run = getattr(type(stream), "_text_pattern", None)
    k = s = 0
    i = start
    # how far this segment has got, for a caller that shows it (counts only; nothing when nobody listens)
    telling = progress.listening()
    before, total = getattr(_done_before, "value", None) or (0, end - start)
    step = max(int((end - start) * _TELL_SHARE), _TELL_MIN_CHARS)
    tell_at = start + step
    while i < end:
        if telling and i >= tell_at:
            progress.report("screens", before + i - start, total)
            tell_at = i + step
        while k < len(pending) and pending[k][0] <= i:
            _, c, r = pending[k]
            screen.resize(max(r, 1), max(c, 1))
            k += 1
        while stops[s] <= i:
            s += 1
        # Plain text is fed a run at a time (pyte draws it in one call, and the
        # screen numbers its characters from screen.pos); anything else one
        # character at a time, so every cell knows the raw offset that drew it.
        j = i + 1
        if text_run is not None and getattr(stream, "_taking_plain_text", False):
            m = text_run.match(raw, i, stops[s])
            if m:
                j = m.end()
        screen.pos = i
        stream.feed(raw[i:j])
        i = j
        if i in ends or i == end:
            if screen.dirty:
                ok = scan() and ok
                screen.dirty.clear()
    if not ok:
        # the segment is blanked; learn one value per secret, as the mapped path
        # does, not every prefix seen while it was typed
        return [], _learnable(found, found_cells), False
    if telling:
        # on screens full of addresses and host names this takes longer than the check above (KAN-160 review)
        progress.report("merging", len(covers), None)
    covers = _consolidate(covers)
    # learn only the full values: a prefix seen mid-draw would get its own placeholder
    learned = {(c.kind, c.value): Finding(0, 0, c.kind, c.value, c.priority) for c in covers}
    for f in also_learn:
        learned.setdefault((f.kind, f.value), f)
    return covers, list(learned.values()), True


def _wrapped_rows(rows: list[str], columns: int) -> list[tuple[list[int], list[int]]]:
    """Runs of rows y, y+1, ... where each row but the last fills the last column
    and the next row goes on from its first column, or after a blank number
    gutter as wide as the one on the row above, or after a showbreak marker.
    Returns (rows, columns cut from the start of each row) pairs."""

    def cont(y: int) -> int | None:
        if len(rows[y]) != columns:
            return None
        nxt = rows[y + 1]
        if m := _SHOWBREAK.match(nxt):
            k = m.end()
        elif nxt[:1] not in ("", " "):
            k = 0
        elif (m := _GUTTER.match(nxt)) and _GUTTER_HEAD.fullmatch(rows[y][: m.end()]) and rows[y][m.end() - 1] == " ":
            k = m.end()
        else:
            return None
        return k

    groups, y = [], 0
    while y < len(rows) - 1:
        group, offs = [y], [0]
        while y < len(rows) - 1 and (k := cont(y)) is not None:
            y += 1
            group.append(y)
            offs.append(k)
        if len(group) > 1:
            groups.append((group, offs))
        else:
            y += 1
    return groups


def _same_secret(short: str, long: str) -> bool:
    """``short`` is ``long`` seen earlier: a prefix or other part of it (typed key
    by key), or it with up to two characters still missing (a letter inserted
    later with ICH)."""
    if short in long:
        return True
    if not 0 < len(long) - len(short) <= 2:
        return False
    it = iter(long)
    return all(ch in it for ch in short)


def _learnable(found: list[Finding], cells: list[frozenset]) -> list[Finding]:
    """On the blanking path: one value per secret. Findings of the same kind on
    shared screen cells whose values contain one another (or differ by a
    letter or two inserted later) are one secret seen at several moments
    (typed key by key, a typo fixed); keep its longest value, as
    ``_consolidate`` does. Two different values on the same cells (one secret
    cleared and another drawn there) are both learned (review R6-scrub-11)."""
    merged: list[tuple[set, Finding, set[str]]] = []  # (cells, longest finding, values seen)
    for f, c in sorted(zip(found, cells), key=lambda t: -len(_norm(t[0].value))):
        v = _norm(f.value)
        for big, k, seen in merged:
            if k.kind == f.kind and big & c and (v in seen or any(_same_secret(v, w) for w in seen)):
                big |= c
                seen.add(v)
                break
        else:
            merged.append((set(c), f, {v}))
    out: dict[tuple[str, str], Finding] = {}
    for _, f, _ in merged:
        out.setdefault((f.kind, f.value), f)
    return list(out.values())


def _consolidate(covers: list[Cover]) -> list[Cover]:
    """One cover per secret.

    The screen is scanned after every event, so a secret that is drawn bit by
    bit (a key paged in line by line, a value typed into vim) is found many
    times, each time a little longer. Covers of the same kind that share cells
    are one secret: they are merged, keeping the most complete value. Then a cover
    whose cells all lie inside another (an entropy hit on one line of a
    private key) is dropped. The placeholder goes to the last place the full
    value was seen, which is what a re-render shows."""
    merged: list[tuple[set[int], Cover]] = []
    for c in sorted(covers, key=lambda c: (-len(_norm(c.value)), -c.anchor)):
        cells = set(c.positions)
        for i, (big, k) in enumerate(merged):
            if k.kind == c.kind and big & cells:
                if c.anchor > k.anchor and _norm(c.value) == _norm(k.value):
                    k = Cover(k.positions, c.anchor, k.kind, k.value, k.priority)
                merged[i] = (big | cells, k)
                break
        else:
            merged.append((cells, c))
    kept = []
    for cells, c in merged:
        if any(cells < other for other, _ in merged):
            continue
        kept.append(Cover(sorted(cells), c.anchor, c.kind, c.value, c.priority))
    return kept
