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
import sys
from bisect import bisect_left
from pathlib import Path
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

# The busybox and Alpine default prompt, PS1='\h:\w\$ ': the host with no user@ before it, as in
# host:~/dir# (KAN-159: a session run inside screen on such a box). Matched to an Enter like the others.
_PROMPTS.append(re.compile(r"^(?P<p>(?:\([^)\n]{1,40}\) )?[^\s@:$#%]{1,80}:(?P<cwd>[~/][^\n$#%]{0,200}?)[$#%] )"))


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


# What zsh's PS2 ("%_> ") names: the constructs the shell is still inside. A prompt such as "work> " is not one of them.
_ZSH_WAITS = frozenset({"for", "foreach", "while", "until", "repeat", "select", "if", "then", "else", "elif", "case",
                        "esac", "in", "function", "cursh", "subsh", "always", "quote", "dquote", "bquote", "heredoc",
                        "heredocd", "pipe", "cmdand", "cmdor", "cmdsubst", "mathsubst", "math", "brace", "braceparam",
                        "array", "nest"})
# A first line that opens what bash's bare "> " waits for the end of: a loop, an if, a case, a function body.
_OPENS = re.compile(r"^\s*(?:for|while|until|if|case|select|function)\b|[{(]\s*$")


def more_of(lines: list[str], first_prompt: str, prompt: str) -> bool:
    """A line typed at ``prompt`` right after the command ``lines`` (typed at ``first_prompt``) is more of that command.

    ``prompt`` has to look like a continuation prompt, and the shell has to have a reason to wait: what
    ``_unfinished`` can read (a quote, a backslash, a heredoc, a pipe), the construct zsh names in its PS2
    ("for>", "dquote>"), or, for bash's bare "> ", a first line that opened a loop, an if or a case. A command typed
    at a prompt that only looks like one ("work> ", or PS1='> ' with the command itself typed at "> ") is not."""
    if not _PS2.fullmatch(prompt.strip()) or len(lines) > MAX_CONTINUATION_LINES:
        return False
    if _unfinished(lines):
        return True
    words = prompt.strip()[:-1].split()
    if words:
        return all(w in _ZSH_WAITS for w in words)
    return not _PS2.fullmatch(first_prompt.strip()) and bool(_OPENS.search(lines[0]))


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
    # a byte-order mark, as some editors save UTF-8 (KAN-180): the header line would not read as JSON.
    # The dashboard decodes an upload as plain utf-8, which keeps the mark, so this covers it and the CLI
    text = text.removeprefix("\ufeff")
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
    if fallback_header is None and header.get("version") == 2:
        _check_times_run_forward(events)
    # out-of-order times (a broken recorder) would break everything downstream
    last = 0.0
    for ev in events:
        if ev[0] < last:
            ev[0] = last
        last = ev[0]
    return header, events, skipped


BACKWARDS_SHARE = 0.05  # of the steps from one event to the next


class Refused(ValueError):
    """A recording refused for a reason written here, never taken from the file: safe to show as it is."""


def _check_times_run_forward(events: list[list[Any]]) -> None:
    """Refuse an asciicast v2 recording whose event times keep running backwards (KAN-180).

    v2 times must not go down (v3 stores intervals, which cannot). One event out of order, as a clock adjustment
    leaves, still imports: the times are made non-decreasing below. But when two or more steps, and more than
    ``BACKWARDS_SHARE`` of them, go back, the file is out of order, and keystrokes and output read in that order would
    make a session that never happened. Events are never re-sorted: that would invent one too."""
    back = sum(1 for a, b in zip(events, events[1:]) if b[0] < a[0])
    if back >= 2 and back > BACKWARDS_SHARE * (len(events) - 1):
        raise Refused("event times run backwards")


FINDERS = ("auto", "prompts")
FROM_TYPED_LINES = "from the typed lines"


def _model0():
    """Model 0's reader of typed lines (``runtime/model0/lines.py``) and its chunk type; None where ``runtime/`` is
    not next to ``capture/`` or cannot be loaded."""
    try:
        runtime = str(Path(__file__).resolve().parents[2] / "runtime")
        if runtime not in sys.path:
            sys.path.append(runtime)
        from model0 import lines
        from model0.prompt import Chunk
    except Exception:  # noqa: BLE001  (whatever is missing there, the prompt rule below still works)
        return None
    return lines, Chunk


def typed_commands(
    events: Sequence[Sequence[Any]], width: int | None = None, cells: dict[str, int] | None = None
) -> tuple[list[dict[str, Any]], str] | None:
    """The commands as Model 0 reads them from the typed lines, and the reader's version (KAN-153).

    The prompt rule in ``segment_how`` knows a fixed list of prompt shapes, so a command behind any other prompt (a
    zsh theme, a prompt with the time in it) is lost. Model 0 starts from the keys: every line ended with Enter is
    given a kind, and a line typed at a shell is a command whatever its prompt looks like. A line typed into a
    program (an answer, a password, keys in an editor or a pager) is not one.

    Each command is ``{"first", "enter", "stop", "command", "shown"}``: the events of its first key and
    of its Enter (the last one, for a command continued over several lines), the event where the next line typed at
    the shell starts (``len(events)`` after the last), its text and the prompt it was typed at. A blank line at the
    shell ends the output before it, like a command, and is not returned.

    None when Model 0 is not there or cannot read these events. ``events`` are the scrubbed ones, as everywhere here;
    ``cells`` gives the width of the value behind each placeholder in them (``placeholder_widths``)."""
    model0 = _model0()
    if model0 is None:
        return None
    lines, Chunk = model0
    try:
        at = [k for k, ev in enumerate(events) if len(ev) >= 3 and ev[1] in ("i", "o") and isinstance(ev[2], str)]
        chunks = [Chunk("user_input" if events[k][1] == "i" else "system_output", f"{float(events[k][0]):.6f}",
                        events[k][2]) for k in at]
        read = lines.classify(chunks, width=width, cells=cells)
    except Exception:  # noqa: BLE001  (a recording it cannot read is left to the prompt rule)
        return None
    shell: list[dict[str, Any]] = []  # every line typed at the shell, blank ones too
    last = None  # the line before this one, when it was a command
    for line in read:
        if line.kind not in ("command", "empty"):
            last = None
            continue
        first, enter = at[line.first], at[line.enter]
        if line.kind == "command" and last is not None and more_of(last["lines"], last["shown"], line.shown):
            last["lines"].append(line.text.rstrip())  # a continuation line keeps its own spacing
            last["enter"] = enter
            continue
        item = {"first": first, "enter": enter, "shown": line.shown,
                "lines": [(line.command or line.text).strip()] if line.kind == "command" else []}
        shell.append(item)
        last = item if line.kind == "command" else None
    out: list[dict[str, Any]] = []
    for k, item in enumerate(shell):
        nxt = shell[k + 1] if k + 1 < len(shell) else None
        command = "\n".join(item["lines"])
        if command.strip():
            out.append({"first": item["first"], "enter": item["enter"], "stop": nxt["first"] if nxt else len(events),
                        "command": command, "shown": item["shown"]})
    return out, getattr(lines, "VERSION", "model0-lines")


def _typed_span(
    events: Sequence[Sequence[Any]], item: dict[str, Any], text: str, times: list[float]
) -> tuple[int, int]:
    """Where a command's output is in the rendered recording (``render`` of all of it, so the screen's state carries
    over): from after the line break that ends the command line to the start of the line the next line typed at the
    shell was typed on, which begins with its prompt.

    The command line is the line the last key before Enter was echoed on. Its line break can come after Enter (the
    echo of the last keys over a slow link, or the line drawn again) or be logged a moment before the Enter key, and
    either way a command prints nothing before it."""
    keys = [k for k in range(item["first"], item["enter"]) if events[k][1] == "i"]
    last_key = float(events[keys[-1]][0]) if keys else float(events[item["enter"]][0])
    nl = text.find("\n", bisect_left(times, last_key - ECHO_SLACK))
    start = nl + 1 if nl >= 0 else len(text)
    if item["stop"] >= len(events):
        return start, len(text)
    nxt = text.rfind("\n", 0, bisect_left(times, float(events[item["stop"]][0]) - ECHO_SLACK)) + 1
    return start, max(start, nxt)


def segment(
    events: Sequence[Sequence[Any]],
    *,
    initial_term: dict | None,
    prompt_regex: str | None = None,
    id_prefix: str = "",
    finder: str = "auto",
    cells: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Recover command and resize events from (already scrubbed) output. See ``segment_how``."""
    return segment_how(events, initial_term=initial_term, prompt_regex=prompt_regex, id_prefix=id_prefix,
                       finder=finder, cells=cells)[0]


def segment_how(
    events: Sequence[Sequence[Any]],
    *,
    initial_term: dict | None,
    prompt_regex: str | None = None,
    id_prefix: str = "",
    finder: str = "auto",
    cells: dict[str, int] | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """Command and resize events from (already scrubbed) output, and how the commands were found: the version of
    Model 0's line reader, or None for the prompt rule.

    ``finder="auto"``: when the typed keys were recorded and no ``prompt_regex`` is given, the commands are the
    lines Model 0 reads as typed at a shell (``typed_commands``). When it is not there, cannot read the recording or
    finds no command, and always with ``finder="prompts"``, a command is a line that starts with a known prompt."""
    if finder not in FINDERS:
        raise ValueError(f"finder must be one of {FINDERS}, got {finder!r}")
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

    typed = None
    if finder == "auto" and custom is None and enters is not None:
        typed = typed_commands(events, (initial_term or {}).get("cols"), cells)
    if typed and typed[0]:
        commands, version = typed
        prompts = {c["shown"].strip() for c in commands if c["shown"].strip()}
        for n, c in enumerate(commands, 1):
            t = float(events[c["enter"]][0])  # when Enter was pressed
            start, stop = _typed_span(events, c, text, times)
            body = text[start:stop].rstrip("\n").split("\n")
            # a bare prompt at the end: the one the session ended at, or one given up with Ctrl-C before the next line
            while body and body[-1].strip() and (body[-1].strip() in prompts or (
                    c["stop"] >= len(events) and (m := _match_prompt(body[-1] + " ", None))
                    and not body[-1][m.end("p"):].strip())):
                body.pop()
            output, truncated = trim_output("\n".join(body))
            # it ended when the next prompt was drawn, not when the next key was typed
            t_end = max(t, times[stop] if c["stop"] < len(events) and stop < len(times) else end_time)
            m = _match_prompt(c["shown"] + " ", None)
            cwd = m.groupdict().get("cwd") if m else None
            out.append(
                {
                    "type": "command",
                    "id": f"{id_prefix}c{n}",
                    "t": round(t, 6),
                    "t_end": round(t_end, 6),
                    "duration": round(t_end - t, 6),
                    "command": c["command"],
                    "cwd": cwd.strip() if cwd else None,
                    "exit_code": None,
                    "output": output,
                    "output_truncated": truncated,
                    "term": size_at(t),
                }
            )
        out.sort(key=lambda e: (e["t"], e["type"] != "resize"))
        return out, version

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
    return out, None


def scrub_again(events: list[dict[str, Any]], scrubber: Scrubber) -> None:
    """Scrub each command's text and output once more, with the recording's own scrubber. Changes them in place.

    The scrubber reads the streams as recorded, and a value typed with a correction is split there by the editing
    (``10.0.7.13``, Backspace, ``8``), so it can be missed. The command text and output are what the screen showed
    with the editing applied, where the value is whole. Values the scrubber already knows get the same placeholder."""
    cmds = [e for e in events if e.get("type") == "command"]
    texts = scrubber.scrub_texts([e["command"] for e in cmds] + [e.get("output") or "" for e in cmds])
    for e, command, output in zip(cmds, texts, texts[len(cmds):]):
        e["command"] = command
        if e.get("output") is not None:
            e["output"] = output


def placeholder_widths(scrubber: Scrubber) -> dict[str, int]:
    """How many columns the value behind each placeholder took on the screen. The shell counted its cursor moves in
    those columns, so the screen reader needs them to read a redrawn line back. Only lengths leave the map; they are
    used while reading and never stored."""
    widths = {}
    for _, value in scrubber.map.known():
        placeholder = scrubber.map.lookup(value)
        if placeholder:
            widths[placeholder] = len(value)
    return widths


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
    finder: str = "auto",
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
    evs, version = segment_how(rec.events, initial_term=term_size(header), prompt_regex=prompt_regex, finder=finder,
                               cells=placeholder_widths(scrubber))
    scrub_again(evs, scrubber)
    sess = {
        "type": "session",
        "schema": SCHEMA_VERSION,
        "id": sid,
        "origin": "import",
        "started": None,
        "shell": None,
        "term": term_size(header),
        "provenance": rec.header.get("provenance", {}),
        "redaction": {**rec.header["redaction"], "replaced": scrubber.map.counts()},
    }
    sess["started"] = started_iso(header)
    if enter_times(rec.events) is None:
        sess.setdefault("import", {})["commands"] = "from prompts on screen (no input recorded)"
    elif version:
        sess.setdefault("import", {})["commands"] = f"{FROM_TYPED_LINES} ({version})"
    if skipped:
        sess.setdefault("import", {})["skipped_lines"] = skipped
    return sess, evs, cast_text, scrubber
