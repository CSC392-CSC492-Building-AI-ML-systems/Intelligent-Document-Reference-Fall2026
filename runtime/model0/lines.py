"""What each typed line is: a command, or something typed into a program while it ran (KAN-153).

    python -m model0.lines show recording.cast                       # from runtime/: every typed line with its kind
    python -m model0.lines eval ../data/samples/SYNTHETIC_steps_v1/tuned_on --out report.json

A line is the keys typed up to Enter. ``model0.steps`` finds the ones that are commands. The rest were typed into
whatever was running, and they mean different things:

* ``command``: typed at the shell's prompt (an inner shell's too), a continuation line of a command (the shell's
  ``> `` prompt), or typed ahead while a command that reads nothing from the person ran;
* ``empty``: Enter alone at the shell's prompt;
* ``secret``: a password or passphrase, at a prompt that asks for one or where nothing typed was echoed. Its text is
  never kept;
* ``answer``: a reply to a question the program printed (``Do you want to continue? [Y/n]``, ``Name:``);
* ``program``: a line typed at a program's own prompt (a Python, Guile or ``bc`` session, a database shell) or read by
  a program that printed no question (``cat > file``);
* ``full_screen``: keys inside a program that drew the whole screen (an editor, a pager, ``top``). The program is
  known by the alternate screen it switches to, by the terminal's answers to it, or by its status line.

The rules know some programs by name and by the look of their prompts and status lines (``PROMPTS``, ``STATUS``,
``INTERACTIVE``). That is knowledge put in by hand, not learnt: a program outside those lists is judged by the
general rules only.

The text of a line is recording text. ``show`` prints it (secrets hidden); reports hold counts only.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from model0 import steps
from model0.prompt import Chunk

VERSION = "model0-lines-v1"  # the importer writes it in a session's header when its commands came from here
KINDS = ("command", "empty", "secret", "answer", "program", "full_screen")
NOT_COMMANDS = KINDS[2:]

# The terminal answering a program, recorded as if typed: where the cursor is, what kind of terminal it is, its colours.
# Parser 0's XML has the escape character taken out, so it is optional.
_REPLY = re.compile(r"\x1b?\[\d+;\d+R|\x1b?\[[>?]?[\d;]*c|\x1b?\]\d+;[^\x07\x1b]*(?:\x07|\x1b\\)?")
# ... of those, the ones only a full-screen program asks for: what kind of terminal it is, its colours. A shell can ask
# where the cursor is (busybox sh does at every prompt), so that one says nothing.
_FULL_SCREEN_REPLY = re.compile(r"\x1b?\[[>?][\d;]*c|\x1b?\]\d+;")
_SHELL_PROMPT_END = re.compile(r"[$#%]\s*$")
_RECALL = re.compile(r"\x1b(?:\[|O)[AB]")  # up or down arrow: a line brought back from history
_PROMPT_THEN_TEXT = re.compile(r"^\S{1,80}[$#%] \S")  # the screen line is a shell's prompt with something typed after it
MULTIPLEXERS = {"screen", "tmux", "byobu"}  # they take the whole screen to show a shell inside it
_MUX_GONE = re.compile(r"\[detached|\[screen is terminating\]|\[exited\]")
_FULL_SCREEN = re.compile(r"\x1b?\[\?(?:1049|1047|47)([hl])")
_PASTE_ON = re.compile(r"\x1b?\[\?2004h")
_KEY_SEQUENCE = re.compile(r"\x1b(?:\[[0-9;?]*[ -/]*[@-~]|O.|.)")  # arrows, function keys
SECRET = re.compile(r"pass(?:word|phrase)|\bPIN\b|passcode|secret|token", re.I)
# a question: ends with ?, a bracketed choice or default, or a colon after words
QUESTION = re.compile(r"(?:\?|\[[^\]\n]{0,30}\]|\([^)\n]{0,40}\)|[A-Za-z)\]]\s*:)\s*$")
# prompts of programs people type into, as they end
PROMPTS = re.compile(r"(?:>>>|\.\.\.|\(gdb\)|\(Pdb\)|sqlite>|mysql>|=[#>]|irb\([^)]*\):\d+:\d+>|scheme@\([^)]*\)>|guile>|"
                     r"In \[\d+\]:|ftp>|sftp>|redis[^>]*>|mongo>)\s*$")
# status lines of full-screen programs
STATUS = re.compile(r"\(press h for help or q to quit\)|\(END\)|--F1 |-UUU:|\*\*-F1|Minibuf|\bAll L\d+|lines \d+-\d+|"
                    r"^\s*:\s*$|\d+/\d+ +\d+%|^~\s*$|-- INSERT --|Tasks: \d+|"
                    r"\d+,\d+(?:-\d+)?\s+(?:\d{1,3}%|All|Top|Bot)\s*$")  # the last one: vim's ruler
# programs that read lines from the person at their own prompt
INTERACTIVE = {"python", "python2", "python3", "ipython", "node", "irb", "guile", "bc", "dc", "sqlite3", "psql", "mysql", "lua", "R",
               "ghci", "gdb", "pdb", "ftp", "sftp", "redis-cli", "mongo", "mongosh", "nslookup", "scheme", "racket", "ocaml",
               "julia", "erl", "iex", "telnet", "nc", "cat", "tt++", "tintin", "bash", "sh", "zsh", "dash", "ash"}
# programs that take the whole screen and read keys, not lines: keys typed ahead while one starts go to it
VI = {"vi", "vim", "nvim", "view", "vimdiff", "ex", "elvis", "nvi"}
EDITORS = VI | {"nano", "pico", "emacs", "emacsclient", "micro", "joe", "jed", "mg", "ne", "kak", "hx", "zile"}
PAGERS = {"less", "more", "most", "man", "pg", "journalctl"}
MONITORS = {"top", "htop", "btop", "atop", "iotop", "nmon", "glances", "bpytop", "bashtop", "nvtop"}
FULL_SCREEN_PROGRAMS = EDITORS | PAGERS | MONITORS
CR, LF, DEL, BS, CTRL_U, CTRL_C, CTRL_D = "\r", "\n", "\x7f", "\x08", "\x15", "\x03", "\x04"


@dataclass(frozen=True)
class Line:
    first: int  # index of its first key
    enter: int  # index of the key that ended it
    kind: str  # one of KINDS
    shown: str  # the screen line before the first key: the prompt or the question
    program: str  # what was running: the command line it was typed into; "" for a command or a blank line
    text: str  # what was typed, after backspaces; "" for a secret
    reply: bool  # the terminal answered a program on this line
    command: str = ""  # for a command: the line as the screen shows it (a completed or recalled one is only there)


_XML_KEY = re.compile(r"(?<!\x1b)(\[[0-9;]*[A-D~]|O[A-D])")  # an arrow or function key with its escape taken out
_XML_LEFTOVER = re.compile(r"(?<!\x1b)\[[0-9;?]*[A-Za-z@]")  # what Parser 0 leaves of an escape sequence in output
_ASK_CURSOR = re.compile(r"\x1b?\[6n")  # a program asking where the cursor is: draws nothing
_CURSOR_MOVE = re.compile(r"\x1b?\[\d*;?\d*[Hf]|\x1b?\[\d+d|\x1b?\[\d+;\d+r")  # put the cursor at a row, or set a scroll region


def _paste_mark_is_a_prompt(before: list[str]) -> bool:
    """The last bracketed-paste mark in this output reads as a shell's prompt. A shell turns bracketed paste on as it
    prints its prompt and then waits for keys; a full-screen program (vim 9) turns it on as it starts and goes on
    drawing the screen, putting the cursor at one row after another."""
    text = "".join(before)
    last = None
    for last in _PASTE_ON.finditer(text):
        pass
    return last is not None and not _CURSOR_MOVE.search(text[last.end():])


_SCRUBBED = re.compile(r"<[A-Z]+(?:_[A-Z]+)*_\d+>")  # what the scrubber leaves in place of a value: <PASSWORD_1>, <API_KEY_2>


def _asks_secret(shown: str) -> bool:
    """The screen line asks for a password. In a scrubbed recording a prompt can hold ``<PASSWORD_1>`` (a user or
    host name that is also a password typed somewhere): that is the scrubber's mark, not a question."""
    return bool(SECRET.search(_SCRUBBED.sub("", shown)))


def _text(chunk: Chunk) -> str:
    """The chunk's text as recorded. Parser 0's XML has the escape character taken out: it is put back in front of
    arrow and function keys, so a line editor reads them as keys and not as typed text."""
    if not chunk.xml:
        return chunk.text
    text = html.unescape(chunk.text)
    return _XML_KEY.sub("\x1b\\1", text) if chunk.kind == "user_input" else text


def _drawn(text: str, xml: bool) -> str:
    """Output as a line editor should see it: no cursor questions, and in XML no leftovers of escape sequences."""
    text = _ASK_CURSOR.sub("", text)
    return _XML_LEFTOVER.sub("", text) if xml else text


def typed(keys: str) -> str:
    """The keys as a line editor would leave them: backspace takes a character off, Ctrl-U clears the line, arrows
    and other key sequences are dropped."""
    out: list[str] = []
    for part in re.split(f"({_KEY_SEQUENCE.pattern})", keys):
        if not part or part.startswith("\x1b"):
            continue
        for ch in part:
            if ch in (DEL, BS):
                out = out[:-1]
            elif ch == CTRL_U:
                out = []
            elif ch >= " ":
                out.append(ch)
    return "".join(out)


def _screen_line(outputs: list[str], xml: bool = False) -> str:
    """The line the cursor is on after these outputs, as a reader sees it."""
    from model0.groups_data import edit_line

    # joined first: a recorder cuts its writes anywhere, also in the middle of an escape sequence
    line, _ = edit_line(_drawn("".join(outputs), xml))
    return "".join(line)


_SEARCH = re.compile(r"^\((?:failed )?(?:reverse|i)-i?-?search\)`.*?': ?")  # the term can be drawn over itself
_CSI = re.compile(r"\x1b\[([0-9;?]*)[ -/]*([@-~])")
_OSC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?")
_RIGHT = re.compile(r"\x1b\[(\d*)C")
MAX_LINE = 1000  # longer than any command line read back from the screen in the recordings so far
_ENDED = re.compile(r"\r?\n(?:\x1b\[\??[0-9;]*[A-Za-z]|\r)*$")  # the shell's line break, logged before the Enter key
_DRAWN_PROMPT = re.compile(r"^\S{0,80}[@:]\S{0,200}[$#%] (?=\S)")  # user@host:dir$ , host:dir# : a prompt's shape
_FROM_LEFT = re.compile(r"\r(?:\x1b\[\d*C)+")


class _Rows:
    """The few rows of screen a shell draws a command line on: enough of a terminal to read the line back after it
    was completed with Tab, recalled from history, searched for or edited in the middle.

    Rows are counted from where the reading starts, so the screen's own row numbers are not needed. A shell redraws
    its line with moves to the left and right, with a row of completions or a search prompt under the line and a
    move back up, and zsh can keep a second prompt at the right edge. ``width`` (the terminal's columns) makes a long
    line wrap as the terminal wrapped it; without it a line is taken to fit on one row.

    A move to a row of the screen by its number (apt's progress bar, a pager) goes to a row of its own here, the
    same one each time that number comes again, since where the screen's rows are among these is not known.

    ``cells``: for a scrubbed recording, how many columns the value behind each placeholder took (``<IP_1>`` for an
    address of 12 characters takes 12). The shell counted its moves in those columns, so a placeholder is put in
    one cell and the rest of its columns are left empty, and the moves land where they did."""

    def __init__(self, width: int | None = None, cells: dict[str, int] | None = None) -> None:
        self.rows: dict[int, list[str]] = {}
        self.row = self.col = 0
        self.width = width if width and width > 1 else None
        self.cells = cells or {}
        self.place = None  # where a move to a column counted from the left edge lands, when that is not the column itself
        self.wrapped: set[int] = set()  # rows the terminal started because the one above was full
        self.at: dict[int, int] = {}  # a screen row number, and the row here a move to it went to

    def _new_row(self, row: int) -> None:
        self.row = row
        self.rows.pop(row, None)
        self.wrapped.discard(row)

    def text(self, row: int, start: int = 0, end: int | None = None) -> str:
        """The row's text from column ``start`` to ``end``."""
        return "".join(self.rows.get(row, [])[start:end])

    def _put(self, text: str, columns: int = 1) -> None:
        """Write ``text`` at the cursor, taking ``columns`` columns: the first holds it and the rest are empty."""
        for k in range(columns):
            if self.width and self.col >= self.width:  # the terminal wraps when the next character comes
                self._new_row(self.row + 1)
                self.col = 0
                self.wrapped.add(self.row)
            cells = self.rows.setdefault(self.row, [])
            cells.extend(" " * (self.col - len(cells)))
            cells[self.col:self.col + 1] = [text if k == 0 else ""]
            self.col += 1

    def feed(self, data: str) -> None:
        i = 0
        while i < len(data):
            ch = data[i]
            if ch == "<" and self.cells and (m := _SCRUBBED.match(data, i)) and m.group() in self.cells:
                self._put(m.group(), max(self.cells[m.group()], 1))
                i = m.end()
                continue
            if ch == CR and self.place and (m := _FROM_LEFT.match(data, i)):
                # back to the left edge and so many columns right: a column counted from the edge
                self.col = self.place(sum(int(n) if n else 1 for n in _RIGHT.findall(m.group())))
                i = m.end()
                continue
            if ch == "\x1b":
                m = _CSI.match(data, i)
                if m:
                    self._csi(m.group(1), m.group(2))
                    i = m.end()
                    continue
                m = _OSC.match(data, i)
                i = m.end() if m else i + 2
                continue
            if ch == CR:
                self.col = 0
            elif ch == LF:  # a shell prints below itself at the bottom of the screen: the row it comes to is new
                self._new_row(self.row + 1)
            elif ch == BS:
                self.col = max(self.col - 1, 0)
            elif ch >= " " and ch != DEL:
                self._put(ch)
            i += 1

    def _csi(self, args: str, op: str) -> None:
        first = args.split(";")[0]
        n = int(first) if first.isdigit() else None
        cells = self.rows.setdefault(self.row, [])
        if op == "A":
            self.row -= n or 1
        elif op == "B":
            self.row += n or 1
        elif op == "C":
            self.col += n or 1
            if self.width:
                self.col = min(self.col, self.width - 1)
        elif op == "D":
            self.col = max(self.col - (n or 1), 0)
        elif op == "G":
            self.col = self.place((n or 1) - 1) if self.place and (n or 1) > 1 else max((n or 1) - 1, 0)
        elif op == "K":
            if not n:
                del cells[self.col:]
            elif n == 1:
                cells[:self.col + 1] = [" "] * min(self.col + 1, len(cells))
            else:
                cells.clear()
        elif op == "J":
            if not n:  # from the cursor to the end of the screen
                del cells[self.col:]
                for row in [r for r in self.rows if r > self.row]:
                    del self.rows[row]
            elif n >= 2:  # the whole screen (Ctrl-L): the shell draws its prompt and the line again from the top
                self.rows, self.row, self.col, self.wrapped, self.at = {}, 0, 0, set(), {1: 0}
        elif op == "P":
            del cells[self.col:self.col + (n or 1)]
        elif op == "@":
            cells.extend(" " * (self.col - len(cells)))
            cells[self.col:self.col] = [" "] * (n or 1)
        elif op in "Hf":
            parts = args.split(";")
            screen_row = n or 1
            column = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
            if screen_row not in self.at:
                self.at[screen_row] = max([self.row, *self.rows]) + 1
                self._new_row(self.at[screen_row])
            self.row, self.col = self.at[screen_row], max(column - 1, 0)


def _late_echo(chunks: list[Chunk], enter: int) -> list[str]:
    """What the shell drew after the Enter key at ``enter`` and before its line break: over a slow link the echo of the
    last keys comes after Enter. Only plain characters count. Empty when no line break comes soon, or when the shell
    drew the line again (bash does when a search is accepted): a redraw puts the prompt back, and in a scrubbed
    recording the prompt is not as wide as it was."""
    out: list[str] = []
    for c in chunks[enter + 1:enter + 40]:
        if c.kind != "system_output":
            continue  # a key typed ahead: its echo comes after this line's break
        text = _text(c)
        cut = text.find(LF)
        out.append(text[:cut] if cut >= 0 else text)
        if cut >= 0:
            late = "".join(out).rstrip(CR)
            return out if late and not re.search(r"[\x00-\x1f\x7f]", late) else []
    return []


def _typed_line(before: list[str], echo: list[str], xml: bool = False, width: int | None = None,
                widths: dict[str, int] | None = None, searched: bool = False, cells: dict[str, int] | None = None) -> str:
    """The command on the shell's line when Enter was pressed, read from the screen. ``before`` is what was printed up
    to the line's first key (it ends with the prompt) and ``echo`` what was printed from then to Enter. ``searched``:
    the line was found with Ctrl-R (or Ctrl-S), so the shell drew its search prompt in front of it.

    In a scrubbed recording a value the scrubber replaced is wider or narrower than its placeholder (``dev@box`` is
    now ``<USER_1>@<HOST_1>``), and the shell counted its moves in the old widths. With ``cells`` (each placeholder's
    old width, see ``_Rows``) the moves land where they did. Without it, a prompt's old width is taken to be the
    leftmost column a move counted from the left edge went to at that prompt so far (``widths`` keeps it between
    lines): a redraw of the whole line goes to the prompt's end. A first redraw that keeps the start of the line is
    then read wrong by the length of what it keeps."""
    screen = _Rows(cells=cells)  # the prompt is read on one row: zsh's right prompt sits at the edge, and in a
    screen.feed(_drawn("".join(before), xml))  # scrubbed recording the edge can be somewhere else
    row0, col0 = screen.row, screen.col
    prompt, right = screen.text(row0, 0, col0), screen.text(row0, col0).strip()  # zsh can keep a right prompt
    if all(p in (cells or {}) for p in _SCRUBBED.findall(prompt)):
        screen.width = _Rows(width).width  # every column of the prompt is known: so is where the terminal wraps
    elif not searched:  # the prompt's width changed, so where the terminal wrapped is not known: the line stays on one
        # row. (A search prompt is drawn from the left edge in place of the shell's, so its columns are right as they are.)
        widths = {} if widths is None else widths

        def place(column: int) -> int:
            widths[prompt] = min(widths.get(prompt, column), column)
            return col0 + column - widths[prompt]

        screen.place = place
    screen.feed(_ENDED.sub("", _drawn("".join(echo), xml)))  # a recorder can log the line break before the Enter key
    top = screen.row
    while top in screen.wrapped:  # a long line the terminal wrapped: read from the row it started on
        top -= 1
    row = "".join(screen.text(r) for r in range(top, screen.row + 1))
    # In a scrubbed recording the prompt the shell draws again (after a list of completions, or to redraw a recalled
    # line) can differ from the first one: the scrubber does not always replace a name the same way in both.
    # Then the line is cut where the first prompt ended ("~/proj$ ").
    ending = prompt.rstrip()[-4:] + " " if prompt.strip() else ""
    searched_to = row.find("': ", 0, len(prompt) + 100) if searched else -1
    if _SEARCH.match(row):  # bash's history search is drawn over the prompt
        body = _SEARCH.sub("", row)
    elif searched_to >= 0:  # the search prompt, drawn over the line before and partly overwritten: the line follows it
        body = row[searched_to + 3:]
    elif row.startswith(prompt) and (top == row0 or prompt.strip()):
        body = row[len(prompt):]  # on the prompt's row, or the prompt drawn again lower down (after a list of completions)
    elif ending and ending in row[:len(prompt) + 80]:
        body = row[row.index(ending) + len(ending):]
    else:
        body = row
    if len(body) > MAX_LINE:
        return ""  # not a line a shell drew: what was read is output (a pager's pages), and the caller reads it another way
    if (m := _DRAWN_PROMPT.match(body)) and body[m.end():].strip():
        body = body[m.end():]  # a prompt drawn again that the first one does not tell (screen switched windows)
    body = body.rstrip()
    if right and body.endswith(right) and body[:-len(right)].endswith(" "):
        body = body[:-len(right)]
    return body.strip()


def _status(line: str) -> bool:
    """The screen line is a pager's or editor's status line: one is on it, and no shell prompt was drawn after it (in
    XML the codes that clear a line are gone, so an old status line can stay in front of the next prompt)."""
    found = list(STATUS.finditer(line))
    if not found:
        return False
    after = line[found[-1].end():]
    return not (_SHELL_PROMPT_END.search(after) or re.search(r"[$#%] \S", after))


def program_name(command: str) -> str:
    command = _SEARCH.sub("", command)
    words = [w for w in command.split() if w not in ("sudo", "time", "exec", "env", "nohup")]
    words = [w for w in words if not w.startswith("-") and "=" not in w] or [""]
    return words[0].rsplit("/", 1)[-1]


def classify(chunks: list[Chunk], commands: set[int] | None = None, width: int | None = None,
             cells: dict[str, int] | None = None) -> list[Line]:
    """Every typed line that ended with Enter, with its kind. ``commands``: the first keys of the command lines, when
    a step finder already knows them (from hooks or from first-key marks); otherwise ``steps.typed_line`` finds them.
    ``width``: the terminal's columns, when known, so a command longer than a row is read back whole. ``cells``: in a
    scrubbed recording, how many columns the value behind each placeholder took (see ``_Rows``)."""
    commands = set(steps.typed_line(chunks)) if commands is None else set(commands)
    is_prompt = steps.prompt_test(chunks)
    xml = bool(chunks) and chunks[0].xml
    out: list[Line] = []
    prompt_widths: dict[str, int] = {}  # for _typed_line, in a scrubbed recording
    since_enter: list[str] = []  # output since the last Enter: what the screen line was built from
    full = hosting = False
    mux = False  # a screen or tmux session holds the terminal: what switches screens inside it is its own business
    app = False  # a program answered by the terminal as a full-screen one (an editor) has the screen
    marks = 0
    first: int | None = None
    # In Parser 0's XML a control key typed first at an empty line (Ctrl-R to search the history, for one) is an
    # empty chunk: Parser 0 took the character out. The line starts there, as it does in the raw recording.
    dropped: int | None = None
    keys, reply, echo = "", False, []
    back_at: tuple[int, int] | None = None
    back_key: int | None = None  # the first key typed after the prompt came back part way through a line
    running = ""  # the last command line
    last_kind = ""
    for i, c in enumerate(chunks):
        text = _text(c)
        if c.kind == "system_output":
            if _MUX_GONE.search(text):
                mux = False
            for m in _FULL_SCREEN.finditer(text):
                full, marks = m.group(1) == "h", 0
                mux = mux or (full and program_name(running) in MULTIPLEXERS)
                hosting = full and mux
                app = app and full
            if full and not hosting:
                marks += len(_PASTE_ON.findall(text))
                hosting = marks >= 2
            if first is None:
                since_enter.append(text)
                since_enter = since_enter[-40:]
                if dropped is not None and (is_prompt(text) or _PASTE_ON.search(text)):
                    dropped = None  # a prompt drawn again (after Ctrl-L, or Ctrl-D ended a shell): the key began nothing
            else:
                echo.append(text)
                if is_prompt(text) or _PASTE_ON.search(text):
                    back_at = (len(echo), len(keys))  # a prompt came back part way through the line: where, in both
                    back_key = None
            continue
        bare = _REPLY.sub("", text)
        if _FULL_SCREEN_REPLY.search(text):
            reply = True
        if not bare:
            if xml and not c.text and first is None and dropped is None:
                dropped = i
            continue  # only the terminal answering, or a key Parser 0 took out: nothing to read
        if first is None:
            first, keys, echo, back_at, back_key = (i if dropped is None else dropped), "", [], None, None
            dropped = None
        elif back_at is not None and back_key is None:
            back_key = i
        keys += bare
        if CTRL_C in bare or CTRL_D in bare:  # the line is given up, or the input ended: not a line
            first, keys, reply, echo, since_enter, back_at = None, "", False, [], [], None
            continue
        if CR not in bare and LF not in bare:
            continue
        before = since_enter
        shown = _screen_line(before, xml)
        now = _screen_line(before + echo, xml)  # the screen line when Enter was pressed: a program may have ended since
        line_text = typed(re.split(r"[\r\n]", keys)[0])
        recalled = bool(_RECALL.search(keys))
        seen = steps.visible("".join(echo))
        echoed = bool(line_text.strip()) and line_text.strip()[:3] in seen
        if reply:
            app = True
        elif _SHELL_PROMPT_END.search(shown):
            app = False  # back at a shell
        status = _status(now) or _status(shown)  # a pager's or editor's status line
        # the alternate screen alone is weak: a recording can start inside screen or tmux, which hold it for good.
        # A status line ending in % is not a zsh prompt.
        shell_look = (bool(_SHELL_PROMPT_END.search(shown)) and not status) or (not app and _paste_mark_is_a_prompt(before))
        if full and not hosting and shell_look and program_name(running) not in FULL_SCREEN_PROGRAMS:
            hosting = True  # a shell's prompt on the alternate screen: something there hosts a shell (an editor does not)
        # the program ended part way through the line (q in a pager) and the rest was typed at the shell
        # While a program still has the alternate screen the shell cannot be back (a "37%" in vim's ruler before a typed
        # ":q!" reads like a zsh prompt with a command after it).
        came_back = (bool(line_text.strip() or recalled) and not (full and not hosting)
                     and (any(is_prompt(t) or _PASTE_ON.search(t) for t in echo) or bool(_PROMPT_THEN_TEXT.match(now))))
        # an editor answered as one, the alternate screen with no shell on it, or a pager's or editor's status line
        in_full = (full and not hosting) or app or status
        at_shell = not in_full and (shell_look or is_prompt(shown))
        if in_full and not shell_look and not came_back:
            kind = "full_screen"  # even where a step finder marked a key: a status line ending in % reads like a prompt
        elif any(first <= k <= i for k in commands) or came_back or (last_kind == "command" and steps._PS2.fullmatch(shown.strip() + " ")):
            kind = "command"
        elif in_full:
            kind = "full_screen"
        elif _asks_secret(shown):
            kind = "secret"
        elif PROMPTS.search(shown):
            kind = "program"
        elif at_shell:
            kind = "command" if line_text.strip() or recalled else "empty"
        elif line_text.strip() and not echoed:
            kind = "secret"  # nothing typed was shown: input with echo off
        elif QUESTION.search(shown) and re.search(r"[A-Za-z]", shown):
            kind = "answer"
        elif running and program_name(running) in FULL_SCREEN_PROGRAMS:
            kind = "full_screen"  # typed before an editor or pager had drawn its screen: it reads the keys all the same
        elif running and line_text.strip() and program_name(running) not in INTERACTIVE:
            kind = "command"  # typed ahead while a command that reads nothing ran: the shell reads it when it is back
        else:
            kind = "program"
        drawn_before, drawn_after = before, echo  # what was printed up to the line's first key, and from then to Enter
        if kind == "command" and came_back and back_at is not None:
            # the command is what was typed after the prompt came back; what came before went to the program
            line_keys = keys[back_at[1]:]
            drawn_before, drawn_after = before + echo[:back_at[0]], echo[back_at[0]:]
            shown = _screen_line(before + echo[:back_at[0]], xml)
            now = _screen_line(before + echo, xml)
            line_text = typed(re.split(r"[\r\n]", line_keys)[0])
            keys = line_keys
            first = back_key if back_key is not None else first  # the command starts where the prompt came back
            echoed = bool(line_text.strip()) and line_text.strip()[:3] in steps.visible("".join(echo[back_at[0]:]))
        if kind == "command":
            if line_text.strip() and not re.search(r"[\x00-\x09\x0b-\x1f]", keys.rstrip("\r\n")):  # Tab completes: \x09
                running = line_text.strip()  # what was typed, when nothing was recalled, searched for or completed
            else:  # rebuilt from the screen: a recalled or completed line is only there
                late = [] if _ENDED.search("".join(drawn_after)) else _late_echo(chunks, i)  # the line not ended yet
                running = (_typed_line(drawn_before, drawn_after + late, xml, width, prompt_widths,
                                       "\x12" in keys or "\x13" in keys, cells)
                           or _SEARCH.sub("", (now[len(shown):] if now.startswith(shown) else now).strip()) or line_text)
            if not echoed and running:
                line_text = running
                echoed = True
        # never keep what was typed at a password prompt, or what was typed and not shown, whatever kind the line got
        hidden = kind == "secret" or _asks_secret(shown) or (bool(line_text.strip()) and not echoed and kind != "full_screen")
        out.append(Line(first, i, kind, shown.rstrip(), "" if kind in ("command", "empty") else running,
                        "" if hidden else line_text, reply, running if kind == "command" and not hidden else ""))
        last_kind = kind
        first, keys, reply, echo, since_enter, back_at = None, "", False, [], [], None
    return out


_LEFT_SHELL = re.compile(r"^\s*(?:exit|logout)\b")


def leaves(chunks: list[Chunk]) -> list[int]:
    """Where a shell was left with Ctrl-D at an empty prompt (an ssh session, ``su``, a shell started inside another).
    No line is typed, so ``classify`` has nothing for it, but the shell ended: a step of its own. In Parser 0's XML the
    key was taken out, so there it is an empty key at a prompt that the shell answers with ``exit`` or ``logout``.

    A prompt is one this recording's shell draws (``steps.prompt_test``), or a screen line that ends the way a shell's
    prompt does, as ``classify`` reads one: a shell on another host draws a prompt of its own."""
    is_prompt = steps.prompt_test(chunks)
    xml = bool(chunks) and chunks[0].xml
    out: list[int] = []
    drawn = False  # this recording's prompt was drawn and nothing has been typed at it yet
    since: list[str] = []  # what was printed since the last key: the screen line the next key is typed at

    def at_prompt() -> bool:
        line = _screen_line(since, xml) if since and not drawn else ""
        return drawn or (bool(_SHELL_PROMPT_END.search(line)) and not _status(line))

    for i, c in enumerate(chunks):
        if c.kind == "system_output":
            text = _text(c)
            since = (since + [text])[-40:]
            drawn = drawn or is_prompt(text)
            continue
        if c.xml and not c.text:
            shown = [_XML_LEFTOVER.sub("", steps.visible(_text(x))) for x in chunks[i + 1:i + 3] if x.kind == "system_output"]
            after = next((s for s in shown if s.strip()), "")
            if _LEFT_SHELL.match(after) and at_prompt():
                out.append(i)
                drawn, since = False, []
            continue
        bare = _REPLY.sub("", _text(c))
        if not bare:
            continue  # the terminal answering a program (busybox asks where the cursor is at every prompt): not a key
        if bare == CTRL_D and at_prompt():
            out.append(i)
        drawn, since = False, []
    return out


def inside(found: list[Line]) -> list[dict]:
    """Each command with what was typed into it while it ran: how many lines of each kind, and the lines typed at the
    program's own prompt. Lines before the first command, and blank lines at the shell, belong to no command."""
    out: list[dict] = []
    for line in found:
        if line.kind == "command":
            out.append({"first": line.first, "enter": line.enter, "command": line.command or line.text, "typed_into": dict.fromkeys(NOT_COMMANDS, 0),
                        "program_lines": []})
        elif line.kind != "empty" and out:
            out[-1]["typed_into"][line.kind] += 1
            if line.kind == "program" and line.text:
                out[-1]["program_lines"].append(line.text)
    return out


def describe(step: dict) -> str:
    """One line a reader can take in: what was typed into a command, secrets counted and never shown."""
    n = step["typed_into"]
    parts = []
    if n["program"]:
        parts.append(f"{n['program']} line{'s' if n['program'] > 1 else ''} typed at its own prompt")
    if n["answer"]:
        parts.append(f"{n['answer']} answer{'s' if n['answer'] > 1 else ''} to its questions")
    if n["secret"]:
        parts.append(f"{n['secret']} password{'s' if n['secret'] > 1 else ''} (not shown)")
    if step.get("screen"):  # model0.screens read what the keys did there
        parts.append(step["screen"]["done"])  # the command line beside it names the program
    elif n["full_screen"]:
        parts.append(f"{n['full_screen']} line{'s' if n['full_screen'] > 1 else ''} of keys in a full-screen program")
    return ", ".join(parts)


# --- scoring on the scripted sessions --------------------------------------------------------------------------------

def script_kind(scenario: str, item) -> str:
    """The kind of a line a scripted session typed into a program, from what the script was doing."""
    words = "".join(p for p in getattr(item, "parts", ()) if isinstance(p, str))
    if scenario == "questions":
        return "secret" if "horse" in words else "answer"
    if scenario in ("repl", "tools"):
        return "program"
    return "full_screen"  # pager_editor, mixed_day (vi), watching (top)


def truth_kinds(session, scenario_items) -> dict[int, str]:
    """For each truth row's last event, the kind it should get. Rows the hooks say nothing reliable about are left out:
    comment lines and lines with a leading space (commands to a person, skipped by the hooks), and terminal replies."""
    items = [x for x in scenario_items]
    out: dict[int, str] = {}
    k = 0
    for row in session.truth["lines"]:
        if row["where"] == "terminal reply":
            continue
        item = items[k] if k < len(items) else None
        k += 1
        end = row.get("end_chunk", row["chunk"])
        if row["where"] in ("shell", "nested shell"):
            how = row.get("how", "")
            if how in ("comment", "leading space") or row.get("unhooked"):
                continue
            if row.get("ran") or row["where"] == "nested shell":
                out[end] = "command"
            elif how in ("empty", "only spaces", "erased, then Enter"):
                out[end] = "empty"
        elif row["where"] == "program":
            out[end] = script_kind(session.truth["scenario"], item)
    return out


def confusion(pairs: list[tuple[str, str]]) -> dict:
    """{truth: {said: count}} and per-kind precision and recall."""
    table: dict[str, dict[str, int]] = {}
    for want, got in pairs:
        table.setdefault(want, {}).setdefault(got, 0)
        table[want][got] += 1
    per = {}
    for kind in KINDS:
        tp = table.get(kind, {}).get(kind, 0)
        said = sum(row.get(kind, 0) for row in table.values())
        real = sum(table.get(kind, {}).values())
        if said or real:
            per[kind] = {"lines": real, "said": said, "right": tp, "precision": round(tp / max(said, 1), 4),
                         "recall": round(tp / max(real, 1), 4)}
    return {"lines": len(pairs), "right": sum(a == b for a, b in pairs), "accuracy": round(sum(a == b for a, b in pairs) / max(len(pairs), 1), 4),
            "by_kind": per, "truth_by_said": {k: dict(sorted(v.items())) for k, v in sorted(table.items())}}


def score_set(set_dir: Path) -> dict:
    root = Path(__file__).resolve().parents[1] / "eval" / "step_set"
    if str(root) not in sys.path:
        sys.path.append(str(root))
    import scenarios  # noqa: PLC0415

    part = set_dir.name
    pairs, not_lines = [], 0
    for cast in sorted(set_dir.glob("*.cast")):
        session = steps.load(cast)
        family = "zsh" if session.truth["shell"].startswith("zsh") else "bash"
        items = scenarios.script(part, session.truth["scenario"], family)
        want = truth_kinds(session, items)
        got = {line.enter: line.kind for line in classify(session.chunks)}
        for end, kind in want.items():
            # the Enter of a row is its last key; a row a person ended without Enter (Ctrl-C, q) is not a line
            match = next((e for e in got if session.truth and abs(e - end) <= 1), None)
            if match is None:
                not_lines += 1
                continue
            pairs.append((kind, got[match]))
    return {"rows_with_no_line": not_lines, **confusion(pairs)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m model0.lines", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    show = sub.add_parser("show", help="print every typed line of a recording with its kind (secrets hidden)")
    show.add_argument("cast", type=Path, help="an asciicast recording with its input (.cast)")
    ev = sub.add_parser("eval", help="score the kinds on a folder of SYNTHETIC step recordings")
    ev.add_argument("set_dir", type=Path)
    ev.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.mode == "show":
        from model0.groups_data import raw_chunks

        found = classify(raw_chunks(args.cast))
        for line in found:
            what = "(not shown)" if not line.text and line.kind not in ("empty", "command") else line.text
            where = f"  into: {line.program[:40]}" if line.program else ""
            print(f"{line.kind:12s} {line.shown[-40:]!r:44s} {what[:60]}{where}")
        print()
        for step in inside(found):
            said = describe(step)
            if said:
                print(f"{step['command'][:50]:50s} {said}")
        return 0
    report = {"ticket": "KAN-153", "what": "the kind of every typed line against the scripted sessions' truth; counts only",
              "synthetic": True, "counts_as_result": False, "set": f"{args.set_dir.resolve().parent.name}/{args.set_dir.name}",
              **score_set(args.set_dir)}
    print(f"{report['lines']} lines, {report['right']} right ({report['accuracy']:.3f}); {report['rows_with_no_line']} truth rows had no line")
    for kind, s in report["by_kind"].items():
        print(f"  {kind:12s} {s['lines']:4d} lines, said {s['said']:4d}, right {s['right']:4d} | precision {s['precision']:.3f} recall {s['recall']:.3f}")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
