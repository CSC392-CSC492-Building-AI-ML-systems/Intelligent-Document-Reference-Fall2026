"""Record the SYNTHETIC step recordings (KAN-153): made-up sessions typed into real shells.

    python3 record.py --part tuned_on --out DIR [--set steps|screens] [--only SCENARIO ...] [--shell NAME ...] [--jobs 4]

Linux only: it needs a pty. Run it inside the image built from the Dockerfile beside this file
(``data/samples/SYNTHETIC_steps_v1/README.md`` has the commands; ``--set screens`` needs ``Dockerfile.screens``,
see ``data/samples/SYNTHETIC_screens_v1/README.md``). For every recording it writes

* ``<id>.cast``: an asciicast v2 file with the keys typed (``i``) and everything printed (``o``), the
  same shape as the earlier teams' recordings;
* ``<id>.truth.json``: every typed line, the event its first key is, and whether it ran as a command. In the
  screen set, a line typed into a program also says what it does there, and the file lists which files in
  the home folder changed on disk.

Whether a line ran is not this script's opinion. The shell sources AutoDocs' own capture hooks
(``capture/live/hooks/capture.bash`` and ``capture.zsh``, unchanged), and a stub stands where
``python -m capture.live hook`` would be and writes down each call. A line is a step when the hooks
reported it. The script only knows which keys went to a program instead of the shell, and it stops
with an error if the hooks and the script ever disagree about that.
"""

from __future__ import annotations

import argparse
import codecs
import fcntl
import hashlib
import importlib
import json
import os
import pty
import random
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import termios
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
HOOKS = REPO / "capture" / "live" / "hooks"
sys.path.insert(0, str(HERE))
import scenarios as S  # noqa: E402

COLS, ROWS = 100, 30
QUIET = 0.5  # the shell is back when nothing has been printed for this long and every hooked command has ended
STARTED = 1795000000  # the header's timestamp: fixed, these sessions never happened
PASTE_ON, PASTE_OFF = "\x1b[?2004h", "\x1b[?2004l"
ASK_CURSOR = "\x1b[6n"  # a program asks where the cursor is (busybox sh does at every prompt)
_ESCAPES = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[@-_]")

STUB = '''#!/usr/bin/env python3
# Stands where `python -m capture.live hook pre|post ...` would be: writes down what the shell hook reported.
import json, os, sys, time
a = sys.argv[1:]
rec = {"t": time.time(), "phase": a[3] if len(a) > 3 else "?"}
for i, x in enumerate(a):
    if x.startswith("--cmd="):
        rec["cmd"] = x[6:]
    elif x == "--exit" and i + 1 < len(a):
        rec["exit"] = int(a[i + 1])
with open(os.environ["HOOK_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(rec) + "\\n")
'''


class Stuck(RuntimeError):
    pass


def lf(path: Path) -> bytes:
    """A repo file with Unix line ends, whatever the checkout gave it."""
    return path.read_bytes().replace(b"\r\n", b"\n")


class Session:
    def __init__(self, part: str, scenario: str, shell: str, theme: str, work: Path, seed: int) -> None:
        self.part, self.scenario, self.shell, self.theme = part, scenario, shell, theme
        self.family, self.path = S.SHELLS[shell]
        self.work, self.home = work, work / "home"
        self.rng = random.Random(seed)
        self.events: list[list] = []
        self.chunks = 0  # typed and printed events so far; the next one gets this number
        self.lines: list[dict] = []
        self.replies: list[int] = []  # events that are the terminal answering a program, not a person typing
        self.paste = self.eof = False
        self.tail = self.since = ""
        self.last_out = self.last_in = time.time()
        self.cols, self.rows = COLS, ROWS
        self.dec = codecs.getincrementaldecoder("utf-8")("replace")
        self.hook_log = work / "hooks.jsonl"

    # -- set-up ---------------------------------------------------------------------------------------

    def prepare(self) -> tuple[list[str], dict[str, str]]:
        shutil.rmtree(self.work, ignore_errors=True)
        (self.work / "bin").mkdir(parents=True)
        self.home.mkdir()
        for name, text in S.FILES.items():
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            if name.endswith(".sh"):
                path.chmod(0o755)
        (self.home / ".gitconfig").write_text("[user]\n\tname = Dev Example\n\temail = dev@example.com\n[advice]\n\tdetachedHead = false\n",
                                              encoding="utf-8", newline="\n")
        for name in ("capture.bash", "capture.zsh"):
            (self.work / name).write_bytes(lf(HOOKS / name))
        stub = self.work / "hook"
        stub.write_text(STUB, encoding="utf-8", newline="\n")
        stub.chmod(0o755)
        self.hook_log.write_text("", encoding="utf-8")
        if self.family == "bash":
            os.symlink(self.path, self.work / "bin" / "bash")  # `bash` typed in the session is this same bash
        env = {"HOME": str(self.home), "USER": "dev", "LOGNAME": "dev", "SHELL": self.path, "TERM": "xterm-256color",
               "LANG": "C.UTF-8", "PATH": f"{self.work / 'bin'}:/usr/local/bin:/usr/bin:/bin", "PAGER": "less",
               "CAPTURE_DIR": str(self.work / "capture"), "CAPTURE_PY": str(stub), "HOOK_LOG": str(self.hook_log),
               "GIT_AUTHOR_DATE": "2026-11-02T10:00:00", "GIT_COMMITTER_DATE": "2026-11-02T10:00:00"}
        setup = S.scenarios(self.part)[self.scenario][2]
        if setup:
            subprocess.run(["sh", "-c", setup], cwd=self.home, env=env, check=True, capture_output=True)
        self.before = self.tree()
        if self.family == "bash":
            rc = self.work / "rc.bash"
            rc.write_text(f"unset HISTFILE\n{S.themes(self.part, 'bash')[self.theme]}\nsource {self.work / 'capture.bash'}\n", encoding="utf-8", newline="\n")
            return [self.path, "--noprofile", "--rcfile", str(rc), "-i"], env
        zdot = self.work / "zdot"
        zdot.mkdir()
        (zdot / ".zshrc").write_text(f"unset HISTFILE\n{S.themes(self.part, 'zsh')[self.theme]}\nsource {self.work / 'capture.zsh'}\n",
                                     encoding="utf-8", newline="\n")
        return [self.path, "-d", "-i"], {**env, "ZDOTDIR": str(zdot)}

    def start(self) -> None:
        argv, env = self.prepare()
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
            os.chdir(self.home)
            os.execve(argv[0], argv, env)
        self.t0 = time.time()
        self.settle()

    # -- the terminal ---------------------------------------------------------------------------------

    def _now(self) -> float:
        return round(time.time() - self.t0, 4)

    def pump(self, seconds: float) -> None:
        """Read whatever the shell prints for this long."""
        end = time.time() + seconds
        while not self.eof:
            left = end - time.time()
            ready, _, _ = select.select([self.fd], [], [], max(left, 0))
            if ready:
                try:
                    data = os.read(self.fd, 65536)
                except OSError:
                    data = b""
                if not data:
                    self.eof = True
                    return
                text = self.dec.decode(data)
                if text:
                    self.events.append([self._now(), "o", text])
                    self.chunks += 1
                    self.last_out = time.time()
                    self.tail = (self.tail + text)[-4000:]
                    self.since += text
                    on, off = self.tail.rfind(PASTE_ON), self.tail.rfind(PASTE_OFF)
                    if on != off:
                        self.paste = on > off
                    if ASK_CURSOR in text:  # a terminal answers on the input side, and a recorder logs the answer as typed
                        column = len(_ESCAPES.sub("", self.tail).replace("\r", "\n").rsplit("\n", 1)[-1]) + 1
                        self.replies.append(self.send(f"\x1b[{self.rows};{column}R"))
            elif left <= 0:
                return

    def send(self, data: str) -> int:
        """Type ``data`` in one write. Returns the number of the event it became."""
        os.write(self.fd, data.encode("utf-8"))
        self.events.append([self._now(), "i", data])
        self.chunks += 1
        self.last_in = time.time()
        return self.chunks - 1

    def keys(self, parts: tuple) -> int | None:
        """Type the parts of a line. Returns the event number of its first key."""
        first = None
        for part in parts:
            if isinstance(part, S.Pause):
                self.pump(part.seconds)
                continue
            if isinstance(part, S.Resize):
                self.cols, self.rows = part.cols, part.rows
                fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", part.rows, part.cols, 0, 0))
                os.kill(self.pid, signal.SIGWINCH)
                self.events.append([self._now(), "r", f"{part.cols}x{part.rows}"])
                self.pump(0.3)
                continue
            if isinstance(part, S.Raw):
                sent = self.send(part.keys)
                self.pump(self.rng.uniform(0.12, 0.3))
            elif isinstance(part, S.Paste):
                sent = self.send(f"\x1b[200~{part.text}\x1b[201~" if self.paste else part.text)
                self.pump(0.25)
            else:
                sent = None
                for ch in part:
                    n = self.send(ch)
                    sent = n if sent is None else sent
                    self.pump(self.rng.uniform(0.03, 0.11))
            first = sent if first is None else first
        return first

    # -- what the hooks said ---------------------------------------------------------------------------

    def hooks(self, phase: str) -> list[dict]:
        out = []
        for line in self.hook_log.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if rec["phase"] == phase:
                out.append(rec)
        return out

    def settle(self, timeout: float = 45.0) -> None:
        """Wait for the shell: nothing printed or typed for QUIET seconds and every hooked command ended."""
        start = time.time()
        while time.time() - start < timeout:
            self.pump(0.05)
            if self.eof:
                return
            if time.time() - max(self.last_out, self.last_in) >= QUIET and len(self.hooks("pre")) == len(self.hooks("post")):
                return
        raise Stuck(f"the shell did not come back within {timeout:.0f} s")

    def wait_text(self, text: str, timeout: float = 20.0) -> None:
        start = time.time()
        while text not in self.since:
            if self.eof or time.time() - start > timeout:
                raise Stuck(f"never saw {text!r}")
            self.pump(0.05)
        self.pump(0.3)

    def wait_hook(self, count: int, timeout: float = 5.0) -> None:
        start = time.time()
        while len(self.hooks("pre")) < count and time.time() - start < timeout:
            self.pump(0.05)

    # -- the script -----------------------------------------------------------------------------------

    def run(self, script: list) -> None:
        waiting: list[dict] = []  # lines typed ahead, not yet matched to a hook
        base = 0  # how many commands the hooks had reported before the first of them
        for act in script:
            before = len(self.hooks("pre"))
            if isinstance(act, S.Shell):
                self.pump(act.think if act.think is not None else self.rng.uniform(0.4, 1.4))
                first = self.keys(act.parts)
                self.since = ""
                last = self.send(act.end)
                line = {"chunk": last if first is None else first, "end_chunk": last, "where": "shell", "how": act.how,
                        "ended_with": "enter" if act.end == S.ENTER else "ctrl-c", "act": act}
                self.lines.append(line)
                if not act.wait:
                    base = base if waiting else before
                    waiting.append(line)
                    continue
                if act.last:
                    self._finish()
                elif act.until is not None:
                    self.wait_hook(before + 1)
                    if act.until:
                        self.wait_text(act.until)
                    else:
                        self.pump(0.6)
                else:
                    self.settle()
                new = self.hooks("pre")[base if waiting else before:]
                expected = waiting + [line]
                if len(new) not in (len(waiting), len(expected)):
                    raise Stuck(f"{len(expected)} line(s) typed, the hooks reported {len(new)} command(s)")
                for typed, hook in zip(expected, new):
                    typed["hook"] = hook
                waiting = []
            else:
                first = self.keys(act.parts)
                self.since = ""
                last = self.send(act.end) if act.end else None
                self.lines.append({"chunk": first if first is not None else last, "end_chunk": last,
                                   "where": "nested shell" if isinstance(act, S.Nested) else "program",
                                   "does": getattr(act, "does", ()), "act": act})
                if act.back:
                    self.settle()
                elif act.until:
                    self.wait_text(act.until)
                else:
                    self.pump(0.45)
                if len(self.hooks("pre")) != before:
                    raise Stuck("a hook fired for keys typed into a program")
        if waiting:
            raise Stuck("the script ended with typed-ahead lines unmatched")

    def _finish(self) -> None:
        start = time.time()
        while not self.eof and time.time() - start < 10:
            self.pump(0.1)
        if not self.eof:
            raise Stuck("the shell did not exit")
        os.waitpid(self.pid, 0)

    # -- the two files --------------------------------------------------------------------------------

    def truth(self) -> dict:
        posts = self.hooks("post")
        pres = self.hooks("pre")
        lines = []
        for line in self.lines:
            row = {"chunk": line["chunk"], "end_chunk": line["chunk"] if line["end_chunk"] is None else line["end_chunk"],
                   "t": self.events_time(line["chunk"]), "where": line["where"]}
            if line["where"] == "shell":
                act, hook = line["act"], line.get("hook")
                row.update(how=act.how, ended_with=line["ended_with"], ran=hook is not None)
                if hook is not None:
                    n = pres.index(hook)
                    row["command"] = hook.get("cmd", "")
                    if n < len(posts) and "exit" in posts[n]:
                        row["exit_code"] = posts[n]["exit"]
                    plain = act.how == "typed" and len(act.parts) == 1 and isinstance(act.parts[0], str)
                    want = act.expect if act.expect is not None else act.parts[0] if plain else None
                    if want is not None and row["command"].strip() != want.strip():
                        raise Stuck(f"typed {want!r}, the hooks reported {row['command']!r}")
                    if act.unhooked:
                        raise Stuck("the hooks reported a line they are meant to leave out")
                elif act.unhooked:
                    row["unhooked"] = True  # it ran; the hooks leave it out on purpose
                elif act.end == S.ENTER and act.how == "typed":
                    raise Stuck(f"an ordinary typed line did not run: {act.parts!r}")
            if line.get("does"):
                row["does"] = [list(d) for d in line["does"]]
            if getattr(S, "MARKS", False):  # the sessions set: how the line ended, and the event starts written in the script
                act = line["act"]
                row["ended_with"] = {S.ENTER: "enter", S.CTRL_C: "ctrl-c", S.CTRL_D: "ctrl-d"}.get(act.end, "other")
                if act.mark:
                    row["mark"] = act.mark
            lines.append(row)
        lines += [{"chunk": n, "end_chunk": n, "t": self.events_time(n), "where": "terminal reply"} for n in self.replies]
        lines.sort(key=lambda r: r["chunk"])
        steps = [r for r in lines if r.get("ran")]
        if len(steps) != len(pres):
            raise Stuck(f"{len(pres)} hook calls, {len(steps)} lines matched")
        out = {"format": "steps-truth-v1", "synthetic": True, "part": self.part, "scenario": self.scenario, "shell": self.shell,
               "theme": self.theme, "chunks": self.chunks, "steps": len(steps)}
        if getattr(S, "TRACK_FILES", False):
            after = self.tree()
            out["files"] = ([{"path": p, "change": "created"} for p in sorted(set(after) - set(self.before))]
                            + [{"path": p, "change": "modified"} for p in sorted(set(after) & set(self.before)) if after[p] != self.before[p]]
                            + [{"path": p, "change": "deleted"} for p in sorted(set(self.before) - set(after))])
        return {**out, "lines": lines}

    def tree(self) -> dict[str, str]:
        """Every file in the home folder (outside .git) and a hash of what it holds."""
        out = {}
        for path in sorted(self.home.rglob("*")):
            rel = path.relative_to(self.home).as_posix()
            if path.is_file() and not path.is_symlink() and ".git" not in rel.split("/"):
                out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        return out

    def events_time(self, chunk: int) -> float:
        n = -1
        for ev in self.events:
            if ev[1] in ("i", "o"):
                n += 1
                if n == chunk:
                    return ev[0]
        raise IndexError(chunk)

    def cast(self) -> str:
        header = {"version": 2, "width": COLS, "height": ROWS, "timestamp": STARTED,
                  "env": {"SHELL": self.path, "TERM": "xterm-256color"},
                  "title": f"{getattr(S, 'TITLE', 'SYNTHETIC steps v1')} ({self.part}): {self.scenario}, {self.shell}, {self.theme} prompt"}
        return "\n".join([json.dumps(header)] + [json.dumps(ev, ensure_ascii=False) for ev in self.events]) + "\n"


def record(job: tuple[str, str, str, str, str, str]) -> dict:
    part, scenario, shell, theme, out, tmp = job
    name = f"{scenario}-{shell}-{theme}"
    for attempt in (1, 2, 3):  # a loaded machine can make a wait time out; the session is rebuilt from nothing
        # a fresh folder each attempt: a program the killed shell left running can keep the last one from being removed
        work = Path(tmp) / (name if attempt == 1 else f"{name}.{attempt}")
        session = Session(part, scenario, shell, theme, work, seed=int(hashlib.sha256(name.encode()).hexdigest()[:8], 16))
        try:
            session.start()
            session.run(S.script(part, scenario, session.family))
            truth = session.truth()
            break
        except Stuck as exc:
            try:
                os.kill(session.pid, signal.SIGKILL)
                os.waitpid(session.pid, 0)
            except (OSError, AttributeError):
                pass
            if attempt == 3:
                return {"id": name, "error": f"{exc} (near: {session.tail[-160:]!r})"}
    Path(out, f"{name}.cast").write_text(session.cast(), encoding="utf-8", newline="\n")
    head = json.dumps({"id": name, **{k: v for k, v in truth.items() if k != "lines"}}, ensure_ascii=False)
    rows = ",\n".join("  " + json.dumps(row, ensure_ascii=False) for row in truth["lines"])  # one typed line per row
    Path(out, f"{name}.truth.json").write_text(f'{head[:-1]}, "lines": [\n{rows}\n]}}\n', encoding="utf-8", newline="\n")
    return {"id": name, "scenario": scenario, "shell": shell, "theme": theme, "chunks": truth["chunks"],
            "lines": sum(r["where"] != "terminal reply" for r in truth["lines"]), "steps": truth["steps"], "attempts": attempt}


def versions() -> dict[str, str]:
    out = {}
    for name, (family, path) in S.SHELLS.items():
        flag = ["-c", "echo $BASH_VERSION"] if family == "bash" else ["-c", "echo $ZSH_VERSION"]
        out[name] = subprocess.run([path, *flag], capture_output=True, text=True, check=True).stdout.strip()
    return out


def main(argv: list[str] | None = None) -> int:
    global S
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set", choices=("steps", "screens", "sessions"), default="steps",
                        help="steps: scenarios.py (SYNTHETIC_steps_v1); screens: screen_scenarios.py (SYNTHETIC_screens_v1); "
                             "sessions: session_scenarios.py (SYNTHETIC_sessions_v1)")
    parser.add_argument("--part", required=True, help="which part of the set to record (the set's PARTS)")
    parser.add_argument("--out", type=Path, required=True, help="where its files go (the folder named for the part)")
    parser.add_argument("--only", nargs="+", default=None, help="scenario names (default: all)")
    parser.add_argument("--shell", nargs="+", default=None, help="shell names (default: all)")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--tmp", default="/tmp/stepset")
    args = parser.parse_args(argv)
    if args.set in ("screens", "sessions"):
        S = importlib.import_module(f"{args.set[:-1]}_scenarios")  # the pool's workers are forked, so they see this one too
    if args.part not in S.PARTS:
        parser.error(f"--part must be one of {', '.join(S.PARTS)}")
    args.out.mkdir(parents=True, exist_ok=True)
    jobs = [(args.part, s, sh, th, str(args.out), args.tmp) for s, sh, th in S.plan(args.part)
            if (not args.only or s in args.only) and (not args.shell or sh in args.shell)]
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(record, jobs))
    failed = [r for r in results if "error" in r]
    for r in results:
        print(json.dumps(r, ensure_ascii=False))
    if not args.only and not args.shell and not failed:
        manifest = {"format": "steps-set-v1", "synthetic": True, "part": args.part, "shells": versions(),
                    "hooks_sha256": {n: hashlib.sha256(lf(HOOKS / n)).hexdigest() for n in ("capture.bash", "capture.zsh")},
                    "recordings": sorted(({k: v for k, v in r.items() if k != "attempts"} for r in results), key=lambda r: r["id"])}
        (args.out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(results) - len(failed)} recorded, {len(failed)} failed", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
