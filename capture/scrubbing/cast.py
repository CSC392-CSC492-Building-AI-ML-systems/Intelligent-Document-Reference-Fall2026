"""Scrub asciinema recordings (asciicast v2 and v3).

The output stream ("o" events) and the input stream ("i" events, present
when recorded with ``--stdin`` / input capture) are each joined into one
string before detection. Keystrokes arrive one character per event and
output can break anywhere, so a secret is usually split across many events;
detecting on the joined stream and splitting back keeps event timing intact
while still removing the whole secret.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from . import progress
from .core import PLACEHOLDER, REDACTION_VERSION, PlaceholderMap, Scrubber, only_placeholders
from .detect import _KEYWORD, PASSWORD, SECRET, SECRET_KINDS, USER, Finding, not_found_answers, strip_controls, used_as_command, used_elsewhere
from .typed import hide_unknown_command
from .screen import Cover, scan_alt_screens

# Output that ends with one of these means the next line typed is secret.
PASSWORD_PROMPT = re.compile(
    r"(?i)(?:(?:pass ?(?:word|phrase|code)|passwd|\bpin\b|secret|token|one-time|\botp\b|verification code)"
    r"[^\n\r]{0,80}?[:?][ \t]*$"
    # Wi-Fi tools ask for a key (KAN-157): "Network key:", "Wi-Fi key for HomeNet:", "Security key:". A colon
    # only: "Use a network key? " asks yes or no, and a learned "yes" would hide "yesterday"
    r"|(?:network|wi-?fi|wireless|wlan|wpa2?|wep|security|pre-?shared)[ _-]?key\b[^\n\r:?]{0,80}?:[ \t]*$"
    # wpa_passphrase SSID with no key argument reads the key from stdin, echoed
    r"|(?:^|\n)# reading passphrase from stdin[ \t\r\n]*$)"  # no (?m): $ is the end of the output so far
)
USER_PROMPT = re.compile(r"(?i)(?:\busername|\blogin)[^\n\r]{0,80}?:[ \t]*$")

_ENTER = "\r\n"
_ABORT = "\x03\x04"  # Ctrl-C, Ctrl-D
_ERASE = "\x7f\x08"
_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|O.|.)")


@dataclass
class Recording:
    header: dict[str, Any]
    events: list[list[Any]]  # [time, code, data]
    comments: list[str] = field(default_factory=list)


def read_cast(text: str) -> Recording:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    comments = [ln for ln in lines if ln.lstrip().startswith("#")]
    body = [ln for ln in lines if not ln.lstrip().startswith("#")]
    if not body:
        raise ValueError("empty recording")
    header = json.loads(body[0])
    if not isinstance(header, dict) or header.get("version") not in (2, 3):
        raise ValueError("not an asciicast v2/v3 file")
    return Recording(header, [json.loads(ln) for ln in body[1:]], comments)


def write_cast(rec: Recording) -> str:
    lines = [json.dumps(rec.header, ensure_ascii=False)]
    lines += [json.dumps(ev, ensure_ascii=False) for ev in rec.events]
    return "\n".join(lines) + "\n"


def typed_value(raw: str) -> str:
    """What the user actually entered, after applying backspaces, Ctrl-U (erase the line) and Ctrl-W
    (erase the word before the cursor). Arrow keys and history can't be followed from keystrokes."""
    out: list[str] = []
    for ch in _ESCAPE.sub("", raw):  # drop arrow keys etc., keep backspaces
        if ch in _ERASE:
            if out:
                out.pop()
        elif ch == "\x15":  # Ctrl-U
            out.clear()
        elif ch == "\x17":  # Ctrl-W
            while out and out[-1] == " ":
                out.pop()
            while out and out[-1] != " ":
                out.pop()
        elif ch >= " ":
            out.append(ch)
    return "".join(out)


def prompted_input(events: list[list[Any]], input_offsets: dict[int, int], input_text: str) -> list[Finding]:
    """Find everything typed after a password (or username) prompt.

    Echo is usually off at a password prompt, so the secret only exists in
    the input stream and no pattern can recognise it. We watch the output
    for a prompt and take the next line of input, up to Enter.
    """
    found: list[Finding] = []
    tail = ""
    awaiting: str | None = None
    start: int | None = None
    kind = PASSWORD

    def close(end: int) -> None:
        nonlocal start
        raw = input_text[start:end]
        value = typed_value(raw)
        if value and not only_placeholders(value):  # already scrubbed: keep it as it is
            found.append(Finding(start, end, kind, value, 0))
        start = None

    for i, ev in enumerate(events):
        code, data = ev[1], ev[2]
        if code == "o" and start is None:
            tail = (tail + strip_controls(data)[0])[-400:]
            # "<PASSWORD_1>@<HOST_1>:" in already-scrubbed output is not a prompt
            probe = PLACEHOLDER.sub("", tail)
            awaiting = PASSWORD if PASSWORD_PROMPT.search(probe) else USER if USER_PROMPT.search(probe) else None
        elif code == "i":
            base = input_offsets[i]
            for j, ch in enumerate(data):
                pos = base + j
                if start is not None:
                    if ch in _ENTER or ch in _ABORT:
                        close(pos)
                        awaiting = None
                elif awaiting:
                    if ch in _ENTER or ch in _ABORT:
                        awaiting = None
                    else:
                        start, kind = pos, awaiting
    if start is not None:
        close(len(input_text))
    return found


def hidden_typed_words(out_text: str, in_text: str) -> set[str]:
    """One-word lines the shell couldn't run and the scrubber hides (KAN-157), from the joined output
    and input. A line counts as the word alone when its echo ends with the word, or when the keystrokes
    of some line, backspaces applied, are exactly the word (the echo of an edited line is in pieces)."""
    if "not found" not in out_text and "Unknown command" not in out_text:
        return set()
    clean = strip_controls(out_text)[0]
    answers = not_found_answers(clean)
    if not answers:
        return set()
    lines = {typed_value(ln).strip() for ln in re.split(r"[\r\n\x03\x04]", in_text)} if in_text else set()
    return {a.word for a in answers if (a.echo is not None or a.word in lines)
            and hide_unknown_command(a.word, used_elsewhere=used_elsewhere(clean, a.word, answers),
                                     used_as_command=used_as_command(clean, a.word))}


ECHO_SLACK = 0.05  # a keystroke's echo can be logged a moment before the keystroke


def _echo_covers(events: list[list[Any]], typed: list[Finding], in_text: str, in_idx: list[int],
                 in_bounds: list[tuple[int, int]], out_text: str, out_idx: list[int],
                 out_bounds: list[tuple[int, int]]) -> list[Cover]:
    """The echo of a hidden line that was edited as it was typed ("maple", "x", "\\b \\b", "kitten42"):
    no detector sees the word in it, so everything the shell drew from the line's first keystroke to
    its Enter goes, escape codes and line breaks kept, and the placeholder takes its place."""
    covers = []
    for f in typed:
        if typed_value(in_text[f.start : f.end]) == in_text[f.start : f.end]:
            continue  # typed straight: the echo holds the word and the usual pass replaces it
        keys = [i for i, (a, b) in zip(in_idx, in_bounds) if a < f.end and b > f.start]
        enter = next((i for i, (a, b) in zip(in_idx, in_bounds) if a <= f.end < b), None)
        if not keys:
            continue
        t0, t1 = float(events[keys[0]][0]) - ECHO_SLACK, float(events[enter if enter is not None else keys[-1]][0])
        positions: list[int] = []
        for i, (a, b) in zip(out_idx, out_bounds):
            t = float(events[i][0])
            if not t0 <= t <= t1:
                continue
            stop = b
            if t >= t1:  # drawn with the Enter: only what comes before the line break
                cut = [k for k in (out_text.find("\r", a, b), out_text.find("\n", a, b)) if k != -1]
                stop = min(cut) if cut else b
            pos = a
            for m in _ESCAPE.finditer(out_text, a, stop):
                positions.extend(p for p in range(pos, m.start()) if out_text[p] not in "\r\n")
                pos = m.end()
            positions.extend(p for p in range(pos, stop) if out_text[p] not in "\r\n")
        if positions:
            covers.append(Cover(positions, positions[0], PASSWORD, f.value))
    return covers


def typed_lines_of(in_text: str, words: set[str]) -> list[Finding]:
    """The keystrokes of every line typed as one of ``words``, Enter excluded. The output side
    (echo and error) is found by the detector; the keystrokes may hold backspaces and arrow
    keys, so they are matched by what they type, not by the text."""
    if not words:
        return []
    found, start = [], 0
    for i, ch in enumerate(in_text):
        if ch in _ENTER or ch in _ABORT:
            value = typed_value(in_text[start:i]).strip()
            if value in words and start < i:
                found.append(Finding(start, i, PASSWORD, value, 0))
            start = i + 1
    return found


def _join(events: list[list[Any]], code: str) -> tuple[str, list[int], list[tuple[int, int]], dict[int, int]]:
    parts, idx, bounds, offsets = [], [], [], {}
    pos = 0
    for i, ev in enumerate(events):
        if len(ev) >= 3 and ev[1] == code and isinstance(ev[2], str):
            idx.append(i)
            bounds.append((pos, pos + len(ev[2])))
            offsets[i] = pos
            parts.append(ev[2])
            pos += len(ev[2])
    return "".join(parts), idx, bounds, offsets


def scrub_recording(
    rec: Recording,
    *,
    extra_terms: tuple[str, ...] | list[str] = (),
    source: str | None = None,
    consent: str | None = None,
    license: str | None = None,
    mapping: PlaceholderMap | None = None,
) -> tuple[Recording, Scrubber]:
    """Return a scrubbed copy of ``rec`` and the scrubber used.

    The returned scrubber's ``map`` holds the originals; keep it in memory
    only (tests use it to check consistency).
    """
    progress.report("scrubbing")
    header = json.loads(json.dumps(rec.header))
    previous = header.pop("redaction", None)
    prev_counts = previous.get("replaced") if isinstance(previous, dict) else None

    scrubber = Scrubber(extra_terms, mapping)
    events = [list(ev) for ev in rec.events]

    # Re-scrubbing is a no-op: placeholders already in the text keep their
    # numbers, and new values are numbered after them.
    scrubber.map.reserve(prev_counts if isinstance(prev_counts, dict) else None)
    scrubber.map.reserve(_placeholder_counts(rec))

    out_text, out_idx, out_bounds, _ = _join(events, "o")
    in_text, in_idx, in_bounds, in_offsets = _join(events, "i")
    typed = prompted_input(events, in_offsets, in_text)
    # a password typed at the shell itself, answered "command not found" (KAN-157)
    bare = typed_lines_of(in_text, hidden_typed_words(out_text, in_text))
    typed += bare

    provenance = {k: v for k, v in (("source", source), ("consent", consent), ("license", license)) if v}
    if provenance:
        old = header.get("provenance")
        header["provenance"] = {**(old if isinstance(old, dict) else {}), **provenance}
    # Every string in the header is scrubbed (env, theme, provenance, unknown
    # keys), not only title and command; a value under a secret-looking key
    # (env.DB_PASSWORD) is replaced whole.
    leaves = list(_string_leaves(header))
    marker_idx = [i for i, ev in enumerate(events) if len(ev) >= 3 and ev[1] == "m" and isinstance(ev[2], str)]

    # Full-screen programs (vim, less, htop) draw in pieces: render them and
    # learn what's on screen (KAN-146).
    cols, rows = _term_size(header)
    screen = scan_alt_screens(out_text, out_bounds, cols, rows, _resizes(events))

    texts = [out_text, in_text] + [v for _, _, v, _ in leaves] + [events[i][2] for i in marker_idx]
    extra: list[list[Finding]] = [list(screen.findings), typed]
    for _, _, v, key in leaves:
        whole = isinstance(key, str) and _SECRET_KEY.search(key) and v.strip() and not only_placeholders(v)
        extra.append([Finding(0, len(v), PASSWORD if _PASS_KEY.search(key) else SECRET, v, 0)] if whole else [])
    spans = scrubber.find_spans(texts, extra=extra)
    covers = screen.covers + _echo_covers(events, bare, in_text, in_idx, in_bounds, out_text, out_idx, out_bounds)
    if covers:
        spans[0] = _merge_covers(spans[0], covers, scrubber.map, out_text)

    for idx, bounds, text, sp in ((out_idx, out_bounds, out_text, spans[0]), (in_idx, in_bounds, in_text, spans[1])):
        for i, new in zip(idx, scrubber.rewrite(text, bounds, sp)):
            events[i][2] = new
    rest = spans[2:]
    for (parent, key, v, _), sp in zip(leaves, rest[: len(leaves)]):
        parent[key] = scrubber.rewrite(v, [(0, len(v))], sp)[0]
    for i, sp in zip(marker_idx, rest[len(leaves) :]):
        events[i][2] = scrubber.rewrite(events[i][2], [(0, len(events[i][2]))], sp)[0]

    events = _collapse_hidden_input(events, in_idx, in_bounds, typed, relative=header.get("version") == 3)
    header["redaction"] = {"version": REDACTION_VERSION, "replaced": scrubber.map.counts()}
    progress.report("scrubbed")
    return Recording(header, events), scrubber


_SECRET_KEY = re.compile(r"(?i)" + _KEYWORD)
_PASS_KEY = re.compile(r"(?i)pass|pwd")


def _term_size(header: dict) -> tuple[int, int]:
    """Terminal columns and rows: v2 has width/height, v3 has term.cols/rows."""
    term = header.get("term") if isinstance(header.get("term"), dict) else {}
    cols = term.get("cols", header.get("width", 80))
    rows = term.get("rows", header.get("height", 24))
    ok = lambda v, d: v if isinstance(v, int) and not isinstance(v, bool) and 0 < v <= 1000 else d  # noqa: E731
    return ok(cols, 80), ok(rows, 24)


_RESIZE = re.compile(r"\s*(\d{1,4})\s*x\s*(\d{1,4})\s*")


def _resizes(events: list[list[Any]]) -> list[tuple[int, int, int]]:
    """(offset in the joined output, columns, rows) for each resize ("r") event:
    the size the terminal had from that point of the output on."""
    out, pos = [], 0
    for ev in events:
        if len(ev) < 3 or not isinstance(ev[2], str):
            continue
        if ev[1] == "o":
            pos += len(ev[2])
        elif ev[1] == "r":
            m = _RESIZE.fullmatch(ev[2])
            if m and 0 < int(m.group(1)) <= 1000 and 0 < int(m.group(2)) <= 1000:
                out.append((pos, int(m.group(1)), int(m.group(2))))
    return out


def _merge_covers(spans: list, covers: list[Cover], mapping: PlaceholderMap, raw: str) -> list:
    """Combine the contiguous spans with the full-screen covers.

    A cover removes scattered raw positions (a secret drawn in pieces). The
    result is non-overlapping spans with their finished replacement text: each
    run of removed positions gets the placeholders anchored inside it, so the
    first piece of a secret carries its placeholder and the other pieces go.
    """
    covered: set[int] = set()
    anchors: dict[int, list[tuple[str, str]]] = {}
    cells = [(set(c.positions), c.kind) for c in covers]
    printable = set(strip_controls(raw)[1])
    for a, b, kind, value in spans:
        covered.update(range(a, b))
        # the contiguous pass saw only part of a secret drawn in pieces
        # (DB_PASSWORD= plus its first few characters): the screen cover has it whole
        # escape codes and punctuation between the pieces don't count
        shown = {p for p in set(range(a, b)) & printable if raw[p].isalnum()}
        if shown and any(k in (kind, *SECRET_KINDS) and shown <= c for c, k in cells):
            continue
        anchors.setdefault(a, []).append((kind, value))
    for c in covers:
        covered.update(c.positions)
        anchors.setdefault(c.anchor, []).append((c.kind, c.value))
    out = []
    order = sorted(covered)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and order[j + 1] == order[j] + 1:
            j += 1
        a, b = order[i], order[j] + 1
        text: list[str] = []
        for pos in sorted(p for p in anchors if a <= p < b):
            for kind, value in anchors[pos]:
                ph = mapping.get(kind, value)
                if ph not in text:
                    text.append(ph)
        out.append((a, b, None, "".join(text)))
        i = j + 1
    return out


def _string_leaves(obj: Any, name: Any = None):
    """(container, key, string, name) for every string value in a header, at any depth.

    ``name`` is the nearest dict key, except that a secret-looking key is
    inherited by everything below it: every string in
    ``{"password": ["a", {"value": "b"}]}`` is known to sit under ``password``.

    No key is exempt: asciicast's own ``version`` is an integer, so it is never
    yielded, and a ``version`` string at any level (``provenance.version``, or a
    top-level one in a damaged file) is ordinary recorded text."""
    items = obj.items() if isinstance(obj, dict) else enumerate(obj) if isinstance(obj, list) else ()
    secret_above = isinstance(name, str) and bool(_SECRET_KEY.search(name))
    for k, v in items:
        here = k if isinstance(obj, dict) and not secret_above else name
        if isinstance(v, str):
            yield obj, k, v, here
        elif isinstance(v, (dict, list)):
            yield from _string_leaves(v, here)


def _placeholder_counts(rec: Recording) -> dict[str, int]:
    """Highest placeholder number per kind already present in a recording."""
    out: dict[str, int] = {}
    texts = [json.dumps(rec.header, ensure_ascii=False)]
    texts += [ev[2] for ev in rec.events if len(ev) >= 3 and isinstance(ev[2], str)]
    for t in texts:
        for m in PLACEHOLDER.finditer(t):
            kind, n = m.group()[1:-1].rsplit("_", 1)
            out[kind] = max(out.get(kind, 0), int(n))
    return out


def _collapse_hidden_input(
    events: list[list[Any]],
    in_idx: list[int],
    in_bounds: list[tuple[int, int]],
    typed: list[Finding],
    *,
    relative: bool,
) -> list[list[Any]]:
    """Drop the keystroke events emptied by replacing a prompted secret.

    One event per keystroke at a no-echo prompt would still reveal how long
    the password is and how it was typed. The placeholder stays in the first
    keystroke's event and Enter keeps its own event, so a password becomes two
    events whatever its length. For asciicast v3 (relative times) a dropped
    event's interval is added to the next event, so playback length is kept.
    """
    if not typed:
        return events
    drop: set[int] = set()
    for f in typed:
        for i, (a, b) in zip(in_idx, in_bounds):
            if a >= f.start and b <= f.end and a > f.start and events[i][2] == "":
                drop.add(i)
    if not drop:
        return events
    out: list[list[Any]] = []
    carry = 0.0
    for i, ev in enumerate(events):
        if i in drop:
            if relative and isinstance(ev[0], (int, float)):
                carry += ev[0]
            continue
        if carry and isinstance(ev[0], (int, float)):
            ev = [round(ev[0] + carry, 6), *ev[1:]]
            carry = 0.0
        out.append(ev)
    return out


def scrub_cast_text(text: str, **kwargs: Any) -> str:
    rec, _ = scrub_recording(read_cast(text), **kwargs)
    return write_cast(rec)
