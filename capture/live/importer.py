"""Import old asciinema recordings into event schema v1 (KAN-26).

Old DocStream recordings have no shell hooks, so commands are recovered from
the screen: a line that starts with a shell prompt is a command, and the
output runs until the next prompt. Exit codes are unknown (``null``).

The recording is **scrubbed first** (KAN-35); segmentation only ever sees
scrubbed text, so nothing unscrubbed can reach the events file.
Broken lines (bad JSON, wrong shape) are skipped and counted, not fatal.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Sequence

from contracts import SCHEMA_VERSION
from contracts.events import finite
from capture.scrubbing import Recording, Scrubber, scrub_recording
from capture.scrubbing.cast import write_cast

from .text import absolute_times, parse_resize, render, term_size, trim_output

# Accepted prompt shapes, for shells that don't mark their prompts (bash before 5.1; see learned_prompt):
#   user@host:~/dir$      [user@host dir]$     (venv) user@host:~$     $     #     ➜  dir
#   user@host ~/dir %     [0] dir >     └─▶     ❯     λ
_PROMPTS = [
    re.compile(r"^(?P<p>(?:\([^)\n]{1,40}\) )?[^\s@]{1,40}@[^\s:]{1,80}:(?P<cwd>[~/][^\n$#%]{0,200}?)[$#%] )"),
    re.compile(r"^(?P<p>(?:\([^)\n]{1,40}\) )?\[[^\s@\]]{1,40}@[^\s\]]{1,80} (?P<cwd>[^\]\n]{1,200})\][$#%] )"),
    re.compile(r"^(?P<p>(?:\([^)\n]{1,40}\) )?(?P<cwd>[~/][^\s$#%]{0,200}) ?[$#%] )"),
    re.compile(r"^(?P<p>➜ {1,2}(?P<cwd>\S{1,200}) (?:git:\([^)]*\) )?(?:✗ )?)"),
    re.compile(r"^(?P<p>(?:\([^)\n]{1,40}\) )?[$#%] )"),
    # user@host dir %  (zsh themes put a space where bash puts a colon)
    re.compile(r"^(?P<p>(?:\([^)\n]{1,40}\) )?[^\s@]{1,40}@[^\s:]{1,80} (?P<cwd>[~/][^\s$#%]{0,200}|[^\s$#%/~]{1,80}) [$#%] )"),
    # the last exit code first:  [0] ~/dir >   [130] proj $
    re.compile(r"^(?P<p>\[\d{1,3}\] (?P<cwd>[^\s$#%>]{1,200}) [$#%>] )"),
    # the second line of a two-line prompt, or an arrow prompt:  └─▶   ╰─❯   ❯   λ
    re.compile(r"^(?P<p>[\u2500-\u257f]{0,6}[\u25b6\u25ba\u276f\u203a\u00bb\u2192\u27a4\u03bb] )"),
]


# The continuation prompt (PS2) a shell prints while a command is unfinished: bash's
# default "> ", zsh's "%_> " ("quote> ", "heredoc> ", "for dquote> ", "pipe pipe> ").
_PS2 = re.compile(r"^(?:[a-z]+(?: [a-z]+)*)?>(?: |$)")
_HEREDOC = re.compile(r"(?<!<)<<(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_.-]*)\2")
MAX_CONTINUATION_LINES = 500


def _unfinished(lines: list[str]) -> bool:
    """Would the shell still be waiting for more input after these lines?

    True for a trailing backslash, an unclosed quote, a heredoc whose terminator
    hasn't been typed yet, or a line ending in ``|``, ``&&`` or ``||``. A
    conservative reading of shell syntax: it only has to agree with the shell on
    ordinary commands, because a continuation line is also required to carry PS2."""
    quote: str | None = None
    pending: list[tuple[str, bool]] = []  # heredoc terminators still to come: (word, strip tabs)
    last, joined = "", False
    for line in lines:
        if pending and quote is None:
            word, tabs = pending[0]
            if (line.lstrip("\t") if tabs else line) == word:
                pending.pop(0)
            continue
        escaped = False
        for i, ch in enumerate(line):
            if escaped:
                escaped = False
            elif quote == "'":
                if ch == "'":
                    quote = None
            elif ch == "\\":
                escaped = True
            elif quote == '"':
                if ch == '"':
                    quote = None
            elif ch in "'\"":
                quote = ch
            elif ch == "#" and (i == 0 or line[i - 1] in " \t;&|("):
                break  # a comment runs to the end of the line
            elif ch == "<" and (m := _HEREDOC.match(line, i)):
                pending.append((m.group(3), m.group(1) == "-"))
        joined = escaped  # a backslash-newline joins the next line
        last = line.rstrip()
    if quote is not None or pending or joined:
        return True
    return last.endswith(("|", "&&"))


def continuation(text: str, nl: int, first: str) -> tuple[str, int]:
    """The whole command that starts with ``first`` (the text after the prompt on
    the line ending at ``nl``), joined with the PS2 lines the shell printed while it
    was unfinished, and the index of the newline that ends the last of them.

    A one-line command comes back as it was. Continuation lines keep their own
    spacing (it matters inside a heredoc); only the PS2 prefix is removed, so the
    command reads the way it was typed, the same as a shell's history records it."""
    lines = [first]
    end = nl
    while _unfinished(lines) and len(lines) <= MAX_CONTINUATION_LINES and end < len(text):
        nxt = text.find("\n", end + 1)
        line = text[end + 1 : nxt if nxt != -1 else len(text)]
        m = _PS2.match(line)
        if not m:
            break
        lines.append(line[m.end():].rstrip())
        end = nxt if nxt != -1 else len(text)
    return "\n".join(lines), end


class _Marked:
    """A prompt the shell marked (see ``learned_prompt``), shaped like the ``re.Match`` of a pattern."""

    def __init__(self, prompt: str) -> None:
        self._end = len(prompt)
        known = next((m for pat in _PROMPTS if (m := pat.match(prompt))), None)
        self._cwd = known.groupdict().get("cwd") if known is not None else None

    def end(self, group: str = "p") -> int:
        return self._end

    def groupdict(self) -> dict[str, str | None]:
        return {"p": None, "cwd": self._cwd}


def learned_prompt(line: str, learned: Sequence[str]) -> _Marked | None:
    """The longest prompt the shell marked that this line starts with. bash from 5.1 and zsh turn
    bracketed paste on with every prompt, so the prompt is known exactly, whatever its theme:
    a two-line prompt, a right-hand prompt, one that shows the last exit code."""
    # a continuation prompt ("> ", "quote> ") is marked too, and its line belongs to the command above
    best = max((p for p in learned if line.startswith(p) and not _PS2.fullmatch(p.strip() + " ")), key=len, default=None)
    return _Marked(best) if best is not None else None


def _match_prompt(line: str, custom: re.Pattern | None, learned: Sequence[str] = ()) -> re.Match | _Marked | None:
    if custom and (m := custom.match(line)):
        return m
    if learned and (marked := learned_prompt(line, learned)):
        return marked
    for pat in _PROMPTS:
        m = pat.match(line)
        if m:
            return m
    return None


ECHO_SLACK = 0.05  # recorder timestamps: an echo can be logged a moment before its keystroke
MAX_EVENT_TIME = 30 * 24 * 3600.0  # a month: anything later is a broken recorder, not a session


def started_iso(header: dict) -> str | None:
    """The header timestamp as ISO 8601, or None when it is missing or out of range."""
    import datetime as _dt

    ts = header.get("timestamp")
    if not finite(ts) or not 0 < ts < 4_102_444_800:
        return None
    try:
        return _dt.datetime.fromtimestamp(ts, _dt.timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def enter_times(events: Sequence[Sequence[Any]]) -> list[float] | None:
    """Times the user pressed Enter, from the input stream; None when input was not recorded."""
    inputs = [ev for ev in events if len(ev) >= 3 and ev[1] == "i" and isinstance(ev[2], str)]
    if not inputs:
        return None
    return [float(ev[0]) for ev in inputs if "\r" in ev[2] or "\n" in ev[2]]


def valid_record(obj: Any) -> bool:
    """[time, code, text] with a finite, plausible time and string code/data."""
    return (
        isinstance(obj, list)
        and len(obj) >= 3
        and finite(obj[0])
        and 0 <= obj[0] <= MAX_EVENT_TIME
        and isinstance(obj[1], str)
        and isinstance(obj[2], str)  # [1.0, "o", 17] would be copied into the clean cast unscrubbed
    )


def typed_lines(events: Sequence[Sequence[Any]]) -> list[tuple[float, str | None, float]] | None:
    """(Enter time, what was typed on that line, time of its first keystroke) from
    the input stream; None when input was not recorded. The text is None when it
    can't be known from the keystrokes alone (arrow keys / history, Tab, Ctrl-U...)."""
    inputs = [ev for ev in events if len(ev) >= 3 and ev[1] == "i" and isinstance(ev[2], str)]
    if not inputs:
        return None
    out: list[tuple[float, str | None, float]] = []
    buf: list[str] = []
    known = True
    first: float | None = None
    for ev in inputs:
        for ch in ev[2]:
            if first is None:
                first = float(ev[0])
            if ch in "\r\n":
                out.append((float(ev[0]), "".join(buf).strip() if known else None, first))
                buf, known, first = [], True, None
            elif ch in "\x7f\x08":  # backspace
                if buf:
                    buf.pop()
            elif ch < " ":  # ESC sequences (arrows, history), Tab, Ctrl-U...
                known = False
            else:
                buf.append(ch)
    return out


def load_cast_tolerant(text: str, fallback_header: dict | None = None) -> tuple[dict, list[list[Any]], int]:
    """(header, absolute-time events, skipped line count). Raises only if no header
    and no ``fallback_header`` (used when the header line itself was cut off)."""
    header: dict | None = None
    events: list[list[Any]] = []
    skipped = 0
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        try:
            obj = json.loads(s)
        except ValueError:  # JSONDecodeError, or an integer too long to convert
            skipped += 1
            continue
        if header is None and not (fallback_header is not None and isinstance(obj, list)):
            if isinstance(obj, dict) and obj.get("version") in (2, 3):
                header = obj
            else:
                skipped += 1
            continue
        if header is None and fallback_header is not None and isinstance(obj, list):
            header = dict(fallback_header)  # the header line itself was lost (cut off by a crash)
        if valid_record(obj):
            events.append(obj)
        else:
            skipped += 1
    if header is None and fallback_header is not None:
        header = dict(fallback_header)  # nothing usable at all (empty file, header cut off): still finish
    if header is None:
        raise ValueError("no asciicast v2/v3 header found")
    events = absolute_times(header, events)
    # out-of-order times (a broken recorder) would break everything downstream
    last = 0.0
    for ev in events:
        if ev[0] < last:
            ev[0] = last
        last = ev[0]
    return header, events, skipped


def segment(
    events: Sequence[Sequence[Any]],
    *,
    initial_term: dict | None,
    prompt_regex: str | None = None,
    id_prefix: str = "",
) -> list[dict[str, Any]]:
    """Recover command and resize events from (already scrubbed) output."""
    custom = re.compile(prompt_regex) if prompt_regex else None
    enters = typed_lines(events)
    learned: list[str] = []
    text, times = render(events, rows=(initial_term or {}).get("rows"), prompts=learned)
    end_time = float(events[-1][0]) if events else 0.0

    # terminal size over time
    sizes: list[tuple[float, dict]] = [(0.0, initial_term)] if initial_term else []
    out: list[dict[str, Any]] = []
    n_resize = 0
    for ev in events:
        if len(ev) >= 3 and ev[1] == "r":
            size = parse_resize(ev[2])
            if size:
                n_resize += 1
                sizes.append((float(ev[0]), size))
                out.append({"type": "resize", "id": f"{id_prefix}r{n_resize}", "t": float(ev[0]), **size})

    def size_at(t: float) -> dict | None:
        cur = None
        for st, sz in sizes:
            if st <= t:
                cur = sz
        return cur

    # prompts: (line_start, cmd_end (index of "\n"), prompt match)
    found = []
    pos = 0
    for line in text.split("\n"):
        m = _match_prompt(line, custom, learned)
        if m:
            found.append((pos, pos + len(line), m, line))
        pos += len(line) + 1

    if enters is not None:
        # With the input stream recorded, a prompt-looking line is a command only if the
        # user typed it and pressed Enter. `$ pip install demo` printed by `cat README.md`
        # is output: nobody typed it, so it stays in the cat's output. Lines are matched
        # to Enters by the typed text; only when the keystrokes don't tell the text
        # (history, Tab) is the timing used. Enters typed at other prompts (a password)
        # are skipped over, never matched to a later command. Causality: a typed line is
        # echoed as it is typed, so its first keystroke comes no later than the text
        # appears; text that was on screen before anyone typed it (`$ pwd` inside a
        # README) is output, even if the user types the same command right after.
        kept, k = [], 0
        for item in found:
            start, nl, m, line = item
            cmd = line[m.end("p") :].strip()
            if not cmd:
                kept.append(item)  # an empty prompt still ends the previous output
                continue
            t_line = times[nl] if nl < len(times) else (times[-1] if times else 0.0)
            shown = start + m.end("p") + (len(line[m.end("p"):]) - len(line[m.end("p"):].lstrip()))
            t_shown = times[shown] if shown < len(times) else t_line  # when the command text appeared
            window = [j for j in range(k, len(enters))
                      if enters[j][0] <= t_line + 0.5 and enters[j][2] <= t_shown + ECHO_SLACK]
            hit = next((j for j in window if enters[j][1] == cmd), None)
            if hit is None:
                hit = next((j for j in window if enters[j][1] is None and enters[j][0] >= t_line - 0.5), None)
            if hit is not None:
                kept.append(item)
                k = hit + 1
        found = kept

    n_cmd = 0
    for k, (start, nl, m, line) in enumerate(found):
        cmd = line[m.end("p") :].strip()
        if not cmd:
            continue
        nxt = found[k + 1][0] if k + 1 < len(found) else len(text)
        cmd, nl = continuation(text[:nxt], nl, cmd)
        t = times[nl] if nl < len(times) else (times[-1] if times else 0.0)
        t_end = times[nxt] if nxt < len(times) else end_time
        t_end = max(t_end, t)
        output, truncated = trim_output(text[nl + 1 : nxt])
        cwd = m.groupdict().get("cwd")
        n_cmd += 1
        out.append(
            {
                "type": "command",
                "id": f"{id_prefix}c{n_cmd}",
                "t": round(t, 6),
                "t_end": round(t_end, 6),
                "duration": round(t_end - t, 6),
                "command": cmd,
                "cwd": cwd.strip() if cwd else None,
                "exit_code": None,
                "output": output,
                "output_truncated": truncated,
                "term": size_at(t),
            }
        )
    out.sort(key=lambda e: (e["t"], e["type"] != "resize"))
    return out


def session_id_for(text: str) -> str:
    return "imp-" + hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:12]


def import_cast(
    text: str,
    *,
    source: str | None = None,
    consent: str | None = None,
    license: str | None = None,
    extra_terms: Sequence[str] = (),
    prompt_regex: str | None = None,
    session_id: str | None = None,
) -> tuple[dict, list[dict], str, Scrubber]:
    """Return (session header, events, scrubbed .cast text, scrubber).

    The scrubber's map holds originals: keep it in memory only."""
    header, events, skipped = load_cast_tolerant(text)
    hdr_for_scrub = {**header, "version": 2}  # times are absolute now
    rec, scrubber = scrub_recording(
        Recording(hdr_for_scrub, events), extra_terms=list(extra_terms), source=source, consent=consent, license=license
    )
    clean_header = {**rec.header, "version": header.get("version", 2)}
    if header.get("version") == 3:
        # write v3 back with intervals
        prev = 0.0
        rel = []
        for ev in rec.events:
            rel.append([round(ev[0] - prev, 6), *ev[1:]])
            prev = ev[0]
        cast_text = write_cast(Recording(clean_header, rel))
    else:
        cast_text = write_cast(Recording(clean_header, rec.events))

    sid = session_id or session_id_for(text)
    evs = segment(rec.events, initial_term=term_size(header), prompt_regex=prompt_regex)
    sess = {
        "type": "session",
        "schema": SCHEMA_VERSION,
        "id": sid,
        "origin": "import",
        "started": None,
        "shell": None,
        "term": term_size(header),
        "provenance": rec.header.get("provenance", {}),
        "redaction": rec.header["redaction"],
    }
    sess["started"] = started_iso(header)
    if enter_times(rec.events) is None:
        sess.setdefault("import", {})["commands"] = "from prompts on screen (no input recorded)"
    if skipped:
        sess.setdefault("import", {})["skipped_lines"] = skipped
    return sess, evs, cast_text, scrubber
