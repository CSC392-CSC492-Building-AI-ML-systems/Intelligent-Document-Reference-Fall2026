"""Build the grouper's labelled commands from the earlier teams' recordings (KAN-153).

    python -m model0.groups_data <files> --census census.json --out commands.jsonl     # from runtime/

``<files>`` is a copy of the mentors' repository folders (not in git; keep it under ``data/private/``):
``model0/data-preprocessing/parsed_inputs`` and ``timestamp-output`` (Parser 0 XML and the label files) and
``last-Iteration/data/model_0/raw`` (the raw recordings some of them were made from).

Each labelled recording becomes one line of ``commands.jsonl``: its commands in order, each with the fields
of ``model0.groups.Command`` and ``group`` (did a person mark it as the start of an event). The file holds
command text, so it stays private too.

Where the commands come from:

* **A recording with a raw file.** The commands are the ones in the census: every typed line that ends with
  Enter, read and marked as a shell command or not (by Claude, 26 Nov 2026; one reader, not hook truth). The
  census holds line numbers and event numbers only. The command's text is rebuilt from the raw echo with a
  small line editor, so a history recall or a backspace reads as the line the shell ran.
* **A recording with XML only.** Parser 0 took the control characters out, so there is no census. A command
  is a typed line that holds a first-key mark (``model0.marks``), and its text is the echo with the escape
  leftovers removed. History recalls come out run together there.

A label makes a command a group start when it sits anywhere from the command's prompt to its first key,
the way ``model0.marks`` places it.

The split is made here, before any score: recordings are ranked by size and every fourth is ``test``.
A session that was labelled twice gets one ``session`` value, and both copies stay in ``dev``.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path

from model0.groups import output_facts
from model0.marks import load as load_marks
from model0.prompt import Chunk
from model0.whole import Recording

ESC, CR, LF, BS, BEL, DEL = "\x1b", "\r", "\n", "\x08", "\x07", "\x7f"
_CSI = re.compile(r"\x1b\[([0-9;?]*)([ -/]*)([@-~])")
_OSC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_LEFT = re.compile(r"\[[0-9;?]*[A-Za-z@]|\][0-9];[^\n]*?(?=\w+@|$)")  # what Parser 0 leaves of an escape sequence
_PROMPTS = re.compile(r"(?:[\w.-]+@)?([A-Za-z][\w.-]*):~?[^$#\s:]*\s?[$#]")
MISSING = 3  # Parser 0 dropped up to this many events of a raw recording


def edit_line(text: str, line: list[str] | None = None, cursor: int = 0) -> tuple[list[str], int]:
    """Apply terminal output to one line of screen: (cells, cursor). A newline starts the line again."""
    line = [] if line is None else line
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == ESC:
            m = _CSI.match(text, i)
            if m:
                n = int(m.group(1)) if m.group(1).isdigit() else 1
                op = m.group(3)
                if op == "K":
                    del line[cursor:]
                elif op == "C":
                    cursor += n
                elif op == "D":
                    cursor = max(cursor - n, 0)
                elif op == "P":
                    del line[cursor:cursor + n]
                elif op == "@":
                    line[cursor:cursor] = [" "] * n
                elif op == "G":
                    cursor = max(n - 1, 0)
                i = m.end()
                continue
            m = _OSC.match(text, i)
            i = m.end() if m else i + 2
            continue
        if ch == CR:
            cursor = 0
        elif ch == LF:
            line, cursor = [], 0
        elif ch == BS:
            cursor = max(cursor - 1, 0)
        elif ch >= " " and ch != DEL:
            line.extend(" " * (cursor - len(line)))
            line[cursor:cursor + 1] = [ch]
            cursor += 1
        i += 1
    return line, cursor


def visible(text: str) -> str:
    return _CONTROL.sub("", _CSI.sub("", _OSC.sub("", text)).replace(CR, ""))


def host_of(prompt: str) -> str | None:
    """The host in the last ``user@host:path$`` of the text; a prompt can follow output that had no newline."""
    found = _PROMPTS.findall(prompt)
    return found[-1] if found else None


def raw_chunks(path: Path) -> list[Chunk]:
    """The typed and printed events of an asciicast file, text as recorded; a line that is not JSON is passed over."""
    out = []
    for line in path.read_bytes().split(b"\n")[1:]:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, list) and len(e) == 3 and e[1] in ("i", "o") and isinstance(e[2], str):
            out.append(Chunk("user_input" if e[1] == "i" else "system_output", f"{float(e[0]):.6f}", e[2]))
    return out


def align(raw: list[Chunk], rec: Recording) -> list[int | None]:
    """For each raw event, the XML chunk with the same kind and time (Parser 0 dropped a few events)."""
    out, j = [], 0
    for c in raw:
        k = next((k for k in range(j, min(j + 4, len(rec.chunks)))
                  if rec.chunks[k].kind == c.kind and abs(float(rec.chunks[k].timestamp) - float(c.timestamp)) < 1e-6), None)
        out.append(k)
        j = j if k is None else k + 1
    return out


def typed_lines(chunks: list[Chunk]) -> list[tuple[int, int]]:
    """(first key, Enter) of every typed line."""
    out, start = [], None
    for i, c in enumerate(chunks):
        if c.kind != "user_input":
            continue
        start = i if start is None else start
        if CR in c.text or LF in c.text:
            out.append((start, i))
            start = None
    return out


def _times(chunks: list[Chunk], key: int, enter: int, until: int) -> dict:
    last = max((i for i in range(enter + 1, until) if chunks[i].kind == "system_output"), default=enter)
    return {"t": float(chunks[key].timestamp), "t_enter": float(chunks[enter].timestamp), "t_end": float(chunks[last].timestamp)}


def from_raw(raw: list[Chunk], rec: Recording, census: list[dict]) -> list[dict]:
    lines = typed_lines(raw)
    if [(a, b) for a, b in lines] != [(ln["start"], ln["end"]) for ln in census]:
        raise ValueError("the census was made from a different recording: its typed lines do not match")
    where, prompts, gold = align(raw, rec), rec.prompts, sorted(rec.gold)
    commands = [ln for ln in census if ln["command"]]
    out = []
    for k, ln in enumerate(commands):
        key, enter = ln["first_key"], ln["end"]
        j = key - 1
        while j >= 0 and raw[j].kind == "system_output":
            j -= 1
        line, cursor = [], 0
        for c in raw[j + 1:key]:
            line, cursor = edit_line(c.text, line, cursor)
        prompt = "".join(line)
        for c in raw[key:enter + 1]:
            if c.kind == "system_output":
                line, cursor = edit_line(c.text, line, cursor)
        full = "".join(line)
        until = commands[k + 1]["first_key"] if k + 1 < len(commands) else len(raw)
        lines_out, failed = output_facts(visible("".join(c.text for c in raw[enter + 1:until] if c.kind == "system_output")))
        x = next((where[i] for i in range(key, len(where)) if where[i] is not None), None)
        labels = []
        if x is not None and where[key] is not None:
            first = x
            q = x - 1
            while q >= 0 and rec.chunks[q].kind == "system_output":
                if prompts[q]:
                    first = q
                q -= 1
            labels = [g for g in gold if first <= g <= x]
        out.append({"command": (full[len(prompt):] if full.startswith(prompt) else full).strip(), **_times(raw, key, enter, until),
                    "output_lines": lines_out, "failed": failed, "host": host_of(prompt), "group": bool(labels), "_labels": labels})
    return out


def from_xml(rec: Recording, marks) -> list[dict]:
    chunks = rec.chunks
    firsts = {s.chunk: s for s in marks.steps}
    picked = [([m for m in range(a, b + 1) if m in firsts], b) for a, b in typed_lines(chunks)]
    picked = [(inside, b) for inside, b in picked if inside]
    clean = lambda s: " ".join(_LEFT.sub("", html.unescape(s)).split())  # noqa: E731
    out = []
    for k, (inside, enter) in enumerate(picked):
        key = inside[-1]
        labels = sorted({g for m in inside for g in firsts[m].labels})
        prompt = clean("".join(c.text for c in chunks[firsts[key].prompt:key] if c.kind == "system_output").split(LF)[-1])
        echo = "".join(c.text for c in chunks[key:enter + 1] if c.kind == "system_output")
        until = picked[k + 1][0][0] if k + 1 < len(picked) else len(chunks)
        printed = _LEFT.sub("", html.unescape("".join(c.text for c in chunks[enter + 1:until] if c.kind == "system_output")))
        lines_out, failed = output_facts(printed)
        out.append({"command": clean(echo.split(LF)[-1] if echo.strip() else echo), **_times(chunks, key, enter, until),
                    "output_lines": lines_out, "failed": failed, "host": host_of(prompt + " "), "group": bool(labels), "_labels": labels})
    return out


_LAYER = re.compile(r"<layer(?: title=\"([^\"]*)\")?>")
_SPAN = re.compile(r'<annotation beginning="(\d+)" end="(\d+)">')
_CURSOR_ANSWER = re.compile(r"^\[\d+;\d+R$")  # the terminal telling a program where the cursor is, recorded as if typed
_CURSOR_ASK = "[6n"  # busybox sh asks that at every prompt
_SH_PROMPT = re.compile(r"^[~/][^#$ ]* [#$] ")
GOAL_LAYERS = ("Overarching goals", "Subgoals", "")  # the layers of goals; the first session's goal layer has no title


def from_layered(path: Path) -> list[dict]:
    """The commands of one of the mentors' layered sessions (``*_session.annotated.xml``: Parser 0 chunks under layers of
    annotations with a beginning and an end in milliseconds). ``mentor_goal`` says a goal or subgoal of theirs starts on
    the command. The terminal's cursor answers are taken out first, or every one of them reads as a typed line."""
    from model0.marks import convert
    from model0.whole import _CHUNK

    head, body = path.read_text(encoding="utf-8", errors="replace").split("</annotations>", 1)
    chunks = [Chunk(m.group(1), m.group(2), (m.group(3) or "").replace(_CURSOR_ASK, "") if m.group(1) == "system_output" else m.group(3) or "", xml=True)
              for m in _CHUNK.finditer(body) if not (m.group(1) == "user_input" and _CURSOR_ANSWER.match(m.group(3) or ""))]
    rec = Recording(chunks, frozenset(), 0)
    commands = from_xml(rec, convert(rec))
    starts = set()
    for title, part in zip(_LAYER.findall(head), _LAYER.split(head)[2::2]):
        if title in GOAL_LAYERS:
            for begin, end in _SPAN.findall(part):
                k = next((k for k, c in enumerate(commands) if c["t_enter"] >= int(begin) / 1000 - 0.5), None)
                if k is not None and commands[k]["t"] <= int(end) / 1000 + 0.5:
                    starts.add(k)
    for k, c in enumerate(commands):
        c.pop("_labels")
        c["command"] = _SH_PROMPT.sub("", c["command"])  # the prompt is glued to the front of the echoed line
        c["group"], c["mentor_goal"] = False, k in starts
    return commands


def add_layered(data: list[dict], folder: Path) -> None:
    """Add the mentors' layered sessions as recordings of their own part, named by their file."""
    for path in sorted(folder.glob("*_session.annotated.xml")):
        name = path.name.split("_session")[0]
        commands = from_layered(path)
        data.append({"n": name, "part": "layered", "session": name, "source": "xml", "labels": sum(c["mentor_goal"] for c in commands),
                     "labels_on_a_command": sum(c["mentor_goal"] for c in commands), "commands": commands})


def add_levels(data: list[dict], labels_path: Path) -> None:
    """Add ``task`` and ``step`` to every command from a two-level labels file: per recording number, one letter per
    command (``T`` starts a task, ``s`` starts a step group inside it, ``.`` continues). A task start is a step start too."""
    labels = json.loads(labels_path.read_text(encoding="utf-8"))["labels"]
    for d in data:
        marks = labels.get(str(d["n"]))
        if marks is None or len(marks) != len(d["commands"]) or set(marks) - set("Ts."):
            raise ValueError(f"recording {d['n']}: the labels file does not have one of T, s or . for each of its {len(d['commands'])} commands")
        for c, mark in zip(d["commands"], marks):
            c["task"], c["step"] = mark == "T", mark in "Ts"


def build(files: Path, census_path: Path) -> list[dict]:
    _, converted = load_marks(files / "model0/data-preprocessing/parsed_inputs", files / "model0/data-preprocessing/timestamp-output")
    raw_dir = files / "last-Iteration/data/model_0/raw"
    raws = sorted(p for p in raw_dir.iterdir() if p.suffix in (".rec", ".cast"))
    census = json.loads(census_path.read_text(encoding="utf-8"))["lines"]
    if len(census) != len(raws):
        raise ValueError(f"the census covers {len(census)} raw recordings and the folder has {len(raws)}")
    raw_all = [raw_chunks(p) for p in raws]

    def raw_of(rec: Recording) -> int | None:
        """The raw recording this XML was made from, found by its events and not by its file name."""
        for n, raw in enumerate(raw_all):
            if abs(len(raw) - len(rec.chunks)) <= MISSING and sum(x is None for x in align(raw, rec)) <= MISSING:
                return n
        return None

    session = [hashlib.sha256("".join(c.timestamp + c.kind for c in rec.chunks).encode()).hexdigest()[:12] for rec, _, _ in converted]
    twice = {s for s in session if session.count(s) > 1}
    order = sorted(range(len(converted)), key=lambda r: (-len(converted[r][1].steps), r))
    test = {r for k, r in enumerate(order) if k % 4 == 2 and session[r] not in twice}
    out = []
    for r, (rec, marks, _) in enumerate(converted):
        n = raw_of(rec)
        commands = from_raw(raw_all[n], rec, census[n]) if n is not None else from_xml(rec, marks)
        on_commands = len({g for c in commands for g in c.pop("_labels")})
        out.append({"n": r, "part": "test" if r in test else "dev", "session": session[r], "source": "raw" if n is not None else "xml",
                    "labels": len(rec.gold), "labels_on_a_command": on_commands, "commands": commands})
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m model0.groups_data", description=__doc__.splitlines()[0])
    parser.add_argument("files", type=Path, help="the copy of the mentors' folders (see the top of this file)")
    parser.add_argument("--census", type=Path, required=True, help="census.json: which typed lines of the raw recordings are commands")
    parser.add_argument("--out", type=Path, required=True, help="where to write commands.jsonl (private: it holds command text)")
    parser.add_argument("--labels", type=Path, default=None,
                        help="two-level labels (tasks and step groups) to add to each command; see GROUP_LABEL_RULES.md")
    parser.add_argument("--layered", type=Path, default=None,
                        help="a folder of the mentors' layered sessions (*_session.annotated.xml) to add as a part of their own")
    args = parser.parse_args(argv)
    data = build(args.files, args.census)
    if args.layered:
        add_layered(data, args.layered)
    if args.labels:
        add_levels(data, args.labels)
    args.out.write_text("".join(json.dumps(d) + "\n" for d in data), encoding="utf-8", newline="\n")
    for part in ("dev", "test", "layered"):
        some = [d for d in data if d["part"] == part]
        print(f"{part}: {len(some)} recordings, {sum(len(d['commands']) for d in some)} commands, "
              f"{sum(c['group'] for d in some for c in d['commands'])} group starts")
    print(f"labels on a command: {sum(d['labels_on_a_command'] for d in data)} of {sum(d['labels'] for d in data)}; "
          f"with a raw file: {sum(d['source'] == 'raw' for d in data)} recordings, XML only: {sum(d['source'] == 'xml' for d in data)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
