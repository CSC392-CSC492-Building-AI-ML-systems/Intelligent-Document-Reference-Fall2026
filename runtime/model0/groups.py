"""Which commands start a new activity? The grouper (KAN-153).

    python -m model0.groups show session.jsonl [--detail 0]            # from runtime/: a session's commands, grouped
    python -m model0.groups eval commands.jsonl --out report.json      # held-out scores on labelled recordings
    python -m model0.groups train commands.jsonl                       # rewrites groups_weights.json

A step is one command. A group is a run of commands that belong to one activity: look around a folder,
edit a file and commit it, retry a command with sudo. This module decides, once per command, whether it
starts a new group. It replaces the first baseline (``model0.grouper``), which did no better than calling
every command a start.

How it decides. A ridge logistic regression over about 100 facts about a command and the ones before it
(most of them are which kind of command followed which):

* the pause before it (people stop before they start something new);
* what kind of command it is, from a fixed list of ordinary programs (``cd`` moves, ``ls`` and ``cat`` look,
  ``emacs`` edits, ``git commit`` changes history, ``ssh`` goes elsewhere), and which kind came before;
* how like the previous commands it is: nearly the same line again (a retry, often with ``sudo`` added),
  the same program, the same file names;
* the stage of a job it belongs to (fetch, unpack, configure, build, install, check), whether the job moved on to a
  new stage, and the loop of a failed command, a package installed to fix it, and the command again;
* whether the previous command failed or ran long, and whether the host in the prompt changed;
* whether the previous command recorded a change (``git commit``) or left a shell on another host, and whether this
  one opens a shell on another host (v8);
* after a ``cd``, whether this command only looks around (``ls``, ``pwd``) or is the first work there (v10).

The task and step models also apply three rules of ``GROUP_LABEL_RULES.md``: a package installed to fix the step
before it, and that step run again, never start a group (rule 8, v5; see ``RULE_8``); the exit that ends the
recording continues the last group (rule 5 of the host moves, v7; see ``RULE_5``); and a login to another host starts
the task done there (rule 1 of the host moves, v8; see ``RULE_1``). The task model alone applies a fourth: an
``exit`` or ``logout`` never starts a task (rules 3 and 5 of the host moves, v10; see ``RULE_3``).

Nothing after the command is used, except whether the recording ended with it (``ended``), so the same answer can be
given live: for the last command, once the shell has closed. Standard library only.

A second stage (v9, the task model). The labelled recordings hold almost no shell left in the middle of a session (3),
so the weight of "the command before left a shell" could not be learned from them, and the first command back, a task
start by host rule 4 unless it carries on the same job, went unfound. The scripted sessions in
``data/samples/SYNTHETIC_sessions_v1`` have many. ``second_stage`` fits an extra weight for the facts in
``SECOND_STAGE`` on those sessions, with every other weight held as the labelled recordings set it, so nothing else
about the model moves. Fitting all the weights on the scripted sessions was tried and lowered the scores on the
labelled recordings (``runtime/README.md``, 6f and 6g).

Level of detail. The people who labelled the training recordings did not agree on how fine a group is: one
marked 41 of 44 commands, another 3 of 18. So each training recording gets its own offset while the
weights are fitted, and the weights learn what makes one command more of a start than another inside a
recording. ``detail`` is that offset at use: 0 is the average recording, positive makes more groups,
negative fewer. ``eval`` reports the score at 0 and the score when each recording is cut at its own
labeller's count, because the first depends on a labeller's habit that no model can see.

``groups_weights.json`` holds fact names and numbers and nothing from a recording. The labelled recordings
are not in git; ``model0.groups_data`` builds ``commands.jsonl`` from them (keep it under ``data/private/``).

What this does not show: that the groups are the ones a reader of the documentation wants (the labels are
one person's marks per recording, and the one session labelled twice got different marks), or how it does
outside bash sessions on a handful of machines.
"""

from __future__ import annotations

import argparse
import functools
import json
import math
import re
import sys
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from model0.grouper import fit
from model0.light import _solve

VERSION = "model0-groups-v10"  # v6 was a task offset, reverted (runtime/README.md, 6d)
WEIGHTS = Path(__file__).with_name("groups_weights.json")
# Which answer a model was fitted to. ``group``: the earlier teams' marks, one labeller per recording, each with
# their own level of detail. ``task`` and ``step``: one labeller's two levels over the same recordings (Claude,
# from GROUP_LABEL_RULES.md): a task is a stretch of work with one outcome, a step group one immediate purpose in it.
LABELS = ("group", "task", "step")
L2 = 1.0
L2_OFFSET = 0.3  # the per-recording offsets are held less tightly than the facts
# Rule 8 of GROUP_LABEL_RULES.md as a rule, for the task and step models (v5): a fix inside the step it fixes, and that
# step run again, never start a group. Every such command in the labels continues one (33 of 33), but the facts that
# find them fire together with older retry facts on the few training cases, so a fitted weight alone left the script
# case split. The earlier teams' marks follow their own convention and get no rule.
RULE_8 = -10.0
# Rule 5 of the host moves, for the same two models (v7): the exit, logout or Ctrl-D (``lines.leaves``, read as
# ``exit``) that ends the recording continues the last group. Every scripted session ends this way, but only 2 of the
# mentors' recordings do, so the fitted weights read a final exit like any exit, which shares its class with ssh, and
# called 63 of the 72 scripted ones a start. Only the caller knows the recording ended there (``ended``); a count of
# the shells opened is not enough, as a recording can begin on another host.
RULE_5 = -10.0
LEAVE = {"exit", "logout"}
# Rule 1 of the host moves, for the same two models (v8): the command that opens a shell on another host starts the
# task done there, unless it retries the one before it (rule 2). The labels have it 19 of the 20 times on the mentors'
# recordings (the other comes after two failed ``scp`` to that host) and every time in the scripted sessions, but
# ``ssh`` shares its class with ``exit`` and ``scp``, and only 5 of those 20 logins come after a session's first command.
RULE_1 = 10.0
SSH_OPTIONS_WITH_A_VALUE = set("bcDEeFIiJLlmOopQRSWw")  # ssh -p 2222 host: the 2222 is the option's
# The facts whose weight the scripted sessions add to (v9, the task model; see ``second_stage``): ones the labelled
# recordings have too few cases of. After a shell is left, the next command starts a task 42 of 45 times in the first
# four scripted parts; the labelled recordings have 3 such commands.
SECOND_STAGE = ("previous_left_a_shell",)
# Rules 3 and 5 of the host moves, for the task model only (v10): leaving a host is a step group inside that host's
# task, and the exit that ends a recording continues, so an exit or logout never starts a task. None of the 5 in the
# labelled recordings does, and none in the scripted sessions; the weights still called 6 of them a task start in the
# first five scripted parts.
RULE_3 = -10.0
# Step rule 1: cd, ls and pwd in a row are one group of getting somewhere and looking around. The class ``look`` also
# holds cat, grep and echo, which after a cd start the work there: in the labelled recordings ls or pwd after a cd
# starts a step group 0 of 59 times, any other command that is not a cd 39 of 43 times (v10).
AROUND = {"ls", "l", "ll", "la", "dir", "pwd", "tree"}

NAV = {"cd", "pushd", "popd"}
LOOK = {"ls", "l", "ll", "la", "dir", "cat", "less", "more", "head", "tail", "grep", "egrep", "rg", "find", "pwd", "file", "stat",
        "wc", "which", "whereis", "man", "tree", "du", "df", "echo", "diff", "history", "type", "id", "whoami", "date", "ps", "top",
        "htop", "env", "printenv", "xxd", "hexdump", "strings", "apt-cache", "locate", "lsblk", "mount", "ip", "ifconfig", "uname"}
EDIT = {"emacs", "vi", "vim", "nvim", "nano", "pico", "ed", "code", "gedit"}
PKG = {"apt", "apt-get", "aptitude", "dpkg", "pip", "pip3", "npm", "yarn", "pnpm", "gem", "brew", "conda", "dnf", "yum", "pacman", "snap"}
REMOTE = {"ssh", "scp", "sftp", "rsync", "mosh", "telnet", "screen", "tmux", "exit", "logout"}
FILEOP = {"cp", "mv", "rm", "mkdir", "rmdir", "touch", "chmod", "chown", "ln", "tar", "gzip", "gunzip", "zip", "unzip", "bzip2",
          "bunzip2", "xz", "dd", "mktemp", "tee", "zcat", "bzcat"}
RUN = {"make", "cmake", "ninja", "go", "cargo", "python", "python3", "node", "java", "javac", "gcc", "g++", "bash", "sh", "zsh",
       "docker", "kubectl", "systemctl", "service", "pytest", "curl", "wget"}
GIT_LOOK = {"status", "diff", "log", "show", "branch", "blame", "remote"}
WITH_SUBCOMMAND = {"git", "apt", "apt-get", "docker", "systemctl", "npm", "yarn", "go", "cargo", "pip", "pip3", "kubectl"}
KINDS = ("nav", "look", "edit", "vcs", "pkg", "remote", "fileop", "run", "other")
# The stage of a job a command belongs to, for jobs that go fetch, unpack, configure, build, install, check (v2).
# ``fix`` is installing a package the job turned out to need: it sits inside whatever stage failed.
OBTAIN = {"wget", "curl", "scp", "rsync"}
UNPACK = {"tar", "unzip", "gunzip", "bunzip2", "xz", "unxz"}
CONFIGURE = {"configure", "bootstrap", "cmake", "autoreconf", "autogen.sh", "meson", "setup-apkrepos"}
BUILD = {"make", "ninja", "gcc", "cc", "g++", "go", "cargo", "javac"}
INSTALLERS = {"apk", "apt", "apt-get", "pip", "pip3", "yarn", "npm", "dnf", "yum", "pacman", "brew"}
STAGES = ("obtain", "unpack", "configure", "build", "install", "fix", "verify")
GOES_TO = {"ssh", "slogin", "mosh", "telnet", "rsh"}  # commands that open a shell on another host (v3)
JOB_STEPS = ("configure", "build", "install")  # the steps of a job a missing package makes fail (v4)
PREFIXES = {"sudo", "time", "nohup", "command", "env", "exec"}
BAD = ("error", "denied", "not found", "no such", "fatal", "cannot", "can't", "failed", "invalid", "usage:", "unknown")
NOISE = ("unable to resolve host",)  # sudo prints this on a host with no name entry; the command still runs
MAX_OUTPUT_LINES = 40  # a longer output is a page of something, and a word like "error" in it says little
# the first baseline's facts, kept so the two can be scored on the same commands
BASELINE = frozenset({"pause_log", "pause_over_5s", "first", "position_log", "command_length_log", "same_program_as_previous",
                      "previous_output_lines_log", "previous_was_nav"})

_SEARCH = re.compile(r"^\(reverse-i-search\)`[^']*': ?")


@dataclass(frozen=True)
class Command:
    """One command, as much of it as a hook event or a recording gives."""

    command: str
    t: float  # when it was begun: the first key in a recording, the start of the command in a hook event
    t_end: float  # when its output ended
    t_enter: float | None = None  # when Enter was pressed, if that is known apart from ``t``
    output_lines: int = 0  # lines it printed, blank ones left out
    failed: bool = False
    host: str | None = None  # from the prompt, when there is one to read


def output_facts(output: str, exit_code: int | None = None) -> tuple[int, bool]:
    """(lines printed, did it fail). With no exit code, failure is read from the last lines of a short output."""
    lines = [line for line in output.splitlines() if line.strip()]
    if exit_code is not None:
        return len(lines), exit_code != 0
    told = [line for line in lines if not any(n in line for n in NOISE)]
    if len(told) > MAX_OUTPUT_LINES:
        return len(lines), False
    tail = " ".join(told[-4:]).lower()
    return len(lines), any(b in tail for b in BAD)


def from_events(events: list[dict]) -> list[Command]:
    """The command events of a session (``contracts.events``), in order."""
    out = []
    for e in events:
        if e.get("type") != "command":
            continue
        lines, failed = output_facts(e.get("output") or "", e.get("exit_code"))
        t = float(e["t"])
        end = e.get("t_end")
        out.append(Command(str(e.get("command", "")), t, float(end) if end is not None else t, None, lines, failed))
    return out


def _importers_more_of():
    """The importer's test for a line typed at a continuation prompt (``capture.live.importer.more_of``), or None where
    ``capture/`` is not next to ``runtime/``. The mirror of the importer's ``_model0``."""
    try:
        root = str(Path(__file__).resolve().parents[2])
        if root not in sys.path:
            sys.path.append(root)
        from capture.live.importer import more_of
    except Exception:  # noqa: BLE001  (runtime/ on its own: every command line is a step)
        return None
    return more_of


def from_chunks(chunks: list) -> list[tuple[int, Command]]:
    """The steps of a recording (``model0.prompt.Chunk``s, raw or Parser 0 XML) as Model 0 finds them, each with the
    chunk its first key is in: every command line (``lines.classify``) and every shell left with Ctrl-D
    (``lines.leaves``, as ``exit``). A step's output runs to the next step's first key.

    A line typed at a continuation prompt (a loop, a heredoc, a ``\\`` at the end) is more of the command above, not a
    step of its own: the same reading as the importer's (``capture.live.importer.more_of``), when ``capture/`` is next
    to ``runtime/``."""
    from model0 import lines as line_reader  # imported here: the line reader and groups_data import this module
    from model0.groups_data import _times, host_of, visible

    more_of = _importers_more_of()
    found: list[tuple] = []  # (first key, Enter, text, prompt, the lines typed so far)
    for ln in line_reader.classify(chunks):
        if ln.kind != "command":
            continue
        text = ln.command or ln.text
        if more_of is not None and found and more_of(found[-1][4], found[-1][3], ln.shown):
            first, _, joined, shown, typed = found[-1]
            found[-1] = (first, ln.enter, joined + "\n" + text, shown, typed + [text])
            continue
        found.append((ln.first, ln.enter, text, ln.shown, [text]))
    found += [(i, i, "exit", None, []) for i in line_reader.leaves(chunks)]  # no prompt line: typed where the step before was
    found.sort(key=lambda f: f[0])
    out = []
    for k, (first, enter, text, shown, _) in enumerate(found):
        until = found[k + 1][0] if k + 1 < len(found) else len(chunks)
        lines_out, failed = output_facts(visible("".join(c.text for c in chunks[enter + 1:until] if c.kind == "system_output")))
        times = _times(chunks, first, enter, until)
        host = host_of(shown + " ") if shown is not None else (out[-1][1].host if out else None)
        out.append((first, Command(" ".join(text.split()), times["t"], times["t_end"], times["t_enter"], lines_out, failed, host)))
    return out


# The helpers below read one command line and nothing else, and ``facts`` asks them about the same lines again and
# again (each command, then as the one before the next, and in every look back): their answers are kept (KAN-178).
_CACHE = 65536  # command lines remembered per helper


@functools.lru_cache(maxsize=_CACHE)
def tidy(command: str) -> str:
    return " ".join(_SEARCH.sub("", command).split())


@functools.lru_cache(maxsize=_CACHE)
def _words(command: str) -> tuple[str, ...]:
    out = tidy(command).split()
    while out and (out[0] in PREFIXES or (out[0].startswith("-") and len(out) > 1) or ("=" in out[0] and not out[0].startswith(("./", "/")))):
        out = out[1:]
    return tuple(out)


def words(command: str) -> list[str]:
    """The command's words without ``sudo``, ``time`` and the like, their flags and ``NAME=value`` settings."""
    return list(_words(command))


@functools.lru_cache(maxsize=_CACHE)
def program(command: str) -> tuple[str, str]:
    """(program, subcommand): ``sudo git add x`` is ("git", "add")."""
    w = words(command)
    if not w:
        return "", ""
    prog = w[0].rsplit("/", 1)[-1].lower()
    sub = next((x for x in w[1:] if not x.startswith("-")), "") if prog in WITH_SUBCOMMAND else ""
    return prog, sub.lower()


@functools.lru_cache(maxsize=_CACHE)
def kind(command: str) -> str:
    """One of ``KINDS``."""
    prog, sub = program(command)
    w = words(command)
    if not prog:
        return "other"
    if prog in NAV:
        return "nav"
    if prog == "git":
        return "look" if sub in GIT_LOOK else "vcs"
    if prog in ("svn", "hg"):
        return "vcs"
    if prog in ("apt", "apt-get") and sub in ("search", "show", "list", "policy"):
        return "look"
    if prog == "dpkg" and any(x in ("-l", "-L", "-s", "--list") for x in w[1:]):
        return "look"
    for name, group in (("look", LOOK), ("edit", EDIT), ("pkg", PKG), ("remote", REMOTE), ("fileop", FILEOP), ("run", RUN)):
        if prog in group:
            return name
    if w[0].startswith(("./", "/")) or prog.endswith((".sh", ".py")):
        return "run"
    return "other"


@functools.lru_cache(maxsize=_CACHE)
def stage(command: str) -> str | None:
    """One of ``STAGES``, or None for a command that belongs to no stage of a job."""
    w = words(command)
    if not w:
        return None
    prog, sub = program(command)
    prog = prog.removeprefix("./")
    if prog in OBTAIN or (prog == "git" and sub == "clone"):
        return "obtain"
    if prog in UNPACK:
        return "unpack"
    if prog in CONFIGURE:
        return "configure"
    if prog == "make":
        return "install" if "install" in w[1:] else "build"
    if prog in BUILD:
        return "build"
    if prog in INSTALLERS:
        return "fix"
    if prog == "which" or any(x in ("--version", "-V", "--help") for x in w[1:]):
        return "verify"
    return None


def fixes_a_job(texts: list[str], k: int, failed: list[bool] | None = None) -> bool:
    """Command ``k`` (of these command lines) installs something straight after a configure, build or install step, or
    after a run of such installs: what the job turned out to need (v4). With ``failed`` (one flag per line), an install
    straight after any command that failed counts too, such as a script that wants a module (v5). Rule 8 of
    ``GROUP_LABEL_RULES.md`` keeps it in the failed step's group."""
    if stage(texts[k]) != "fix":
        return False
    j = k - 1
    while j >= 0 and stage(texts[j]) == "fix":
        j -= 1
    return j >= 0 and (stage(texts[j]) in JOB_STEPS or (failed is not None and failed[j]))


def retries_the_fixed_step(texts: list[str], k: int, failed: list[bool] | None = None) -> bool:
    """Command ``k`` runs again the step a run of fixes just before it was for: configure, install what it lacked,
    configure again; or run a script, install the module it wanted, run the script again. Rule 8 of
    ``GROUP_LABEL_RULES.md`` keeps it in that step's group (v5)."""
    if k < 2 or not fixes_a_job(texts, k - 1, failed):
        return False
    j = k - 1
    while j >= 0 and stage(texts[j]) == "fix":
        j -= 1
    return alike(texts[k], texts[j]) >= 0.8


def opens_a_shell_elsewhere(commands: list[Command], k: int) -> bool:
    """Command ``k`` opens a shell on another host (v8): ``ssh`` (``slogin``, ``rsh``) with a host and no command to run
    there, or ``mosh`` or ``telnet``; and not a retry of a login just before it that failed or was nearly the same
    line (rule 2 of the host moves)."""
    c = commands[k]
    prog = program(c.command)[0]
    if prog not in GOES_TO:
        return False
    if prog in ("ssh", "slogin", "rsh"):
        rest, skip = [], False
        for w in words(c.command)[1:]:
            if skip:
                skip = False
            elif w.startswith("-"):
                skip = len(w) == 2 and w[1] in SSH_OPTIONS_WITH_A_VALUE
            else:
                rest.append(w)
        if len(rest) != 1:
            return False  # no host, or a command to run there: ssh host uptime
    p = commands[k - 1] if k else None
    return not (p is not None and program(p.command)[0] in GOES_TO and (p.failed or alike(c.command, p.command) >= 0.8))


def subjects(command: str) -> set[str]:
    """What the command is about: its argument words, with paths split into their parts."""
    return set(_subjects(command))


@functools.lru_cache(maxsize=_CACHE)
def _subjects(command: str) -> frozenset[str]:
    out = set()
    for w in _words(command)[1:]:
        if w.startswith("-"):
            continue
        for part in re.split(r"[/=:,]", w):
            part = part.strip("'\"`.*")
            if len(part) > 1:
                out.add(part.lower())
    return frozenset(out)


def alike(a: str, b: str) -> float:
    """0 to 1: how much of the two command lines is the same text, ``sudo`` aside."""
    a, b = " ".join(words(a)), " ".join(words(b))
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _overlap(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


class _Prefix:
    """What ``facts`` needs to know about the commands before command ``k``, kept up to date as ``k`` goes up one at
    a time (``Model.scores``), instead of read again from the start for every ``k`` (KAN-178)."""

    def __init__(self, commands: list[Command]) -> None:
        self.texts = [q.command for q in commands]
        self.failed = [q.failed for q in commands]
        self.seen: set[str] = set()  # the subjects of every command before k
        self.job: str | None = None  # the stage of the last command before k that has one other than "fix"

    def passed(self, command: str) -> None:
        """Command ``k`` has been read: it is now one of those before ``k + 1``."""
        self.seen |= _subjects(command)
        at = stage(command)
        if at not in (None, "fix"):
            self.job = at


def facts(commands: list[Command], k: int, prefix: _Prefix | None = None) -> dict[str, float]:
    """Command ``k`` as named numbers. Only it and the commands before it are read. ``prefix`` is what ``scores``
    knows of the commands before ``k``; without it they are read again here, which gives the same numbers."""
    c, p = commands[k], commands[k - 1] if k else None
    mine, what = kind(c.command), _subjects(c.command)
    pause = max(c.t - p.t_end, 0.0) if p else 0.0
    f = {"bias": 1.0, "pause_log": math.log1p(pause), "pause_over_5s": float(pause > 5), "pause_over_30s": float(pause > 30),
         "pause_over_2min": float(pause > 120), "first": float(p is None), "position_log": math.log1p(k), "class_" + mine: 1.0,
         "command_length_log": math.log1p(len(tidy(c.command)))}
    if p is not None:
        before = kind(p.command)
        same = alike(c.command, p.command)
        moved = c.host is not None and p.host is not None and c.host != p.host
        went = program(p.command)[0] in GOES_TO
        recent = commands[max(0, k - 3):k]
        f.update({
            "similar_to_previous": same, "near_repeat_of_previous": float(same >= 0.8),
            "same_program_as_previous": float(program(c.command)[0] == program(p.command)[0] != ""),
            "same_class_as_previous": float(mine == before),
            "sudo_added": float(tidy(c.command).split()[:1] == ["sudo"] and tidy(p.command).split()[:1] != ["sudo"] and same >= 0.8),
            "similar_to_recent": max(alike(c.command, q.command) for q in recent),
            "shares_words_with_previous": _overlap(what, _subjects(p.command)),
            "shares_words_with_recent": _overlap(what, set().union(*(_subjects(q.command) for q in recent))),
            "previous_failed": float(p.failed), "previous_output_lines_log": math.log1p(p.output_lines),
            "previous_ran_long": float(p.t_end - (p.t if p.t_enter is None else p.t_enter) > 30),
            "previous_was_nav": float(before == "nav"), "look_after_nav": float(before == "nav" and mine == "look"),
            "nav_after_nav": float(before == "nav" and mine == "nav"), "nav_after_work": float(mine == "nav" and before != "nav"),
            "commit_after_add": float(program(c.command) == ("git", "commit") and program(p.command)[0] == "git"),
            "previous_was_edit": float(before == "edit"), "previous_was_look": float(before == "look"),
            # the host in the prompt changed: after a command that goes there (ssh), that command already started
            # the work there; any other way (a shell left, a screen window switched) it is news (v3)
            "host_changed": float(moved and not went), "host_changed_by_previous": float(moved and went),
            "pair_" + before + ">" + mine: 1.0,
            # what often ends a task (v8): a change recorded, a shell on another host left (exit, logout, Ctrl-D)
            "previous_was_commit": float(program(p.command) == ("git", "commit")),
            "previous_left_a_shell": float(program(p.command)[0] in LEAVE),
            # after a cd: looking around there, or the first work there (v10; see AROUND)
            "looks_around_after_nav": float(before == "nav" and program(c.command)[0] in AROUND),
            "work_after_nav": float(before == "nav" and mine != "nav" and program(c.command)[0] not in AROUND),
        })
    f["opens_a_shell_elsewhere"] = float(opens_a_shell_elsewhere(commands, k))  # see RULE_1
    if prefix is not None:
        seen = prefix.seen
    else:
        seen = set().union(*(_subjects(q.command) for q in commands[:k])) if k else set()
    f["new_words"] = len(what - seen) / len(what) if what else 0.0
    f["no_arguments"] = float(not what)
    at = stage(c.command)
    if at:
        f["stage_" + at] = 1.0
    if p is not None:
        was = stage(p.command)
        # the same line as one of the three commands before the previous one: configure, install what it lacked, configure again
        back = max((alike(c.command, q.command) for q in commands[max(0, k - 4):k - 1]), default=0.0)
        if prefix is not None:
            # fixes_a_job and retries_the_fixed_step read no line after k, so the whole list gives what commands[:k + 1] gives
            job, texts, failed = prefix.job, prefix.texts, prefix.failed
        else:
            job = next((x for x in (stage(q.command) for q in reversed(commands[:k])) if x not in (None, "fix")), None)
            texts, failed = [q.command for q in commands[:k + 1]], [q.failed for q in commands[:k + 1]]
        f.update({"stage_changed": float(at is not None and was is not None and at != was),
                  "same_stage_as_previous": float(at is not None and at == was),
                  "fix_after_a_failure": float(at == "fix" and p.failed),
                  "returns_to_an_earlier_command": float(back >= 0.8),
                  "retry_after_a_fix": float(back >= 0.8 and was == "fix"),
                  "new_stage_of_the_job": float(at not in (None, "fix") and job is not None and at != job),
                  "fix_inside_a_job": float(at == "fix" and fixes_a_job(texts, k, failed)),
                  "retry_of_the_fixed_step": float(retries_the_fixed_step(texts, k, failed))})
    return f


def all_names() -> list[str]:
    """Every fact name ``facts`` can give, in a fixed order."""
    scalar = ["bias", "pause_log", "pause_over_5s", "pause_over_30s", "pause_over_2min", "first", "position_log", "command_length_log",
              "similar_to_previous", "near_repeat_of_previous", "same_program_as_previous", "same_class_as_previous", "sudo_added",
              "similar_to_recent", "shares_words_with_previous", "shares_words_with_recent", "previous_failed",
              "previous_output_lines_log", "previous_ran_long", "previous_was_nav", "look_after_nav", "nav_after_nav", "nav_after_work",
              "commit_after_add", "previous_was_edit", "previous_was_look", "host_changed", "host_changed_by_previous", "new_words",
              "no_arguments", "previous_was_commit", "previous_left_a_shell", "opens_a_shell_elsewhere", "looks_around_after_nav",
              "work_after_nav"]
    job = ["stage_changed", "same_stage_as_previous", "fix_after_a_failure", "returns_to_an_earlier_command", "retry_after_a_fix",
           "new_stage_of_the_job", "fix_inside_a_job", "retry_of_the_fixed_step"] + ["stage_" + a for a in STAGES]
    return scalar + ["class_" + a for a in KINDS] + ["pair_" + a + ">" + b for a in KINDS for b in KINDS] + job


@dataclass(frozen=True)
class Model:
    weights: dict[str, float]
    rules: bool = False  # apply rules of the label rules: see RULE_8, RULE_5 and RULE_1
    task: bool = False  # the task model: an exit never starts a task, see RULE_3

    def scores(self, commands: list[Command], detail: float = 0.0, ended: bool = False) -> list[float]:
        """Log-odds that each command starts a group. Above 0 is a start. ``ended``: the recording ended with the
        last of ``commands`` (a finished recording, or a live one whose shell has closed)."""
        out = []
        prefix = _Prefix(commands)
        for k in range(len(commands)):
            f = facts(commands, k, prefix)
            prefix.passed(commands[k].command)
            z = sum(self.weights.get(n, 0.0) * v for n, v in f.items()) + detail
            if self.rules and (f.get("fix_inside_a_job") or f.get("retry_of_the_fixed_step")):
                z = min(z, RULE_8)
            if self.rules and f.get("opens_a_shell_elsewhere"):
                z = max(z, RULE_1)
            if self.task and program(commands[k].command)[0] in LEAVE:
                z = min(z, RULE_3)
            out.append(z)
        if self.rules and ended and len(out) > 1 and program(commands[-1].command)[0] in LEAVE:
            out[-1] = min(out[-1], RULE_5)
        return out

    def starts(self, commands: list[Command], detail: float = 0.0, ended: bool = False) -> list[bool]:
        out = [z >= 0 for z in self.scores(commands, detail, ended)]
        if out:
            out[0] = True  # the first command always starts the first group
        return out


def weights_for(label: str) -> Path:
    """The weights file for one of ``LABELS``."""
    if label not in LABELS:
        raise ValueError(f"label must be one of {LABELS}, got {label!r}")
    return WEIGHTS if label == "group" else WEIGHTS.with_name(f"groups_weights_{label}.json")


def as_command(row: dict) -> Command:
    """A ``Command`` from one row of ``commands.jsonl``; the answers in the row are left out."""
    return Command(**{k: v for k, v in row.items() if k not in LABELS and k != "mentor_goal"})


def load(path: Path = WEIGHTS) -> Model:
    data = json.loads(path.read_text(encoding="utf-8"))
    return Model({str(n): float(v) for n, v in data["weights"].items()}, data.get("label") in ("task", "step"),
                 data.get("label") == "task")


def train(recordings: list[list[Command]], labels: list[list[bool]], use: frozenset[str] | None = None, own_offsets: bool = True,
          rules: bool = False, task: bool = False) -> Model:
    """Fit on labelled recordings. ``use`` keeps only those facts (the baseline's); ``own_offsets`` gives each
    recording its own offset while fitting. The offsets sum to zero at the best fit (the bias is not penalised), so
    the bias that is kept is the average recording's level of detail. ``rules``: see ``RULE_8`` and ``RULE_5``;
    ``task``: see ``RULE_3``."""
    keep = lambda f: {n: v for n, v in f.items() if use is None or n in use or n == "bias"}  # noqa: E731
    table = [[keep(facts(rec, k)) for k in range(len(rec))] for rec in recordings]
    names = [n for n in all_names() if any(n in f for rows in table for f in rows)]
    col = {n: j for j, n in enumerate(names)}
    scale = math.sqrt(L2 / L2_OFFSET)  # a column scaled up is penalised less
    rows, gold = [], []
    for r, rec in enumerate(table):
        for f in rec:
            row = [(col[n], v) for n, v in f.items() if v]
            if own_offsets:
                row.append((len(names) + r, scale))
            rows.append(row)
        gold += labels[r]
    w = fit(rows, gold, len(names) + (len(recordings) if own_offsets else 0), L2)
    return Model(dict(zip(names, w[:len(names)])), rules, task)


def second_stage(model: Model, recordings: list[list[Command]], labels: list[list[bool]],
                 names: tuple[str, ...] = SECOND_STAGE) -> dict[str, float]:
    """What to add to the weights of ``names``, fitted on these recordings with ``model``'s score held fixed (v9).

    A ridge logistic regression over those facts alone, with the first-stage score as an offset. A bias is fitted too
    and thrown away, so the level of detail stays the one the first stage learned. Left out of the fit: each
    recording's first command (always a start) and commands a rule decides. Each Newton step is halved until the loss
    falls: with a few dozen cases of a fact and a far-off offset, a full step overshoots and the fit never settles."""
    xs, ys, offsets = [], [], []
    for rec, gold in zip(recordings, labels):
        z = model.scores(rec, ended=True)
        for k in range(1, len(rec)):
            if abs(z[k]) >= min(abs(RULE_8), abs(RULE_5), abs(RULE_1), abs(RULE_3)):
                continue
            f = facts(rec, k)
            xs.append([1.0] + [f.get(n, 0.0) for n in names])
            ys.append(float(gold[k]))
            offsets.append(z[k])

    def loss(w: list[float]) -> float:
        total = 0.5 * L2 * sum(v * v for v in w[1:])
        for x, y, o in zip(xs, ys, offsets):
            z = max(min(o + sum(a * b for a, b in zip(w, x)), 40.0), -40.0)
            total += math.log1p(math.exp(z)) - y * z
        return total

    w = [0.0] * (len(names) + 1)
    for _ in range(100):
        grad = [0.0] + [L2 * v for v in w[1:]]
        hess = [[(L2 if i == j and i else 1e-9 if i == j else 0.0) for j in range(len(w))] for i in range(len(w))]
        for x, y, o in zip(xs, ys, offsets):
            p = 1.0 / (1.0 + math.exp(-max(min(o + sum(a * b for a, b in zip(w, x)), 40.0), -40.0)))
            s = max(p * (1.0 - p), 1e-9)
            for i, xi in enumerate(x):
                if xi:
                    grad[i] += (p - y) * xi
                    for j, xj in enumerate(x):
                        if xj:
                            hess[i][j] += s * xi * xj
        step = _solve(hess, grad)
        before, t = loss(w), 1.0
        while t > 1e-6 and loss([a - t * b for a, b in zip(w, step)]) > before:
            t /= 2
        w = [a - t * b for a, b in zip(w, step)]
        if max(abs(t * v) for v in step) < 1e-7:
            break
    return dict(zip(names, w[1:]))


def with_second_stage(model: Model, recordings: list[list[Command]], labels: list[list[bool]]) -> Model:
    """``model`` with the second stage's weights added in."""
    extra = second_stage(model, recordings, labels)
    return Model({**model.weights, **{n: model.weights.get(n, 0.0) + v for n, v in extra.items()}}, model.rules, model.task)


def scripted_sessions(folders: list[Path], label: str) -> tuple[list[list[Command]], list[list[bool]]]:
    """The commands of the scripted sessions in these folders (parts of ``SYNTHETIC_sessions_v1``) as Model 0 finds
    them, and the script's answer for each: a task start (``T``) for ``task``, a task or step-group start for ``step``."""
    from model0 import steps  # imported here: steps and its readers import this module

    keep = ("T",) if label == "task" else ("T", "s")
    recordings, labels = [], []
    for folder in folders:
        for cast in sorted(Path(folder).glob("*.cast")):
            s = steps.load(cast)
            marks = {r["chunk"]: r.get("mark") for r in s.truth["lines"]}
            found = from_chunks(s.chunks)
            recordings.append([c for _, c in found])
            labels.append([marks.get(i) in keep for i, _ in found])
    return recordings, labels


def auc(scores: list[float], gold: list[bool]) -> float | None:
    """The chance that a start is scored above a non-start; None when a recording has only one of the two."""
    yes = [s for s, g in zip(scores, gold) if g]
    no = [s for s, g in zip(scores, gold) if not g]
    if not yes or not no:
        return None
    return sum((a > b) + 0.5 * (a == b) for a in yes for b in no) / (len(yes) * len(no))


def summary(results: list[tuple[list[float], list[bool]]]) -> dict:
    """Counts over held-out recordings, each a (scores, labels) pair."""
    scores = [z for s, _ in results for z in s]
    gold = [g for _, g in results for g in g]
    said = [z >= 0 for z in scores]
    tp = sum(a and b for a, b in zip(said, gold))
    precision, recall = tp / max(sum(said), 1), tp / max(sum(gold), 1)
    ranked = [(auc(s, g), len(g)) for s, g in results if min(sum(g), len(g) - sum(g)) >= 2]
    at_count = 0
    for s, g in results:  # mark as many commands as this recording's labeller did, the highest-scored first
        top = set(sorted(range(len(s)), key=lambda i: -s[i])[:sum(g)])
        at_count += sum((i in top) == g[i] for i in range(len(g)))
    n = max(len(gold), 1)
    every = sum(gold) / n
    return {
        "recordings": len(results), "commands": len(gold), "group_starts": sum(gold), "said_yes": sum(said), "right": tp,
        "accuracy": round(sum(a == b for a, b in zip(said, gold)) / n, 4),
        "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(2 * precision * recall / max(precision + recall, 1e-9), 4),
        "majority_answer_accuracy": round(max(every, 1 - every), 4),
        "every_command_f1": round(2 * every / (every + 1), 4) if gold else 0.0,
        "ranking_inside_a_recording": {"recordings": len(ranked), "mean_auc": round(sum(a for a, _ in ranked) / max(len(ranked), 1), 4)},
        "accuracy_at_the_labellers_count": round(at_count / n, 4),
    }


def agreement(data: list[dict], a: str, b: str) -> dict:
    """How often two label fields give the same answer for a command, and Cohen's kappa (0 is chance, 1 is the same)."""
    pairs = [(bool(c[a]), bool(c[b])) for d in data for c in d["commands"]]
    n = max(len(pairs), 1)
    same = sum(x == y for x, y in pairs) / n
    pa, pb = sum(x for x, _ in pairs) / n, sum(y for _, y in pairs) / n
    chance = pa * pb + (1 - pa) * (1 - pb)
    return {"commands": len(pairs), a + "_starts": sum(x for x, _ in pairs), b + "_starts": sum(y for _, y in pairs),
            "same_answer": round(same, 4), "kappa": round((same - chance) / max(1 - chance, 1e-9), 4)}


def evaluate(data: list[dict], label: str = "group", scripted: tuple[list, list] | None = None) -> dict:
    """``data``: one dict per recording with ``part`` (dev or test), ``session``, ``source`` and ``commands`` (each a
    ``Command``'s fields and the answers: ``group``, and ``task`` and ``step`` when they were labelled). ``label``
    picks the answer to learn. Dev is scored leaving one session out at a time; test is scored once by the model
    fitted on all of dev. ``scripted``: recordings and answers (``scripted_sessions``) for the second stage, which is
    then fitted after every first-stage fit."""
    second = (lambda m: with_second_stage(m, *scripted)) if scripted else (lambda m: m)  # noqa: E731
    recs = [[as_command(c) for c in d["commands"]] for d in data]
    gold = [[bool(c.get(label)) for c in d["commands"]] for d in data]
    dev = [r for r, d in enumerate(data) if d["part"] == "dev"]
    test = [r for r, d in enumerate(data) if d["part"] == "test"]
    # the mentors' layered sessions carry tasks and step groups but none of the earlier teams' marks
    layered = [r for r, d in enumerate(data) if d["part"] == "layered"] if label != "group" else []
    out: dict = {"dev": {"recordings": len(dev), "commands": sum(len(recs[r]) for r in dev)},
                 "test": {"recordings": len(test), "commands": sum(len(recs[r]) for r in test)}}
    if layered:
        out["layered"] = {"recordings": len(layered), "commands": sum(len(recs[r]) for r in layered)}
    for name, use, own in (("groups", None, True), ("first_baselines_facts", BASELINE, False)):
        rule = name == "groups" and label != "group"
        held = {}
        for session in dict.fromkeys(data[r]["session"] for r in dev + layered):
            rest = [r for r in dev + layered if data[r]["session"] != session]
            model = train([recs[r] for r in rest], [gold[r] for r in rest], use, own, rule, rule and label == "task")
            model = second(model) if name == "groups" else model
            for r in dev + layered:
                if data[r]["session"] == session:
                    held[r] = (model.scores(recs[r], ended=True), gold[r])
        out["dev"][name] = summary([held[r] for r in dev if recs[r]])
        if layered:
            out["layered"][name] = summary([held[r] for r in layered if recs[r]])
            if name == "groups":  # the same scores against the mentors' own goal and subgoal starts
                theirs = [[bool(c.get("mentor_goal")) for c in data[r]["commands"]] for r in layered]
                out["layered"]["groups_against_the_mentors_goals"] = summary([(held[r][0], g) for r, g in zip(layered, theirs)])
        model = train([recs[r] for r in dev + layered], [gold[r] for r in dev + layered], use, own, rule, rule and label == "task")
        model = second(model) if name == "groups" else model
        scored = {r: (model.scores(recs[r], ended=True), gold[r]) for r in test}
        out["test"][name] = summary([scored[r] for r in test if recs[r]])
        if name == "groups":
            for source in sorted({d["source"] for d in data}):
                out["test"]["groups_on_" + source] = summary([scored[r] for r in test if recs[r] and data[r]["source"] == source])
    return out


def read_commands(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _show(args: argparse.Namespace) -> int:
    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.append(root)
    from contracts.events import read_session

    _, events = read_session(args.session)
    commands = from_events(events)
    if not commands:
        print(f"no command events in {args.session}", file=sys.stderr)
        return 2
    model = load(args.weights or weights_for(args.label))
    group = 0
    for c, start, z in zip(commands, model.starts(commands, args.detail, ended=True), model.scores(commands, args.detail, ended=True)):
        group += start
        print(f"{'group ' + str(group) if start else '':9s} {z:+5.1f}  {tidy(c.command)[:100]}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m model0.groups", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    show = sub.add_parser("show", help="print a session's commands with the groups they fall into")
    show.add_argument("session", type=Path, help="a session file (contracts/events.py), e.g. from python -m capture.live import")
    show.add_argument("--detail", type=float, default=0.0, help="0 is the average labeller; above 0 makes more groups, below 0 fewer")
    show.add_argument("--label", choices=LABELS, default="group", help="which model: the earlier teams' marks, or tasks or step groups")
    show.add_argument("--weights", type=Path, default=None, help="a weights file to use in place of the label's own")
    for name, text in (("eval", "held-out scores on labelled recordings"), ("train", "fit on the dev recordings and write the weights")):
        p = sub.add_parser(name, help=text)
        p.add_argument("commands", type=Path, help="commands.jsonl from python -m model0.groups_data (private: it holds command text)")
        p.add_argument("--label", choices=LABELS, default="group", help="which answer to learn (task and step need --labels in groups_data)")
        p.add_argument("--out", type=Path, default=None, help="where to write the report (eval) or the weights (train)")
        p.add_argument("--scripted", type=Path, nargs="*", default=[],
                       help="parts of data/samples/SYNTHETIC_sessions_v1 for the second stage (the task model's; not for --label group)")
    args = parser.parse_args(argv)
    if args.mode == "show":
        return _show(args)
    data = read_commands(args.commands)
    if args.scripted and args.label == "group":
        parser.error("--scripted is for --label task or step: the scripted sessions carry no marks of the earlier teams' kind")
    scripted = scripted_sessions(args.scripted, args.label) if args.scripted else None
    stage = {"facts": list(SECOND_STAGE), "parts": [p.name for p in args.scripted], "sessions": len(scripted[0]),
             "commands": sum(len(r) for r in scripted[0]),
             "note": "an extra weight for these facts, fitted on scripted sessions with every other weight held fixed"} if scripted else None
    if args.mode == "eval":
        report = {"ticket": "KAN-153", "what": "does this command start a new group? held-out scores; counts only", "model": VERSION,
                  "label": args.label, "held_out_by": "recording (the session labelled twice is kept together)",
                  **evaluate(data, args.label, scripted)}
        if stage:
            report["second_stage"] = stage
        if args.label != "group":
            report["labelled_by"] = "Claude (AI), one labeller, two levels, from runtime/model0/GROUP_LABEL_RULES.md"
            report["agreement_with_the_earlier_teams_marks"] = agreement([d for d in data if d["part"] != "layered"], args.label, "group")
            a = report["agreement_with_the_earlier_teams_marks"]
            print(f"{args.label} against the earlier teams' marks: same answer {a['same_answer']:.3f}, kappa {a['kappa']:.2f}")
        for part in [x for x in ("dev", "layered", "test") if x in report]:
            for name in ("first_baselines_facts", "groups"):
                s = report[part][name]
                print(f"{part:4s} {name:22s} {s['commands']:4d} commands | accuracy {s['accuracy']:.3f} (majority {s['majority_answer_accuracy']:.3f}) "
                      f"F1 {s['f1']:.3f} (every command {s['every_command_f1']:.3f}) | ranking {s['ranking_inside_a_recording']['mean_auc']:.3f} | "
                      f"at the labeller's count {s['accuracy_at_the_labellers_count']:.3f}")
        if args.out:
            args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        return 0
    dev = [d for d in data if d["part"] == "dev" or (d["part"] == "layered" and args.label != "group")]
    model = train([[as_command(c) for c in d["commands"]] for d in dev], [[bool(c[args.label]) for c in d["commands"]] for d in dev],
                  rules=args.label != "group", task=args.label == "task")
    if scripted:
        extra = second_stage(model, *scripted)
        stage["added"] = {n: round(v, 6) for n, v in extra.items()}
        model = Model({**model.weights, **{n: model.weights.get(n, 0.0) + v for n, v in extra.items()}}, model.rules, model.task)
    out = args.out or weights_for(args.label)
    out.write_text(json.dumps({
        "version": VERSION, "what": "the grouper: ridge logistic regression over facts about a command and the ones before it",
        "label": args.label,
        "trained_on": {"recordings": len(dev), "commands": sum(len(d["commands"]) for d in dev),
                       "group_starts": sum(bool(c[args.label]) for d in dev for c in d["commands"]),
                       "note": "the dev part, and the mentors' layered sessions for tasks and step groups; never the test part"},
        **({"second_stage": stage} if stage else {}),
        "l2": L2, "l2_offset": L2_OFFSET,
        "weights": {n: round(v, 6) for n, v in model.weights.items()},
    }, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out}: {len(model.weights)} facts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
