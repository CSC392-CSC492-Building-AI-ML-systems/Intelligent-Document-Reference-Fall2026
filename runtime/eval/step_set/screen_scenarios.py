"""What gets typed in the SYNTHETIC screen recordings (KAN-153): visits to full-screen programs where every
action is known. Data only, like ``scenarios.py``, whose actions, files and prompt themes it reuses.

A visit is the time a program such as ``vim``, ``less`` or ``htop`` holds the screen. Each ``Program`` action
here says what its keys do (``does``), and that list is the truth ``python -m model0.screens`` is scored against:

* ``("save", file)``: the file is written (``:wq``, Ctrl-O, ``C-x C-s``)
* ``("discard",)``: the program is left with changes that are not written
* ``("search", text)``: a search for ``text``
* ``("end",)``: a pager is moved to the end of what it shows
* ``("sort", by)``: a process list is sorted by ``memory``, ``cpu`` or ``time``
* ``("tree",)``: a process list is shown as a tree
* ``("kill", program)``: a signal is sent to a process running ``program``

The recorder also writes which files changed on disk, so a save is checked against the file itself.

Both parts were written on 2026-11-27 before any of ``model0.screens`` was. Do not change that reader to fit
``held_out/`` and then quote ``held_out/`` as held out.
"""

from __future__ import annotations

import scenarios as _steps
from scenarios import *  # noqa: F401,F403  (the recorder reads the action types, keys and FILES from this module)
from scenarios import BASH_THEMES, ENTER, ESC, GIT_SETUP, ZSH_THEMES, Pause, Raw, prog, sh

TITLE = "SYNTHETIC screens v1"
TRACK_FILES = True
SHELLS = {name: _steps.SHELLS[name] for name in ("bash5.0", "bash5.2", "zsh")}  # the ones in Dockerfile.screens
CTRL_O, CTRL_S, CTRL_W, CTRL_X = "\x0f", "\x13", "\x17", "\x18"
F3, F5, F9 = "\x1bOR", "\x1b[15~", "\x1b[20~"
ALT_GT = "\x1b>"  # M-> in emacs: the end of the buffer


def _save(name):
    return (("save", name),)


# -- the part the reader is shaped on --------------------------------------------------------------------


def vim_edits(family: str) -> list:
    return [
        sh("cd proj"),
        sh("vim todo.txt", until=""),  # a new file
        prog("i", end=""), prog("buy milk"), prog("call sam", end=""), prog(Raw(ESC), end=""),
        prog(":wq", back=True, does=_save("todo.txt")),
        sh("cat todo.txt"),
        sh("vim app.py", until=""),
        prog("/total", does=(("search", "total"),)), prog("cw", end=""), prog("sum", end=""), prog(Raw(ESC), end=""),
        prog(":w", does=_save("app.py")),
        prog("G", end=""), prog("dd", end=""),
        prog(":q!", back=True, does=(("discard",),)),
        sh("grep -c sum app.py"),
    ]


def vim_read_only(family: str) -> list:
    return [
        sh("cd proj"),
        sh("vim -R notes.txt", until=""),
        prog("G", end="", does=(("end",),)), prog("/item 40", does=(("search", "item 40"),)),
        prog(":q", back=True),
        sh("busybox vi list.txt", until=""),
        prog("i", end=""), prog("one"), prog("two", end=""), prog(Raw(ESC), end=""),
        prog(":wq", back=True, does=_save("list.txt")),
        sh("wc -l list.txt"),
    ]


def nano_edits(family: str) -> list:
    return [
        sh("cd proj"),
        sh("nano todo.txt", until=""),
        prog("buy milk"), prog("call sam", end=""),
        prog(Raw(CTRL_O), end=""), prog("", does=_save("todo.txt")),  # Ctrl-O asks for the file name: Enter keeps it
        prog(Raw(CTRL_X), end="", back=True),
        sh("nano notes.txt", until=""),
        prog("extra words", end=""),
        prog(Raw(CTRL_X), end=""), prog("n", end="", back=True, does=(("discard",),)),  # "Save modified buffer?" No
        sh("tail -1 notes.txt"),
    ]


def pagers(family: str) -> list:
    return [
        sh("cd proj"),
        sh("less notes.txt", until=""),
        prog(" ", end=""), prog("/line 60", does=(("search", "line 60"),)), prog("n", end=""),
        prog("G", end="", does=(("end",),)), prog("q", end="", back=True),
        sh("man less", until=""),
        prog("/search", does=(("search", "search"),)), prog(" ", end=""), prog("q", end="", back=True),
        sh("git log", until=""),  # git's pager: less without the alternate screen
        prog(" ", end=""), prog("q", end="", back=True),
        sh("git status"),
    ]


def process_lists(family: str) -> list:
    return [
        sh("cd proj"),
        sh("sleep 300 &"),
        sh("htop", until=""),
        prog(Pause(1.0), "M", end="", does=(("sort", "memory"),)),
        prog("/sleep", end=""), prog("", end=ENTER, does=(("search", "sleep"),)),  # Enter keeps the found row selected
        prog(Raw(F9), end=""), prog("", end=ENTER, does=(("kill", "sleep"),)),  # F9, then Enter sends SIGTERM
        prog(Pause(1.0), "q", end="", back=True),
        sh("kill -0 %1"),  # fails: the job is gone
        sh("top", until=""),
        prog(Pause(1.0), "P", end="", does=(("sort", "cpu"),)), prog(Pause(1.0), "q", end="", back=True),
        sh("echo done"),
    ]


def emacs_edits(family: str) -> list:
    return [
        sh("cd proj"),
        sh("emacs -nw notes.txt", until="notes.txt"),
        prog(Raw(ALT_GT), end="", does=(("end",),)), prog("line 81: added today", end=""),
        prog(Raw(CTRL_X + CTRL_S), end="", does=_save("notes.txt")),
        prog(Raw(CTRL_X + CTRL_C), end="", back=True),
        sh("tail -1 notes.txt"),
    ]


SCENARIOS: dict[str, tuple] = {  # name -> (what it is for, script, set-up command or "")
    "vim_edits": ("vim: a new file written, a change written, a change thrown away", vim_edits, ""),
    "vim_read_only": ("vim opened read-only and searched, then busybox vi writing a new file", vim_read_only, ""),
    "nano_edits": ("nano: a new file written with Ctrl-O, a change thrown away at Ctrl-X", nano_edits, ""),
    "pagers": ("less searched and read to the end, a man page, git's pager", pagers, GIT_SETUP),
    "process_lists": ("htop sorted, searched and a process killed; top sorted", process_lists, ""),
    "emacs_edits": ("emacs: a line added at the end and saved", emacs_edits, ""),
}

# -- the held-out part -------------------------------------------------------------------------------------
# Other keys for the same actions, and other files. Scored once, after the reader is written.


def vim_other_keys(family: str) -> list:
    return [
        sh("cd proj"),
        sh("vim shopping.txt", until=""),
        prog("i", end=""), prog("eggs"), prog("bread", end=""), prog(Raw(ESC), end=""),
        prog("ZZ", end="", back=True, does=_save("shopping.txt")),
        sh("vim notes.txt", until=""),
        prog(":30"), prog("x", end=""), prog(":q!", back=True, does=(("discard",),)),
        sh("ls"),
    ]


def nano_other_keys(family: str) -> list:
    return [
        sh("cd proj"),
        sh("nano notes.txt", until=""),
        prog(Raw(CTRL_W), end=""), prog("item 12", does=(("search", "item 12"),)),
        prog("!", end=""), prog(Raw(CTRL_S), end="", does=_save("notes.txt")),
        prog(Raw(CTRL_X), end="", back=True),
        sh("grep -c '!' notes.txt"),
    ]


def pager_other_keys(family: str) -> list:
    return [
        sh("cd proj"),
        sh("less README.md notes.txt", until=""),
        prog(":n", end=""), prog("G", end="", does=(("end",),)), prog("?item 5", does=(("search", "item 5"),)),
        prog("q", end="", back=True),
        sh("man nano", until=""),
        prog("G", end="", does=(("end",),)), prog("q", end="", back=True),
        sh("pwd"),
    ]


def htop_other_keys(family: str) -> list:
    return [
        sh("cd proj"),
        sh("sleep 200 &"),
        sh("htop", until=""),
        prog(Pause(1.0), "P", end="", does=(("sort", "cpu"),)),
        prog(Raw(F5), end="", does=(("tree",),)),
        prog(Raw(F3), end=""), prog("sleep", end=""), prog("", end=ENTER, does=(("search", "sleep"),)),
        prog("k", end=""), prog("", end=ENTER, does=(("kill", "sleep"),)),
        prog(Pause(1.0), "q", end="", back=True),
        sh("kill -0 %1"),
        sh("top", until=""),
        prog(Pause(1.0), "M", end="", does=(("sort", "memory"),)), prog(Pause(1.0), "q", end="", back=True),
        sh("date +%Y"),
    ]


def emacs_other_keys(family: str) -> list:
    return [
        sh("cd proj"),
        sh("emacs -nw todo.txt", until="todo.txt"),
        prog("write the report", end=""),
        prog(Raw(CTRL_X + CTRL_S), end="", does=_save("todo.txt")),
        prog(" today", end=""),
        prog(Raw(CTRL_X + CTRL_C), end=""),  # emacs asks "Save file ...? (y, n, ...)" at once: a wait for it would miss it
        prog(Pause(0.6), "n", end=""),
        prog(Pause(0.6), "yes", back=True, does=(("discard",),)),  # "Modified buffers exist; exit anyway? (yes or no)"
        sh("cat todo.txt"),
    ]


HELD_OUT: dict[str, tuple] = {
    "vim_other_keys": ("vim: ZZ writes a new file; a change at line 30 thrown away", vim_other_keys, ""),
    "nano_other_keys": ("nano: Ctrl-W search, a change written with Ctrl-S", nano_other_keys, ""),
    "pager_other_keys": ("less over two files, searched backwards; a man page read to the end", pager_other_keys, ""),
    "htop_other_keys": ("htop: CPU sort, tree, F3 search, k to kill; top by memory", htop_other_keys, ""),
    "emacs_other_keys": ("emacs: a new file saved, then a later change thrown away on the way out", emacs_other_keys, ""),
}

# -- the second held-out part ------------------------------------------------------------------------------
# Written on 2026-11-27 after the reader was changed to fix what ``held_out/`` showed, and recorded after that, so
# the reader is checked once more on keys and files it has not met. Scored once.


def vim_third_keys(family: str) -> list:
    return [
        sh("cd proj"),
        sh("vim plan.txt", until=""),
        prog("i", end=""), prog("first step", end=""), prog(Raw(ESC), end=""),
        prog(":x", back=True, does=_save("plan.txt")),
        sh("vim app.py", until=""),
        prog("dd", end=""), prog(":w app2.py", does=_save("app2.py")), prog("u", end=""), prog("dd", end=""),
        prog(":q!", back=True, does=(("discard",),)),
        sh("ls"),
    ]


def nano_third_keys(family: str) -> list:
    return [
        sh("cd proj"),
        sh("nano notes.txt", until=""),
        prog(Raw("\x0b"), end=""),  # Ctrl-K cuts the line
        prog(Raw(CTRL_X), end=""), prog("y", end=""),  # "Save modified buffer?" Yes
        prog("", back=True, does=_save("notes.txt")),  # Enter keeps the file name
        sh("head -1 notes.txt"),
    ]


def pager_third_keys(family: str) -> list:
    return [
        sh("cd proj"),
        sh("less notes.txt", until=""),
        prog(">", end="", does=(("end",),)), prog("?item 70", does=(("search", "item 70"),)), prog("q", end="", back=True),
        sh("man less", until=""),
        prog("/OPTIONS", does=(("search", "OPTIONS"),)), prog("G", end="", does=(("end",),)), prog("q", end="", back=True),
        sh("echo read"),
    ]


def htop_third_keys(family: str) -> list:
    return [
        sh("cd proj"),
        sh("sleep 250 &"),
        sh("htop", until=""),
        prog(Pause(1.0), "T", end="", does=(("sort", "time"),)), prog("t", end="", does=(("tree",),)),
        prog("/sleep", end=""), prog("", end=ENTER, does=(("search", "sleep"),)),
        prog(Raw(F9), end=""), prog("", end=ENTER, does=(("kill", "sleep"),)),
        prog(Pause(1.0), "q", end="", back=True),
        sh("kill -0 %1"),
        sh("top", until=""),
        prog(Pause(1.0), "T", end="", does=(("sort", "time"),)), prog(Pause(1.0), "q", end="", back=True),
        sh("echo done"),
    ]


def emacs_third_keys(family: str) -> list:
    return [
        sh("cd proj"),
        sh("emacs -nw notes.txt", until="notes.txt"),
        prog(Raw("\x13"), end=""), prog("item 7", end=""), prog("", end=ENTER, does=(("search", "item 7"),)),  # C-s
        prog(Raw("\x1b<"), end=""),  # M-<: back to the top
        prog(Raw(CTRL_X + "\x17"), end=""),  # C-x C-w asks for a file name
        prog(Raw("\x01\x0b"), end=""), prog("~/proj/copy.txt", does=_save("copy.txt")),  # C-a C-k clears the default
        prog(Raw(CTRL_X + CTRL_C), end="", back=True),
        sh("wc -l copy.txt"),
    ]


HELD_OUT_2: dict[str, tuple] = {
    "vim_third_keys": ("vim: :x writes a new file; :w to another name; a later change thrown away", vim_third_keys, ""),
    "nano_third_keys": ("nano: a cut line saved by answering Yes at Ctrl-X", nano_third_keys, ""),
    "pager_third_keys": ("less: > to the end, ? search back; man: / search then G", pager_third_keys, ""),
    "htop_third_keys": ("htop: time sort, tree, / search, F9 kill; top by time", htop_third_keys, ""),
    "emacs_third_keys": ("emacs: C-s search ended with Enter, C-x C-w to a new name", emacs_third_keys, ""),
}

# Two shells per part: these sessions are about the programs, not the prompt.
PARTS = ("tuned_on", "held_out", "held_out_2")
PART_SHELLS = {"tuned_on": ("bash5.2", "zsh"), "held_out": ("bash5.0", "zsh"), "held_out_2": ("bash5.2", "zsh")}


def scenarios(part: str) -> dict[str, tuple]:
    return {"tuned_on": SCENARIOS, "held_out": HELD_OUT, "held_out_2": HELD_OUT_2}[part]


def themes(part: str, family: str) -> dict[str, str]:
    return BASH_THEMES if family == "bash" else ZSH_THEMES


def script(part: str, name: str, family: str) -> list:
    return scenarios(part)[name][1](family) + [sh("exit", last=True)]


def theme_for(part: str, scenario: str, shell: str) -> str:
    names = list(themes(part, SHELLS[shell][0]))
    return names[(list(scenarios(part)).index(scenario) + list(SHELLS).index(shell) + (part == "held_out")) % len(names)]


def plan(part: str) -> list[tuple[str, str, str]]:
    return [(s, shell, theme_for(part, s, shell)) for s in scenarios(part) for shell in PART_SHELLS[part]]
