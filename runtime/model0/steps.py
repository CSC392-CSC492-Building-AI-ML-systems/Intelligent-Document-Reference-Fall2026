"""Step splitters scored against shell hooks: where does each command start? (KAN-153)

    python -m model0.steps ../data/samples/SYNTHETIC_steps_v1 --out report.json   # from runtime/

A step is one command, anchored on the first key typed for it. In the earlier teams' recordings
nobody knows where the commands really are, so a splitter could only be compared with a person's
labels, and those mark activities, not commands. The SYNTHETIC step recordings fix that: scripted
sessions typed into real shells with AutoDocs' capture hooks loaded, so every line the shell ran is
known. This command scores splitters that see only the recording against that.

Splitters:

* ``rule.first_key``: the first key typed after an output that shows a prompt. The rule ``whole.py``
  scores and ``marks.py`` builds steps from.
* ``rule.typed_line``: the same start, kept only when the line is finished with Enter and something
  was typed or echoed on it. A prompt printed again while a line is open (a completion list, a redraw)
  does not start another line, Ctrl-C drops the line, and lines typed at a continuation prompt belong
  to the command above. Still no model and no knowledge of the shell.
* ``importer``: ``capture.live.importer.segment``, the splitter AutoDocs uses for old recordings. It reads
  the screen for known prompt shapes and matches them to what was typed. Left out when ``capture`` or
  its requirements cannot be imported.

A mark is right when it is on a step's first key (``exact``) or within 1 or 2 events of it, counted the
way ``whole.count`` counts. Two kinds of typed line are no one's error and are taken out before
counting: lines typed in a shell started inside the session, and lines the hooks skip on purpose (a
leading space). The hooks say nothing about them.

The report gives totals, then the same by scenario, by shell and by prompt theme, then what the
missed steps were and what the wrong marks landed on.

What this does not show: how any of this does on real sessions. The set is 60 scripted sessions by
one imaginary user; it has the awkward cases on purpose and in no realistic proportion, so the totals
are not a forecast. Read the breakdowns.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from model0.prompt import Chunk
from model0.whole import TOLERANCES, Recording, _ratios, count

_ESCAPES = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[@-_]|[\x00-\x08\x0b-\x1f\x7f]")
_PROMPT_END = re.compile(r"[$#%>] ?$")
_PS2 = re.compile(r"(?:[a-z]+(?: [a-z]+)*)?> ?")  # bash's "> ", zsh's "heredoc> ", "quote> ", "for> "
PASTE_ON = "\x1b[?2004h"  # bash from 5.1 and zsh turn bracketed paste on when they print a prompt
# A full-screen program (an editor, a pager, htop, but also screen and tmux) switches to the terminal's alternate
# screen and back.
_FULL_SCREEN = re.compile(r"\x1b\[\?(?:1049|1047|47)([hl])")
CTRL_C, CTRL_U, DELETE, CR, LF = "\x03", "\x15", "\x7f", "\r", "\n"
WRONG = ("keys typed into a program", "a line that did not run", "a later key of a command",
         "the terminal answering a program", "somewhere else")


def visible(text: str) -> str:
    """Text as a reader would see it: escape sequences and control keys taken out."""
    return _ESCAPES.sub("", text)


def prompt_test(chunks: list[Chunk]):
    """How to tell a prompt in this recording, learnt from its first prompt (everything printed before
    the first key). Returns a function from an output's text to yes or no.

    * The shell turned bracketed paste on for it (bash from 5.1, zsh): a prompt is wherever that happens
      again, whatever the prompt looks like.
    * Otherwise a prompt is output that ends the way the first one did: its last two visible characters.
      This knows no prompt shapes, so an unusual prompt works, and a prompt that changes its ending
      mid-session (``$`` to ``#`` after ``sudo -i``) is missed.
    * Or, when the first prompt begins with a short mark and a space and the folder or more follows
      (``PS1='λ \\W '``, whose ending changes at every ``cd``): output whose last line begins with that mark
      and ends in a space (``prompt_start``). A held-out recording in bash 5.0 lost every step after its first
      ``cd`` without this (SYNTHETIC_sessions_v1, held_out_3).
    * Nothing printed before the first key: output that ends in ``$``, ``#``, ``%`` or ``>``."""
    first = ""
    for c in chunks:
        if c.kind != "system_output":
            break
        first += c.text
    if PASTE_ON in first:
        return lambda text: PASTE_ON in text
    ending = visible(first)[-2:]
    if ending.strip():
        start = prompt_start(visible(first))
        if start is None:
            return lambda text: visible(text).endswith(ending)
        return lambda text: visible(text).endswith(ending) or _begins_a_line_like(visible(text), start)
    return lambda text: bool(_PROMPT_END.search(visible(text)[-2:]))


def prompt_start(prompt: str) -> str | None:
    """The fixed start of a prompt whose end can change: a mark of at most three characters with no letter or digit
    in ASCII (``λ``, ``➜``, ``~``), a space, then more. None for a prompt without one (``$ ``, ``dev@box:~$ ``,
    ``[06:54] dev@box ~$ ``)."""
    line = prompt.rsplit("\n", 1)[-1]
    head, space, rest = line.partition(" ")
    if not space or not head or len(head) > 3 or re.search(r"[A-Za-z0-9]", head) or not rest.strip():
        return None
    return head + " "


def _begins_a_line_like(text: str, start: str) -> bool:
    line = text.rsplit("\n", 1)[-1]
    return line.startswith(start) and line.endswith(" ") and len(line) <= 120


@dataclass(frozen=True)
class Session:
    name: str
    chunks: list[Chunk]  # one per typed or printed event, text as recorded
    events: list[list]  # every event, resizes included
    header: dict
    truth: dict

    @property
    def steps(self) -> frozenset[int]:
        return frozenset(line["chunk"] for line in self.truth["lines"] if line.get("ran"))

    @property
    def not_judged(self) -> frozenset[int]:
        """First keys of lines the hooks cannot or will not report: no splitter is marked for these. The
        terminal's answer to a nested shell's prompt is part of that line."""
        lines, out = self.truth["lines"], set()
        for n, line in enumerate(lines):
            if line["where"] == "nested shell" or line.get("unhooked"):
                out.add(line["chunk"])
            elif line["where"] == "terminal reply" and n + 1 < len(lines) and lines[n + 1]["where"] == "nested shell":
                out.add(line["chunk"])
        return frozenset(out)

    @property
    def marks_prompts(self) -> bool:
        """Did the shell turn bracketed paste on for its first prompt? (bash from 5.1 and zsh do.)"""
        for e in self.events:
            if e[1] == "i":
                return False
            if e[1] == "o" and PASTE_ON in e[2]:
                return True
        return False


def load(cast: Path) -> Session:
    lines = cast.read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines[1:] if line.strip()]
    chunks = [Chunk("user_input" if e[1] == "i" else "system_output", f"{e[0]:.4f}", e[2]) for e in events if e[1] in ("i", "o")]
    truth = json.loads(cast.with_name(cast.name[: -len(".cast")] + ".truth.json").read_text(encoding="utf-8"))
    return Session(cast.name[: -len(".cast")], chunks, events, json.loads(lines[0]), truth)


def prompts_of(chunks: list[Chunk]) -> list[bool]:
    return Recording(chunks, frozenset(), 0).prompts


def first_key(chunks: list[Chunk], prompts: list[bool]) -> list[int]:
    return [i for i, v in enumerate(Recording(chunks, frozenset(), 0).first_keys(prompts)) if v]


def typed_line(chunks: list[Chunk]) -> list[int]:
    """First keys of lines that were finished with Enter and had something on them.

    It reads the recorded text, control keys included, so it needs a raw recording: Parser 0's XML has
    the control keys taken out, and Ctrl-C and Ctrl-U cannot be seen there.

    Lines typed inside a full-screen program are not commands: emacs turns bracketed paste on when it starts,
    which reads like a shell's prompt, and Enter in it reads like the end of a command line. So lines typed
    while a program has the alternate screen are held back, and dropped when it gives the screen back. The
    exception is a program that hosts a shell (screen, tmux): it shows a second prompt mark while it has the
    screen, and from then on its lines count, the held ones included."""
    is_prompt = prompt_test(chunks)
    out: list[int] = []
    armed = False  # a prompt has shown and nothing has been typed since
    start: int | None = None  # the first key of the line being typed
    content = False  # something visible was typed or echoed on it
    more = False  # the line is typed at a continuation prompt: part of the command above
    entered = False  # the last line was ended with Enter (not given up)
    printed = ""  # what a reader saw printed since that line ended
    full = False  # a program has the alternate screen
    hosting = False  # ... and it has shown a second prompt mark, so a shell runs inside it
    held: list[int] = []  # lines typed while a program had the screen and was not known to host a shell
    marks = 0  # prompt marks seen since it took the screen
    for i, c in enumerate(chunks):
        if c.kind == "system_output":
            for m in _FULL_SCREEN.finditer(c.text):
                full = m.group(1) == "h"
                hosting, held, marks = False, [], 0  # giving the screen back drops what was held
            if full and not hosting:
                marks += c.text.count(PASTE_ON)
                if marks >= 2:
                    hosting = True
                    out += held
                    held = []
            if start is not None:
                content = content or bool(visible(c.text).strip())
            else:
                printed += visible(c.text)
                armed = armed or is_prompt(c.text)
            continue
        if start is None and armed:
            start, content = i, False
            # nothing but a continuation prompt was printed since the last Enter: the shell wants more of that command
            more = entered and _PS2.fullmatch(printed.replace(CR, "").replace(LF, "")) is not None
        armed = False
        if start is None:
            continue
        for key in c.text:
            if key == CTRL_C:
                start, entered, printed = None, False, ""
                break
            if key == CTRL_U:
                content = False
            elif key == CR or key == LF:
                if content and not more:
                    (held if full and not hosting else out).append(start)
                start, entered, printed = None, True, ""
                break
            elif key > " " and key != DELETE:
                content = True
    return out


def importer_commands(session: Session) -> list[dict] | None:
    """The command events ``capture.live.importer.segment`` finds with its prompt rule; None when it cannot be
    imported. By default the importer now takes its commands from ``model0.lines``, which is built on the step
    finder scored here, so the comparison asks for the prompt rule by name."""
    try:
        root = str(Path(__file__).resolve().parents[2])
        if root not in sys.path:
            sys.path.append(root)
        from capture.live.importer import segment
    except Exception:  # capture's own requirements are not installed here
        return None
    header = session.header
    return [s for s in segment(session.events, initial_term={"cols": header.get("width"), "rows": header.get("height")},
                               finder="prompts")
            if s.get("type") == "command"]


def importer_marks(session: Session, commands: list[dict]) -> list[int]:
    """The importer's commands as first-key events, so it can be counted like the rules."""
    from capture.live.importer import typed_lines

    io = [e for e in session.events if e[1] in ("i", "o")]
    lines = typed_lines(session.events) or []
    times = [float(e[0]) for e in io]
    marks = set()
    for command in commands:
        # a command's time is when its line ended; a step sits on the line's first key
        line = min(lines, key=lambda ln: abs(ln[0] - float(command["t"])), default=None)
        t = line[2] if line is not None and abs(line[0] - float(command["t"])) < 0.5 else float(command["t"])
        marks.add(min(range(len(times)), key=lambda i: (abs(times[i] - t), io[i][1] != "i")))
    return sorted(marks)


def same_text(session: Session, commands: list[dict]) -> int:
    """How many of the hooks' commands the importer also has, by their text alone. This does not depend on
    turning the importer's times into first keys, so it checks that step is not what costs it."""
    want: dict[str, int] = {}
    for line in session.truth["lines"]:
        if line.get("ran"):
            text = line["command"].strip()
            want[text] = want.get(text, 0) + 1
    same = 0
    for command in commands:
        text = str(command.get("command", "")).strip()
        if want.get(text):
            want[text] -= 1
            same += 1
    return same


def judged(marks: list[int], session: Session, k: int) -> list[int]:
    """The marks without those on a line no splitter is judged on (and not also on a real step)."""
    steps, skip = session.steps, session.not_judged
    return [m for m in marks if not (any(abs(m - s) <= k for s in skip) and not any(abs(m - s) <= k for s in steps))]


def _where(mark: int, session: Session) -> str:
    """What a wrong mark landed on."""
    for line in session.truth["lines"]:
        if line["chunk"] <= mark <= line.get("end_chunk", line["chunk"]):
            if line["where"] == "terminal reply":
                return WRONG[3]
            if line["where"] != "shell":
                return WRONG[0]
            return WRONG[2] if line.get("ran") else WRONG[1]
    return WRONG[4]


def split_all(sessions: list[Session]) -> tuple[dict[str, list[list[int]]], dict | None]:
    """Every splitter's marks for every session, and the importer's commands counted by text for each shell.
    ``importer`` is left out, and the second value is None, when it cannot be imported."""
    out: dict[str, list[list[int]]] = {"rule.first_key": [], "rule.typed_line": [], "importer": []}
    by_text: dict | None = {}
    for s in sessions:
        out["rule.first_key"].append(first_key(s.chunks, prompts_of(s.chunks)))
        out["rule.typed_line"].append(typed_line(s.chunks))
        if by_text is not None:
            commands = importer_commands(s)
            if commands is None:
                del out["importer"]
                by_text = None
            else:
                out["importer"].append(importer_marks(s, commands))
                row = by_text.setdefault(s.truth["shell"], {"hook_commands": 0, "importer_commands": 0, "same_text": 0})
                row["hook_commands"] += len(s.steps)
                row["importer_commands"] += len(commands)
                row["same_text"] += same_text(s, commands)
    return out, by_text


def section(sessions: list[Session], marks: dict[str, list[list[int]]], pick: list[int], breakdowns: tuple[str, ...],
            tolerances: tuple[int, ...] = TOLERANCES) -> dict:
    """The score over the sessions in ``pick``, with the same again for each value of the ``breakdowns`` fields."""

    def tally(name: str, which: list[int], ks: tuple[int, ...]) -> dict:
        totals = {k: [0, 0, 0] for k in ks}
        for n in which:
            for k in ks:
                for j, v in enumerate(count(judged(marks[name][n], sessions[n], k), sessions[n].steps, k)):
                    totals[k][j] += v
        return {("exact" if k == 0 else f"within_{k}"): _ratios(*totals[k]) for k in ks}

    out: dict = {"recordings": len(pick), "steps": sum(len(sessions[n].steps) for n in pick),
                 "splitters": {name: {"marks": sum(len(marks[name][n]) for n in pick), **tally(name, pick, tolerances)} for name in marks}}
    for field in breakdowns:
        rows = {}
        for value in sorted({sessions[n].truth[field] for n in pick}):
            which = [n for n in pick if sessions[n].truth[field] == value]
            rows[value] = {"recordings": len(which), "steps": sum(len(sessions[n].steps) for n in which),
                           **{name: tally(name, which, (0,))["exact"] for name in marks}}
        out[f"by_{field}"] = rows
    missed: dict[str, dict] = {name: {} for name in marks}
    wrong: dict[str, dict] = {name: dict.fromkeys(WRONG, 0) for name in marks}
    for name in marks:
        for n in pick:
            s = sessions[n]
            made = set(judged(marks[name][n], s, 0))
            for line in s.truth["lines"]:
                if line.get("ran"):
                    row = missed[name].setdefault(line["how"], {"steps": 0, "missed": 0})
                    row["steps"] += 1
                    row["missed"] += line["chunk"] not in made
            for m in made - s.steps:
                wrong[name][_where(m, s)] += 1
        missed[name] = dict(sorted(missed[name].items()))
    out["missed_steps_by_how_the_line_was_entered"] = missed
    out["wrong_marks_landed_on"] = wrong
    return out


def score(sessions: list[Session]) -> dict:
    marks, by_text = split_all(sessions)
    everything = list(range(len(sessions)))
    marked = [n for n in everything if sessions[n].marks_prompts]
    unmarked = [n for n in everything if not sessions[n].marks_prompts]
    return {
        "chunks": sum(len(s.chunks) for s in sessions),
        "typed_lines": sum(sum(line["where"] != "terminal reply" for line in s.truth["lines"]) for s in sessions),
        "lines_not_judged": sum(sum(line["where"] == "nested shell" or bool(line.get("unhooked")) for line in s.truth["lines"])
                                for s in sessions),
        "importer_scored": "importer" in marks,
        **({"importer_by_command_text": dict(sorted(by_text.items()))} if by_text is not None else {}),
        **section(sessions, marks, everything, ("shell",)),
        # bash from 5.1 and zsh turn bracketed paste on at every prompt, so a prompt of any shape can be seen;
        # older bash does not, and there the prompt's own text is all a splitter has
        "shells_that_mark_their_prompts": section(sessions, marks, marked, ("scenario", "theme")),
        "shells_that_do_not": section(sessions, marks, unmarked, ("scenario", "theme")),
    }


def fingerprint(casts: list[Path]) -> str:
    digest = hashlib.sha256()
    for cast in casts:
        for path in (cast, cast.with_name(cast.name[: -len(".cast")] + ".truth.json")):
            digest.update(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest())
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m model0.steps", description=__doc__.splitlines()[0])
    parser.add_argument("set_dir", type=Path, help="a folder of <id>.cast with <id>.truth.json (data/samples/SYNTHETIC_steps_v1)")
    parser.add_argument("--out", type=Path, default=None, help="write the report here as JSON")
    args = parser.parse_args(argv)
    casts = sorted(args.set_dir.glob("*.cast"))
    if not casts:
        print(f"no .cast files under {args.set_dir}", file=sys.stderr)
        return 2
    sessions = [load(c) for c in casts]
    report = {"ticket": "KAN-153", "what": "step splitters against shell-hook truth on the SYNTHETIC step recordings",
              "synthetic": True, "counts_as_result": False, "set": f"{args.set_dir.resolve().parent.name}/{args.set_dir.resolve().name}",
              "inputs_sha256": fingerprint(casts),
              **score(sessions)}
    print(f"{report['recordings']} recordings, {report['typed_lines']} typed lines, {report['steps']} steps "
          f"({report['lines_not_judged']} lines not judged).")
    for name, s in report["splitters"].items():
        e, w = s["exact"], s[f"within_{TOLERANCES[-1]}"]
        print(f"  {name:16s} {s['marks']:4d} marks | exact: right {e['right']:4d} wrong {e['wrong']:3d} missed {e['missed']:3d} "
              f"precision {e['precision']:.3f} recall {e['recall']:.3f} F1 {e['f1']:.3f} | within {TOLERANCES[-1]}: F1 {w['f1']:.3f}")
    if not report["importer_scored"]:
        print("  importer: not scored (capture or its requirements could not be imported)")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
