"""The status line on the bottom row of a recorded terminal (hooks/status.sh, capture/live/status.py)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from capture.live import Session
from capture.live.session import read_cast_lenient
from capture.live.status import STATUS_ROOM, STATUS_START, reply_line, strip_status

REPO = Path(__file__).resolve().parents[3]
HOOKS = REPO / "capture" / "live" / "hooks"
DRAW = STATUS_START + "\x1b[24;1H\x1b[2K * AutoDocs recording | 2 commands \x1b[0m\x1b8"
FIRST = STATUS_ROOM + STATUS_START + "\x1b[1;23r\x1b[24;1H\x1b[2K * AutoDocs recording | 0 commands \x1b[0m\x1b8"
HIDE = STATUS_START + "\x1b[r\x1b[24;1H\x1b[0m\x1b[2K\x1b8"


def _text(events):
    return "".join(e[2] for e in events if e[1] == "o")


def test_the_hooks_draw_what_the_filter_removes():
    """status.sh writes its escapes in printf's octal form; they must stay the ones strip_status looks for."""
    sh = (HOOKS / "status.sh").read_text(encoding="utf-8")
    start = STATUS_START.replace("\x1b7", r"\0337").replace("\x1b", r"\033")
    room = STATUS_ROOM.replace("\x1b", r"\033")
    draws = [ln for ln in sh.splitlines() if ln.lstrip().startswith("printf ")]
    assert len(draws) == 4 and all(start in ln and ln.rstrip(" \\").endswith((r"\0338'", '"')) for ln in draws)
    assert sum(room + start in ln for ln in draws) == 1
    assert all(r"\0338" in ln for ln in draws)


def test_strip_removes_every_drawing_and_nothing_else():
    events = [[0.1, "o", "$ "], [0.2, "i", "l"], [0.3, "o", "ls\r\n" + HIDE + "a.txt\r\n$ " + FIRST],
              [0.4, "o", DRAW], [0.5, "r", "80x24"], [0.6, "o", "e" + DRAW + "cho"]]
    out = strip_status(events)
    assert _text(out) == "$ ls\r\na.txt\r\n$ echo"
    assert [e[1] for e in out] == ["o", "i", "o", "r", "o"]  # the event that was only a drawing is gone
    assert out[1] == [0.2, "i", "l"] and out[3] == [0.5, "r", "80x24"]


def test_strip_leaves_a_recording_without_the_line_alone():
    events = [[0.1, "o", "\x1b7saved\x1b8 and \x1b[0;7mreverse\x1b[0m"], [0.2, "o", "tail \x1bD\x1bM"], [0.3, "o", "x"]]
    assert strip_status(events) == events
    assert strip_status([[0.1, "o", "ends in an escape \x1b"]]) == [[0.1, "o", "ends in an escape \x1b"]]


@pytest.mark.parametrize("drawing", [DRAW, FIRST, HIDE])
def test_strip_removes_a_drawing_cut_anywhere_by_the_recorder(drawing):
    whole = "before" + drawing + "after"
    for cut in range(1, len(whole)):
        out = strip_status([[1.0, "o", whole[:cut]], [1.1, "o", whole[cut:]]])
        assert _text(out) == "beforeafter", cut
    three = strip_status([[1.0, "o", "before" + drawing[:5]], [1.1, "o", drawing[5:9]], [1.2, "o", drawing[9:] + "after"]])
    assert _text(three) == "beforeafter"


def test_the_raw_cast_is_read_without_the_line():
    cast = "\n".join([json.dumps({"version": 2, "width": 80, "height": 24, "timestamp": 1}),
                      json.dumps([0.1, "o", "$ echo hi\r\nhi\r\n" + FIRST + "$ "]), ""])
    rec, skipped = read_cast_lenient(cast)
    assert skipped == 0 and _text(rec.events) == "$ echo hi\r\nhi\r\n$ "


def test_a_session_output_and_saved_cast_never_hold_the_line(tmp_path):
    s = Session.start(tmp_path, source="S", consent="C", license="L", memory=False)
    t0 = s.state["started_epoch"]
    s.preexec("echo hi", "/tmp", t=1.0)
    s.precmd(0, t=2.0)
    s.raw_cast_path.write_text("\n".join([
        json.dumps({"version": 2, "width": 80, "height": 24, "timestamp": t0}),
        json.dumps([0.5, "o", FIRST + "$ echo hi\r\n"]), json.dumps([1.2, "o", HIDE + "hi\r\n"]),
        json.dumps([1.9, "o", DRAW[:20]]), json.dumps([1.95, "o", DRAW[20:]]), ""]), encoding="utf-8")
    out = s.stop(t=3.0)
    events = [json.loads(ln) for ln in out.read_text(encoding="utf-8").splitlines()[1:]]
    assert [e["output"] for e in events if e["type"] == "command"] == ["hi"]
    saved = (tmp_path / "session.cast").read_text(encoding="utf-8")
    assert "AutoDocs" not in saved and "0;27;7m" not in saved


def test_reply_line():
    assert reply_line(3, 2) == "status 3 2"
    assert reply_line(0, None) == "status 0 -"
    assert reply_line(None, 0) == "status 0 0"


def _hook(d, *args):
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    return subprocess.run([sys.executable, "-m", "capture.live", "hook", *args, "--dir", str(d)], env=env,
                          capture_output=True, text=True, cwd=REPO)


def test_hook_post_prints_counts_only_when_asked(tmp_path):
    Session.start(tmp_path, source="S", consent="C", license="L", memory=False)
    assert _hook(tmp_path, "pre", "--cmd=echo hi").stdout == ""
    assert _hook(tmp_path, "post").stdout == ""
    _hook(tmp_path, "pre", "--cmd=echo again")
    assert _hook(tmp_path, "post", "--status").stdout.strip() == "status 2 -"  # spool mode: nothing scrubbed yet


def test_hook_post_says_stopped_when_the_capture_is_gone(tmp_path):
    r = _hook(tmp_path, "post", "--status")
    assert r.returncode == 0 and r.stdout.strip() == "stopped"
    assert _hook(tmp_path, "post").stdout == ""


def test_the_daemon_reply_counts_commands_and_hidden_values(tmp_path):
    from capture.live.daemon import CaptureDaemon

    s = Session.start(tmp_path, source="S", consent="C", license="L", memory=True)
    d = CaptureDaemon(s)
    d.handle({"op": "pre", "cmd": "export DB_PASSWORD=" + "hunter2" * 2, "cwd": "/tmp", "t": 1.0})
    reply = d.handle({"op": "post", "exit": 0, "t": 2.0})
    assert reply["ok"] and reply["commands"] == 1 and reply["hidden"] == 1
    assert "hunter2" not in json.dumps(reply)


# -- the line in a real terminal: each shell in a pty, the screen read with pyte ------------------------

pty = pytest.importorskip("pty") if os.name != "nt" else None
ROWS, COLS = 12, 72


class _Terminal:
    def __init__(self, argv, env):
        import fcntl
        import struct
        import termios

        import pyte

        self.screen = pyte.Screen(COLS, ROWS)
        self.stream = pyte.ByteStream(self.screen)
        self.raw = b""
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.execvpe(argv[0], argv, env)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))

    def until(self, done, timeout=30.0):
        import select

        end = time.time() + timeout
        while time.time() < end:
            if select.select([self.fd], [], [], 0.05)[0]:
                try:
                    data = os.read(self.fd, 65536)
                except OSError:
                    break
                self.raw += data
                self.stream.feed(data)
            elif done(self):
                return True
        return done(self)

    def send(self, text):
        os.write(self.fd, text.encode())

    @property
    def bottom(self):
        return self.screen.display[ROWS - 1].strip()

    def close(self):
        import signal

        for close in (lambda: os.close(self.fd), lambda: os.kill(self.pid, signal.SIGKILL),
                      lambda: os.waitpid(self.pid, 0)):
            try:
                close()
            except OSError:
                pass


def _shell(tmp_path, shell, **extra):
    home = tmp_path / "home"
    home.mkdir()
    (home / ".zshrc").write_text("PS1='%% '\n")
    (home / ".bashrc").write_text("PS1='$ '\n")
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "TERM": "xterm-256color", "LANG": "en_US.UTF-8",
           "PYTHONPATH": str(REPO), "CAPTURE_PY": sys.executable, "CAPTURE_DIR": str(tmp_path / "run"), **extra}
    Session.start(tmp_path / "run", source="S", consent="C", license="L", memory=False)
    argv = [shell, "-d", "-i"] if shell == "zsh" else [shell, "--rcfile", str(home / ".bashrc"), "-i"]
    term = _Terminal(argv, env)
    # zsh -d: without the machine's own zshrc (Ubuntu's runs compinit, which can stop to ask a question).
    # Wait for the first prompt before typing.
    assert term.until(lambda t: t.screen.display[t.screen.cursor.y].strip() in ("%", "$")), term.screen.display
    term.send(f"cd {tmp_path} && source {HOOKS}/capture.{shell}\n")
    return term


SHELLS = [pytest.param(s, marks=pytest.mark.skipif(os.name == "nt" or not shutil.which(s), reason=f"needs {s} and a pty"))
          for s in ("bash", "zsh")]


@pytest.mark.parametrize("shell", SHELLS)
def test_the_line_is_on_the_bottom_row_at_a_prompt_and_gone_while_a_command_runs(tmp_path, shell):
    term = _shell(tmp_path, shell)
    try:
        assert term.until(lambda t: "AutoDocs recording" in t.bottom), term.screen.display
        assert term.screen.margins is not None and term.screen.margins.bottom == ROWS - 2  # the row is reserved
        term.send("echo one; echo two\n")
        assert term.until(lambda t: "2 commands" not in t.bottom and "1 command" in t.bottom), term.screen.display
        assert "●" in term.bottom and "·" in term.bottom
        term.send("seq 1 40\n")  # more than a window of output: it scrolls above the line
        assert term.until(lambda t: "2 commands" in t.bottom), term.screen.display
        assert term.screen.display[ROWS - 3].strip() == "40"
        term.send("seq 1 3 | less\n")
        assert term.until(lambda t: "(END)" in t.bottom), term.screen.display  # less has the whole window
        assert term.screen.margins is None or term.screen.margins.bottom == ROWS - 1
        term.send("q")
        assert term.until(lambda t: "3 commands" in t.bottom), term.screen.display
    finally:
        term.close()


@pytest.mark.parametrize("shell", SHELLS)
def test_the_line_can_be_turned_off_and_falls_back_to_ascii(tmp_path, shell):
    (tmp_path / "off").mkdir()
    off = _shell(tmp_path / "off", shell, CAPTURE_STATUS="off")
    try:
        off.send("echo marker-$((40 + 2))\n")
        assert off.until(lambda t: any("marker-42" == ln.strip() for ln in t.screen.display))
        off.until(lambda t: False, timeout=1.0)
        assert b"AutoDocs" not in off.raw and b"0;27;7m" not in off.raw and off.screen.margins is None
    finally:
        off.close()
    (tmp_path / "c").mkdir()
    plain = _shell(tmp_path / "c", shell, LANG="C")
    try:
        assert plain.until(lambda t: "* AutoDocs recording | 0 commands" in t.bottom), plain.screen.display
    finally:
        plain.close()
