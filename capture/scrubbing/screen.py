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
with the placeholder to put at the start of each. When a finding can't be
mapped back exactly (a cell was shifted by insert/delete-character codes,
never drawn, or pyte isn't installed), the whole segment's text is blanked
and replaced with one ``<SCREEN_n>``: losing a vim screen is better than
leaking a key.

Text outside the alternate screen is not touched here: the normal path
already scans it.

Resizes (asciicast ``r`` events) are applied to the emulator at the point in
the output where they happened. Without that, a program redrawn for a wider
window would be rendered at the old width: anything drawn past the old right
edge piles up in the last column and a secret drawn there is never seen.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from functools import lru_cache
from dataclasses import dataclass, field

from .detect import Finding, detect_all

SCREEN = "SCREEN"

# Enter/leave the alternate screen: xterm 1049 (with cursor save), 1047, and the old 47.
_ALT_ON = re.compile(r"\x1b\[\?(?:1049|1047|47)h")
_ALT_OFF = re.compile(r"\x1b\[\?(?:1049|1047|47)l")
_ONLY_PLACEHOLDERS = re.compile(r"\s*(?:<[A-Z]+(?:_[A-Z]+)*_\d+>[\s:@/.,;'\"]*)+")
_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)?|[@-Z\\-_]|.)")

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

    class _TrackingScreen(pyte.Screen):
        """A pyte screen whose cells remember the raw offset that drew them."""

        def __init__(self, columns: int, lines: int) -> None:
            super().__init__(columns, lines)
            self.pos = -1
            self._origin: dict[int, tuple[dict, dict[int, int]]] = {}

        def origins(self, line: dict) -> dict[int, int]:
            entry = self._origin.get(id(line))
            if entry is None or entry[0] is not line:
                entry = (line, {})  # holding the line keeps its id from being reused
                self._origin[id(line)] = entry
            return entry[1]

        def draw(self, data: str) -> None:
            for ch in data:
                super().draw(ch)
                x = self.cursor.x - 1
                if 0 <= x < self.columns:
                    self.origins(self.buffer[self.cursor.y])[x] = self.pos

        def reset(self) -> None:
            super().reset()
            self._origin = {}

        def resize(self, lines: int | None = None, columns: int | None = None) -> None:
            super().resize(lines, columns)
            for line, origins in self._origin.values():  # cells cut off on the right are gone
                for x in [x for x in origins if x >= self.columns]:
                    del origins[x]


def _row_text(screen, y: int) -> str:
    line = screen.buffer[y]
    return "".join(line[x].data or " " for x in range(screen.columns)).rstrip()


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
    for start, end in segments:
        if start >= end:
            continue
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
    return result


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
    found: list[Finding] = []
    seen_screens: set[str] = set()
    ok = True

    rows = [""] * screen.lines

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
        for f in detect_all(text):
            if not f.value.strip() or _ONLY_PLACEHOLDERS.fullmatch(f.value):
                continue
            positions = []
            for i in range(f.start, f.end):
                ch = text[i]
                if ch == "\n":
                    continue  # the row break inside a multi-row finding (a PEM body)
                y, x = _cell_at(row_starts, i)
                origin = screen.origins(screen.buffer[y]).get(x)
                if origin is None:
                    if ch == " ":
                        continue  # padding never drawn, e.g. between PEM rows
                    return False
                if raw[origin] != ch:
                    return False  # cell moved (insert/delete chars): mapping is unsafe
                positions.append(origin)
            found.append(Finding(0, 0, f.kind, f.value, f.priority))
            if positions:
                covers.append(Cover(sorted(set(positions)), min(positions), f.kind, f.value, f.priority))
        return True

    pending = sorted(resizes)
    k = 0
    for i in range(start, end):
        while k < len(pending) and pending[k][0] <= i:
            _, c, r = pending[k]
            screen.resize(max(r, 1), max(c, 1))
            k += 1
        screen.pos = i
        stream.feed(raw[i])
        if i + 1 in ends or i + 1 == end:
            if screen.dirty:
                ok = scan() and ok
                screen.dirty.clear()
    if not ok:
        return [], found, False
    covers = _consolidate(covers)
    # learn only the full values: a prefix seen mid-draw would get its own placeholder
    return covers, [Finding(0, 0, c.kind, c.value, c.priority) for c in covers], True


def _consolidate(covers: list[Cover]) -> list[Cover]:
    """One cover per secret.

    The screen is scanned after every event, so a secret that is drawn bit by
    bit (a key paged in line by line, a value typed into vim) is found many
    times, each time a little longer. Covers of the same kind that share cells
    are one secret: they are merged, keeping the most complete value. Then a cover
    whose cells all lie inside another (an entropy hit on one line of a
    private key) is dropped."""
    merged: list[tuple[set[int], Cover]] = []
    for c in sorted(covers, key=lambda c: -len("".join(c.value.split()))):
        cells = set(c.positions)
        for i, (big, k) in enumerate(merged):
            if k.kind == c.kind and big & cells:
                merged[i] = (big | cells, k)
                break
        else:
            merged.append((cells, c))
    kept = []
    for cells, c in merged:
        if any(cells < other for other, _ in merged):
            continue
        kept.append(Cover(sorted(cells), min(cells), c.kind, c.value, c.priority))
    return kept
