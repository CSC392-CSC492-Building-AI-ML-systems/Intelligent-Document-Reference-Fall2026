"""What happened inside a full-screen program: an editor, a pager, a process list (KAN-153).

    python -m model0.screens show recording.cast              # from runtime/: each visit and what was done in it
    python -m model0.screens eval ../data/samples/SYNTHETIC_screens_v1/tuned_on --out report.json

A program such as vim, less or htop takes the whole screen and redraws parts of it as you work, so its output read
as text is a jumble of cursor moves. This module replays that output through a terminal emulator (pyte, the one
capture's scrubber uses) and reads the screen as the person saw it when they pressed each key:

* **Prompts.** When Enter ends a prompt the program drew (vim's ``:`` and ``/`` lines, less's ``/``, nano's
  ``Search:`` and ``File Name to Write:``, emacs's ``I-search:``, htop's ``Search:``), the prompt and what was typed
  after it say what was done.
* **Questions.** A key pressed while the program asks ``Save modified buffer?`` or ``exit anyway? (yes or no)`` is
  the answer to it.
* **Messages.** What the program prints after an action (``"todo.txt" [New] 2L, 18B written``,
  ``[ Wrote 2 lines ]``, ``Wrote /home/dev/notes.txt``) confirms a save and names the file.
* **Keys.** A single key means what the program's own key table says: ``G`` in less goes to the end, ``M`` in htop
  sorts by memory, ``C-x C-s`` in emacs saves. For htop's kill key the process is the row it had selected.

A visit is the time one command's program held the screen: from the alternate screen it switches to until it gives
the screen back, or, for a known editor, pager or process list that does not switch (git's pager, procps ``top``),
from the command to the next prompt. Programs that host a shell (``screen``, ``tmux``) are not visits: what runs
inside them reaches the recording already drawn.

The key tables and messages are knowledge put in by hand for common programs (``EDITORS``, ``PAGERS``,
``MONITORS``). A program outside them gets the general rules only: its prompts, questions and messages.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from model0 import lines
from model0.prompt import Chunk

VERSION = "model0-screens-v1"
VI, EDITORS, PAGERS, MONITORS = lines.VI, lines.EDITORS, lines.PAGERS, lines.MONITORS
GIT_PAGED = {"log", "diff", "show", "blame", "help", "reflog", "shortlog", "grep"}
FAMILIES = ("editor", "pager", "monitor", "other")
SCORED = ("save", "discard", "search", "end", "sort", "tree", "kill")

# keys as names: function keys, arrows, control keys
_KEY = re.compile(r"\x1b\[200~.*?\x1b\[201~|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1bO.|\x1b[^\[O]|\x1b|.", re.S)
NAMED = {"\x1bOP": "F1", "\x1bOQ": "F2", "\x1bOR": "F3", "\x1bOS": "F4", "\x1b[11~": "F1", "\x1b[12~": "F2",
         "\x1b[13~": "F3", "\x1b[14~": "F4", "\x1b[15~": "F5", "\x1b[17~": "F6", "\x1b[18~": "F7", "\x1b[19~": "F8",
         "\x1b[20~": "F9", "\x1b[21~": "F10", "\x1b[23~": "F11", "\x1b[24~": "F12", "\x1b[A": "Up", "\x1b[B": "Down",
         "\x1b[C": "Right", "\x1b[D": "Left", "\x1bOA": "Up", "\x1bOB": "Down", "\x1bOC": "Right", "\x1bOD": "Left",
         "\x1b[5~": "PgUp", "\x1b[6~": "PgDn", "\x1b[H": "Home", "\x1b[F": "End", "\x1bOH": "Home", "\x1bOF": "End",
         "\x1b[1~": "Home", "\x1b[4~": "End", "\x1b": "ESC", "\r": "RET", "\n": "RET", "\t": "TAB", "\x7f": "DEL",
         "\x08": "DEL", " ": "SPC"}


def key_names(text: str) -> list[str]:
    """The keys in one typed event, as names: ``C-x``, ``M-x``, ``F9``, ``RET``, or the character typed. A paste is
    its characters. The terminal's answers to a program (cursor position, terminal kind, colours) are not keys."""
    out: list[str] = []
    for k in _KEY.findall(lines._REPLY.sub("", text)):
        if k.startswith("\x1b[200~"):
            out += [NAMED.get(c, c) for c in k[6:-6]]
        elif k in NAMED:
            out.append(NAMED[k])
        elif len(k) == 2 and k[0] == "\x1b":
            out.append("M-" + k[1])
        elif len(k) == 1 and ord(k) < 32:
            out.append("C-" + chr(ord(k) + 96))
        elif not k.startswith("\x1b"):
            out.append(k)
    return out


# --- the screen ----------------------------------------------------------------------------------------------------

try:  # optional, like in capture: without it there are no visits to describe
    import pyte

    class _Screen(pyte.Screen):
        def select_graphic_rendition(self, *attrs: int, private: bool = False) -> None:
            """``CSI > 4 ; 2 m`` (xterm's modifyOtherKeys, which vim 9 sends) is not SGR; pyte 0.8.2 passes it here as
            ``private`` and the base method raises (the same fix as ``capture/scrubbing/screen.py``)."""
            if not private:
                super().select_graphic_rendition(*attrs)

    HAVE_PYTE = True
except ImportError:  # pragma: no cover
    pyte = None
    HAVE_PYTE = False


class Screen:
    """The screen as the person saw it: rows of text, where the cursor is, and which row is shown highlighted."""

    def __init__(self, cols: int, rows: int) -> None:
        self.screen = _Screen(cols, rows)
        self.stream = pyte.Stream(self.screen)

    def feed(self, text: str) -> None:
        self.stream.feed(text)

    def resize(self, cols: int, rows: int) -> None:
        self.screen.resize(rows, cols)

    @property
    def rows(self) -> list[str]:
        return [r.rstrip() for r in self.screen.display]

    @property
    def cursor_row(self) -> str:
        return self.rows[min(self.screen.cursor.y, self.screen.lines - 1)]

    def highlighted(self, skip: int = 0) -> list[int]:
        """Rows drawn mostly in a background colour or in reverse video, top first, from row ``skip`` on."""
        out = []
        for y in range(skip, self.screen.lines):
            line = self.screen.buffer[y]
            marked = sum(1 for x in range(self.screen.columns) if line[x].bg != "default" or line[x].reverse)
            if marked >= self.screen.columns * 0.6:
                out.append(y)
        return out


# --- the visits ----------------------------------------------------------------------------------------------------


@dataclass
class Visit:
    command: str  # the command line that started the program
    program: str  # its name: "vim", "less", "git log"
    family: str  # one of FAMILIES
    first: int  # its first event: the switch to the alternate screen, or the command's Enter
    last: int  # its last event
    keys: int = 0  # keys typed during it
    file: str = ""  # what it was opened on, from the command line
    actions: list[tuple] = field(default_factory=list)  # ("save", file), ("search", text), ("sort", "memory") ...
    command_first: int = -1  # the first key of the command line
    stopped_at: str = ""  # a pager's place when it was left, from its status line: "line 47", "the end"


_WRAPPERS = {"sudo", "doas", "time", "exec", "env", "nohup", "nice", "command", "busybox"}


def _words(command: str) -> list[str]:
    """The command's words from the program on: ``sudo -u www vim x`` gives ``vim x``."""
    words = lines._SEARCH.sub("", command).split()
    k = 0
    while k < len(words) and (words[k] in _WRAPPERS or words[k].startswith("-") or "=" in words[k]):
        k += 2 if words[k] in ("-u", "-g", "-C", "-n") else 1
    return words[k:]


def program_of(command: str) -> str:
    words = _words(command)
    if not words:
        return ""
    name = words[0].rsplit("/", 1)[-1]
    if name == "git":
        sub = next((w for w in words[1:] if not w.startswith("-")), "")
        return f"git {sub}".strip()
    return name


def family_of(program: str) -> str:
    if program in EDITORS:
        return "editor"
    if program in PAGERS or (program.startswith("git ") and program[4:] in GIT_PAGED):
        return "pager"
    if program in MONITORS:
        return "monitor"
    return "other"


def file_of(command: str) -> str:
    """The first argument that is not an option: the file an editor or pager was opened on, a man page's name."""
    words = _words(command)
    if not words or program_of(command).startswith("git"):
        return ""
    args = [w for w in words[1:] if not w.startswith(("-", "+"))]
    return args[0] if args else ""


_ALT = re.compile(r"\x1b\[\?(?:1049|1047|47)([hl])")
_PAGER_STATUS = re.compile(r"^:\s*$|\(END\)|^--More--|lines \d+-\d+|\(press h for help or q to quit\)")


def spans(chunks: list[Chunk], commands: set[int] | None = None,
          found: list[lines.Line] | None = None) -> list[tuple[lines.Line, int, int]]:
    """(command line, first event after its Enter, first event of the next command) for every command. ``found``:
    the typed lines, when ``lines.classify`` has already been run."""
    found = [line for line in (found if found is not None else lines.classify(chunks, commands)) if line.kind == "command"]
    out = []
    for k, line in enumerate(found):
        end = found[k + 1].first if k + 1 < len(found) else len(chunks)
        out.append((line, line.enter + 1, end))
    return out


def _alt_ranges(chunks: list[Chunk], start: int, end: int) -> list[tuple[int, int]]:
    """(on, off) event ranges of the alternate screen between two events."""
    out, on = [], None
    for i in range(start, end):
        c = chunks[i]
        if c.kind != "system_output":
            continue
        for m in _ALT.finditer(c.text):
            if m.group(1) == "h" and on is None:
                on = i
            elif m.group(1) == "l" and on is not None:
                out.append((on, i))
                on = None
    if on is not None:
        out.append((on, end - 1))
    return out


def visits(chunks: list[Chunk], size: tuple[int, int] = (80, 24), resizes: dict[int, tuple[int, int]] | None = None,
           commands: set[int] | None = None, found: list[lines.Line] | None = None) -> list[Visit]:
    """Every visit to a full-screen program, with what was done in it. ``size`` is the terminal's (columns, rows) at
    the start; ``resizes`` maps an event number to the size from that event on. Without pyte, or in Parser 0's XML
    (which has the escape character taken out, so a screen cannot be replayed), there are none."""
    if not HAVE_PYTE or not chunks or chunks[0].xml:
        return []
    resizes = resizes or {}
    sizes = sorted(resizes.items())
    out = []
    for line, start, end in spans(chunks, commands, found):
        command = line.command or line.text
        program = program_of(command)
        if program in lines.MULTIPLEXERS or not any(c.kind == "user_input" for c in chunks[start:end]):
            continue
        ranges = _alt_ranges(chunks, start, end)
        family = family_of(program)
        if ranges:
            first, last = ranges[0][0], ranges[-1][1]
        elif family != "other":  # git's pager and procps top draw over the normal screen
            first, last = start, end - 1
        else:
            continue
        cols, rows = size
        for at, wh in sizes:
            if at <= first:
                cols, rows = wh
        visit = Visit(command, program, family, first, last, file=file_of(command), command_first=line.first)
        _read(visit, chunks, Screen(cols, rows), {k: v for k, v in resizes.items() if first < k <= last})
        out.append(visit)
    return out


# --- reading one visit ---------------------------------------------------------------------------------------------

_EX = re.compile(r"^:\s*(.*?)\s*$")
_SEARCH_LINE = re.compile(r"^([/?])(.+?)\s*$")
_PROMPT_SEARCH = re.compile(r"(?:^|\s)(?:Search|Where Is|Find)(?: \[[^\]]*\])?(?: \([^)]*\))?:\s*(\S.*?)\s*$")
_ISEARCH = re.compile(r"(?:Failing |Wrapped |Overwrapped )?I-search(?: backward)?:\s*(.*?)\s*$")
_WRITE_PROMPT = re.compile(r"(?:File Name to Write|Write file|Save as|Write to file)[^:]*:\s*(\S.*?)\s*$", re.I)  # nano 9: "Write to File"
_FILTER = re.compile(r"(?:^|\s)Filter:\s*(\S.*?)\s*$")
_REPLACE = re.compile(r"^Query replace(?: regexp)? (.+?) with: (.*?)\s*$")  # emacs M-%
_OPEN = re.compile(r"^(?:Find file|Find alternate file|Insert file|Read File|File to insert[^:]*):\s*(\S.*?)\s*$")
_SAVE_QUESTION = re.compile(r"Save modified buffer|Save file .*\?|Save changes|Save buffer|Discard changes|Lose changes")
_EXIT_ANYWAY = re.compile(r"exit anyway\? \(yes or no\)|abandon .*\? \(yes or no\)|Quit without saving")
_WRITTEN = [
    re.compile(r'"(?P<file>[^"]+)"(?: \[[^\]]+\])* (?P<lines>\d+)L, \d+[BC](?: appended)? written'),  # vim, busybox vi
    re.compile(r"\[ Wrote (?P<lines>\d+) lines? \]"),  # nano
    re.compile(r"^Wrote (?P<file>\S+)"),  # emacs
    re.compile(r"(?:^|\s)(?:Saved|Written|Wrote) (?:to )?(?P<file>\S+)"),  # others
]
_SIGNAL_PANEL = re.compile(r"Send signal|signal/kill|Send pid \d+ signal")
_SORT_KEYS = {"htop": {"M": "memory", "P": "cpu", "T": "time"},
              "top": {"M": "memory", "P": "cpu", "T": "time", "N": "pid"},
              "atop": {"M": "memory", "C": "cpu"}}
_TREE_KEYS = {"htop": {"F5", "t"}, "top": {"V"}}
_KILL_KEYS = {"htop": {"F9", "k"}, "top": {"k"}}
_SEARCH_KEYS = {"htop": {"F3", "/"}}
_PAGER_END = {"G", ">", "End", "M->"}


def _bottom(screen: Screen, n: int = 3) -> list[str]:
    return [r for r in screen.rows[-n:]]


def _written(screen: Screen) -> tuple[str, str] | None:
    """(file, lines) of a save message on the bottom rows, or None."""
    for row in _bottom(screen, 4):
        for pattern in _WRITTEN:
            m = pattern.search(row.strip())
            if m:
                d = m.groupdict()
                return d.get("file") or "", d.get("lines") or ""
    return None


def _selected_process(screen: Screen) -> str:
    """The program of the process row a process list has selected: the highlighted row under its header."""
    rows = screen.rows
    head = next((y for y, r in enumerate(rows) if re.search(r"\bPID\b", r) and re.search(r"Command|COMMAND", r)), None)
    if head is None:
        return ""
    col = max(rows[head].find("Command"), rows[head].find("COMMAND"))
    for y in screen.highlighted(head + 1):
        row = rows[y]
        if y == screen.screen.lines - 1 or not re.match(r"\s*\d+\s", row):
            continue
        text = re.sub(r"^[^\w/.]*", "", row[col:].strip()) if col >= 0 else ""
        return lines.program_name(text) if text else ""
    return ""


def _isearch(screen: Screen) -> str | None:
    """What an emacs incremental search is looking for, while its prompt is on the bottom row; None when it is not."""
    m = _ISEARCH.search(screen.rows[-1].strip())
    return m.group(1) if m else None


def _read(visit: Visit, chunks: list[Chunk], screen: Screen, resizes: dict[int, tuple[int, int]]) -> None:
    acts: list[tuple] = []
    program = visit.program
    pending_save: str | None = None  # a save asked for by keys, waiting for its message
    seen_written = None
    keys_since_save = 1  # a save message drawn again (a window switched, the screen redrawn) is not a new save
    searching = ""  # the words of an emacs incremental search that is still going on
    kill_target: str | None = None
    prev = ""  # the previous key, for two-key commands (vim's ZZ, emacs's C-x C-s)
    typing = False  # a key opened a prompt (a search, a vi : command): keys are its text until Enter or Esc
    last_prompt = None
    last_screen: list[str] = []  # the screen when the last key was pressed (the one that left the program)
    for i in range(visit.first, visit.last + 1):
        c = chunks[i]
        if i in resizes:
            screen.resize(*resizes[i])
        if c.kind == "system_output":
            screen.feed(c.text)
            msg = _written(screen)
            if msg and msg != seen_written and keys_since_save:
                name = msg[0] or pending_save or visit.file
                acts.append(("save", name))
                pending_save, keys_since_save = None, 0
            seen_written = msg
            term = _isearch(screen)
            if term:
                searching = term
            elif term is None and searching:  # the search ended, by Enter or by any other key
                acts.append(("search", searching))
                searching = ""
            continue
        for key in key_names(c.text):
            visit.keys += 1
            keys_since_save += 1
            rows = last_screen = screen.rows
            bottom = " ".join(_bottom(screen, 4))
            before = len(acts)
            # an answer to a question on screen
            if _SAVE_QUESTION.search(bottom) and key in ("n", "N"):
                if not acts or acts[-1] != ("discard",):
                    acts.append(("discard",))
            elif _EXIT_ANYWAY.search(bottom) and key == "RET" and screen.cursor_row.rstrip().endswith("yes"):
                if not acts or acts[-1] != ("discard",):
                    acts.append(("discard",))
            elif key == "RET":
                row = screen.cursor_row.strip()
                if row != last_prompt:
                    acts += _at_enter(visit, row, screen, kill_target)
                last_prompt = row
                if kill_target is not None and _SIGNAL_PANEL.search(" ".join(rows)):
                    acts.append(("kill", kill_target))
                kill_target, typing = None, False
            elif typing:
                if key in ("ESC", "C-c", "C-g"):
                    typing = False  # the prompt was given up
                elif visit.family == "pager" and prev == ":" and key in "npxdfqQ":
                    typing = False  # less's :n, :p ... run at once
            else:
                acts += _single_key(visit, key, prev, screen)
                if program in _KILL_KEYS and key in _KILL_KEYS[program]:
                    kill_target = _selected_process(screen)
                elif key == "ESC":
                    kill_target = None
                typing = key in _opens_prompt(visit) and not (program in VI and _inserting(screen))
            if len(acts) > before and acts[-1][0] == "save":  # asked for by this key: its message will say it happened
                asked = acts.pop()[1] or visit.file
                if pending_save is not None:
                    acts.append(("save", pending_save))  # an earlier one never got a message
                pending_save = asked
            prev = key
    if pending_save is not None:
        acts.append(("save", pending_save))
    if searching:
        acts.append(("search", searching))
    visit.actions = acts
    if visit.family == "pager":
        visit.stopped_at = _place(last_screen)


_PLACE = re.compile(r"\(END\)|lines? (\d+)(?:-(\d+))?(?:/(\d+))?(?: (?:byte \d+(?:/\d+)? )?(\d+)%)?")


def _place(rows: list[str]) -> str:
    """Where a pager was, from its status line: ``the end``, ``line 47 of 300``, ``line 47``."""
    for row in rows[::-1]:
        m = _PLACE.search(row)
        if not m:
            continue
        if m.group(0) == "(END)":
            return "the end"
        line = m.group(2) or m.group(1)
        return f"line {line} of {m.group(3)}" if m.group(3) else f"line {line}"
    return ""


def _at_enter(visit: Visit, row: str, screen: Screen, kill_target) -> list[tuple]:
    """What Enter did, from the prompt line it ended."""
    family = visit.family
    bottom = _bottom(screen, 4)
    for line in [row] + bottom[::-1]:
        line = line.strip()
        m = _WRITE_PROMPT.search(line)
        if m:
            return [("save", "")]
        if _ISEARCH.search(line):
            return []  # an emacs search is counted when its prompt goes away
        m = _REPLACE.search(line)
        if m:
            return [("replace", m.group(1), m.group(2))]
        m = _OPEN.search(line)
        if m:
            return [("open", m.group(1))]
        m = _PROMPT_SEARCH.search(line)
        if m:
            return [("search", m.group(1))]
        m = _FILTER.search(line)
        if m:
            return [("filter", m.group(1))]
    if row.startswith(":") and (visit.program in VI or family == "pager"):
        return _ex(visit, _EX.match(row).group(1))
    m = _SEARCH_LINE.match(row)
    if m and (visit.program in VI or family == "pager"):
        return [("search", m.group(2))]
    return []


def _ex(visit: Visit, command: str) -> list[tuple]:
    """A vi ``:`` command (and less's ``:n``)."""
    if visit.family == "pager":
        return []
    word = re.match(r"[a-z]*!?", command).group(0)
    rest = command[len(word):].strip()
    if word in ("w", "w!", "up", "update", "sav", "saveas"):
        return [("save", rest)]
    if word in ("wq", "wq!", "x", "x!", "xit", "exit", "wa", "wqa", "xa"):
        return [("save", rest)]
    if word in ("q!", "qa!", "quit!", "cq", "cq!", "qall!"):
        return [("discard",)]
    m = re.fullmatch(r"(?:%|\d+,\d+|'<,'>)?s(?:ubstitute)?([/#|])(.*?)\1(.*?)(?:\1[gciI]*)?", command)
    if m:
        return [("replace", m.group(2), m.group(3))]
    if word in ("e", "edit", "e!", "tabe", "tabedit", "sp", "split", "vs", "vsplit", "r", "read") and rest:
        return [("open", rest)]
    if re.fullmatch(r"\d+", command):
        return [("goto", command)]
    return []


def _single_key(visit: Visit, key: str, prev: str, screen: Screen) -> list[tuple]:
    """What one key did, outside a prompt."""
    program, family = visit.program, visit.family
    if family == "pager" and key in _PAGER_END:
        return [("end",)]
    if program in VI and not _inserting(screen):
        if prev == "Z" and key == "Z":
            return [("save", "")]
        if prev == "Z" and key == "Q":
            return [("discard",)]
    if program in _SORT_KEYS and key in _SORT_KEYS[program]:
        return [("sort", _SORT_KEYS[program][key])]
    if program in _TREE_KEYS and key in _TREE_KEYS[program]:
        return [("tree",)]
    return []  # emacs's C-x C-s and nano's Ctrl-S: their "Wrote" message says what was saved


# keys that open a prompt, where the keys after them are text until Enter or Esc
_PROMPT_KEYS = {"pager": {"/", "?", ":", "&"}, "vi": {":", "/", "?"}, "htop": {"/", "\\", "F3", "F4"},
                "top": {"k", "r", "o", "O", "L", "u", "U", "d", "s", "n", "#"}}


def _opens_prompt(visit: Visit) -> set[str]:
    if visit.program in VI:
        return _PROMPT_KEYS["vi"]
    return _PROMPT_KEYS.get(visit.program) or (_PROMPT_KEYS["pager"] if visit.family == "pager" else set())


def _inserting(screen: Screen) -> bool:
    return any(re.search(r"-- (?:INSERT|REPLACE)|^I\s|\[ ?Insert", r) for r in _bottom(screen, 2))


# --- what to say about a visit -------------------------------------------------------------------------------------


def normal(action: tuple) -> tuple:
    """An action as it is scored: a file by its name only, a search by its text."""
    if action[0] == "save":
        return ("save", Path(action[1]).name if action[1] else "")
    return tuple(action)


def inside(chunks: list[Chunk], size: tuple[int, int] = (80, 24), resizes: dict[int, tuple[int, int]] | None = None,
           commands: set[int] | None = None) -> list[dict]:
    """``lines.inside`` for a recording, with each command's visit to a full-screen program under ``screen``:
    the program, the file, the actions and what ``done`` says about them."""
    found = lines.classify(chunks, commands)
    steps = lines.inside(found)
    by_first = {v.command_first: v for v in visits(chunks, size, resizes, commands, found)}
    for step in steps:
        v = by_first.get(step["first"])
        if v is not None:
            step["screen"] = {"program": v.program, "file": v.file, "keys": v.keys, "actions": [list(a) for a in v.actions],
                              "stopped_at": v.stopped_at, "done": done(v)}
    return steps


def describe(visit: Visit) -> str:
    """One line a reader can take in: the program, its file, and what was done there."""
    head = f"{visit.program} {visit.file}".strip()
    return f"{head}: {done(visit)}"


def done(visit: Visit) -> str:
    """What was done in a visit, for a reader: ``saved todo.txt, searched for 'total' (23 keys)``."""
    parts: list[str] = []
    opened = [Path(a[1]).name for a in visit.actions if a[0] == "open" and Path(a[1]).name]
    if opened:
        parts.append("opened " + ", ".join(dict.fromkeys(opened)))
    for a in visit.actions:
        if a[0] == "replace":
            parts.append(f"replaced '{a[1][:40]}' with '{a[2][:40]}'")
    saves = Counter(Path(a[1]).name or "the file" for a in visit.actions if a[0] == "save")
    for name, n in saves.items():
        parts.append(f"saved {name}" + ("" if n == 1 else " twice" if n == 2 else f" {n} times"))
    searches = [a[1] for a in visit.actions if a[0] == "search"]
    if searches:
        parts.append("searched for " + ", ".join(f"'{s}'" for s in dict.fromkeys(searches)))
    for kind, text in (("filter", "filtered on {}"), ("goto", "went to line {}")):
        for a in visit.actions:
            if a[0] == kind:
                parts.append(text.format(f"'{a[1]}'" if kind == "filter" else a[1]))
    if any(a[0] == "end" for a in visit.actions) or visit.stopped_at == "the end":
        parts.append("went to the end" if any(a[0] == "end" for a in visit.actions) else "read to the end")
    elif visit.stopped_at:
        parts.append(f"stopped at {visit.stopped_at}")
    for a in dict.fromkeys(a for a in visit.actions if a[0] == "sort"):
        parts.append(f"sorted by {a[1]}")
    if ("tree",) in visit.actions:
        parts.append("showed the process tree")
    for a in visit.actions:
        if a[0] == "kill":
            parts.append(f"sent a signal to {a[1] or 'a process'}")
    if ("discard",) in visit.actions:
        parts.append("left without saving the last changes")
    if not parts:
        parts.append({"editor": "nothing saved", "pager": "read it", "monitor": "watched it"}.get(visit.family, "used it"))
    return f"{', '.join(parts)} ({visit.keys} key{'s' if visit.keys != 1 else ''})"


# --- reading recordings --------------------------------------------------------------------------------------------


def read_cast(path: Path) -> tuple[list[Chunk], tuple[int, int], dict[int, tuple[int, int]]]:
    """The typed and printed events of an asciicast file, its starting size, and the resizes by event number."""
    return parse_cast(path.read_bytes())


def parse_cast(text: str | bytes) -> tuple[list[Chunk], tuple[int, int], dict[int, tuple[int, int]]]:
    """``read_cast`` for a recording already in memory (asciicast v2: every event carries its time from the start)."""
    raw = text.split(b"\n" if isinstance(text, bytes) else "\n")
    try:
        header = json.loads(raw[0])
    except ValueError:
        header = {}
    term = header.get("term") or {}
    size = (int(header.get("width") or term.get("cols") or 80), int(header.get("height") or term.get("rows") or 24))
    chunks, resizes = [], {}
    for line in raw[1:]:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not (isinstance(e, list) and len(e) == 3 and isinstance(e[2], str)):
            continue
        if e[1] in ("i", "o"):
            chunks.append(Chunk("user_input" if e[1] == "i" else "system_output", f"{float(e[0]):.6f}", e[2]))
        elif e[1] == "r" and re.fullmatch(r"\d+x\d+", e[2]):
            cols, rows = (int(x) for x in e[2].split("x"))
            resizes[len(chunks)] = (cols, rows)
    return chunks, size, resizes


# --- scoring on the scripted sessions ------------------------------------------------------------------------------


def truth_visits(truth: dict) -> dict[int, list[tuple]]:
    """For each command (its first key) that keys were typed into, what the script says those keys did."""
    out: dict[int, list[tuple]] = {}
    current = None
    for row in truth["lines"]:
        if row["where"] == "shell":
            current = row["chunk"] if row.get("ran") else current
        elif row["where"] == "program" and current is not None:
            out.setdefault(current, [])
            out[current] += [tuple(a) for a in row.get("does", [])]
    return out


def _scored(visit_family: str, acts) -> Counter:
    """The actions a score counts. Moving to the end counts only in a pager, where it means reading to the end."""
    return Counter(normal(a) for a in acts if a[0] in SCORED and not (a[0] == "end" and visit_family != "pager"))


def score_set(set_dir: Path) -> dict:
    from model0 import steps

    totals = {"visits": 0, "visits_found": 0, "visits_said_right": 0, "actions": 0, "said": 0, "right": 0}
    by_kind: dict[str, dict[str, int]] = {k: {"actions": 0, "said": 0, "right": 0} for k in SCORED}
    disk = {"saves_said": 0, "file_changed_on_disk": 0}
    for cast in sorted(set_dir.glob("*.cast")):
        session = steps.load(cast)
        chunks, size, resizes = read_cast(cast)
        commands = {row["chunk"] for row in session.truth["lines"] if row.get("ran")}
        found = {v.command_first: v for v in visits(chunks, size, resizes, commands)}
        changed = {Path(f["path"]).name for f in session.truth.get("files", []) if f["change"] in ("created", "modified")}
        for first, does in truth_visits(session.truth).items():
            line = next(r for r in session.truth["lines"] if r["chunk"] == first)
            family = family_of(program_of(line.get("command", "")))
            want = _scored(family, does)
            v = found.get(first)
            totals["visits"] += 1
            totals["visits_found"] += v is not None
            got = _scored(v.family, v.actions) if v else Counter()
            totals["visits_said_right"] += got == want
            totals["actions"] += sum(want.values())
            totals["said"] += sum(got.values())
            totals["right"] += sum((got & want).values())
            for kind in SCORED:
                w = Counter({a: n for a, n in want.items() if a[0] == kind})
                g = Counter({a: n for a, n in got.items() if a[0] == kind})
                by_kind[kind]["actions"] += sum(w.values())
                by_kind[kind]["said"] += sum(g.values())
                by_kind[kind]["right"] += sum((g & w).values())
            for a in got:
                if a[0] == "save":
                    disk["saves_said"] += got[a]
                    disk["file_changed_on_disk"] += got[a] * (a[1] in changed)
    for d in [totals, *by_kind.values()]:
        d["precision"] = round(d["right"] / max(d["said"], 1), 4)
        d["recall"] = round(d["right"] / max(d["actions"], 1), 4)
    return {**totals, "by_kind": {k: v for k, v in by_kind.items() if v["actions"] or v["said"]}, "saves_checked_on_disk": disk}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m model0.screens", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    show = sub.add_parser("show", help="print each visit to a full-screen program and what was done in it")
    show.add_argument("cast", type=Path, help="an asciicast recording with its input (.cast)")
    ev = sub.add_parser("eval", help="score the visits on a folder of SYNTHETIC screen recordings")
    ev.add_argument("set_dir", type=Path)
    ev.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    if not HAVE_PYTE:
        print("pyte is not installed (pip install -r runtime/requirements.txt)", file=sys.stderr)
        return 2
    if args.mode == "show":
        chunks, size, resizes = read_cast(args.cast)
        for step in inside(chunks, size, resizes):
            said = lines.describe(step)
            if said:
                print(f"{chunks[step['first']].timestamp:>12s}  {step['command'][:40]:40s} {said}")
        return 0
    report = {"ticket": "KAN-153", "version": VERSION,
              "what": "what was done inside full-screen programs, against the scripted sessions' truth; counts only",
              "synthetic": True, "counts_as_result": False, "set": f"{args.set_dir.resolve().parent.name}/{args.set_dir.name}",
              **score_set(args.set_dir)}
    print(f"{report['visits']} visits, {report['visits_found']} found, {report['visits_said_right']} with every action right; "
          f"actions: {report['actions']} real, {report['said']} said, {report['right']} right "
          f"(precision {report['precision']:.3f}, recall {report['recall']:.3f})")
    for kind, s in report["by_kind"].items():
        print(f"  {kind:8s} {s['actions']:3d} real, said {s['said']:3d}, right {s['right']:3d}")
    d = report["saves_checked_on_disk"]
    print(f"  saves said: {d['saves_said']}, of them the file changed on disk: {d['file_changed_on_disk']}")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
