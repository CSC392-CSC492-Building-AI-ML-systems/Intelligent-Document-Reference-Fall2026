"""Capture hooks and hint hooks loaded in one shell (KAN-135).

Use case 3 needs both running: capture records every command, and the hint hook
asks for a hint when one fails. They attach to the same shell events (bash's DEBUG
trap and PROMPT_COMMAND, zsh's preexec and precmd), so each test loads both, in
either order, into a real interactive shell, runs a few commands and checks:

* every command gives exactly one capture event, with the right exit code;
* every failed command gives at most one hint request (here exactly one: the fake
  API answers), with the same exit code;
* a command typed with a leading space is left alone by both: not recorded, not sent.

Bash runs without bash-preexec, and with it loaded before or after the hooks.
bash-preexec isn't vendored here: the test fetches one pinned commit and checks its
hash, and skips with the reason when it can't. Its DEBUG trap ignores commands whose
stdout isn't a terminal unless ``__bp_delay_install`` is set (that's how its own test
suite runs it), so the piped shells set it and then install it the normal way, at the
next prompt. Zsh tests skip where zsh isn't installed; CI on Linux installs it.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import pytest

from contracts import loads_session, validate_session

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
HINTS = REPO / "knowledge" / "copilot" / "hooks"

BASH_PREEXEC_COMMIT = "b73ed5f7f953207b958f15b1773721dded697ac3"  # tag 0.6.0
BASH_PREEXEC_URL = f"https://raw.githubusercontent.com/rcaloras/bash-preexec/{BASH_PREEXEC_COMMIT}/bash-preexec.sh"
BASH_PREEXEC_SHA256 = "998f4d5e9dd82e254463228cc6caa4d40125ae79b31d5a16a2a2f49357f0c160"


def find_shell(name):
    if os.name == "nt":  # "bash" on PATH can be the WSL launcher
        git = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / f"{name}.exe"
        return str(git) if git.exists() else None
    return shutil.which(name)


BASH = find_shell("bash")
ZSH = find_shell("zsh")


class FakeHintApi:
    """Answers every hint request with one line and records what was sent."""

    def __init__(self):
        fake = self
        self.requests: list[dict] = []
        self.lock = threading.Lock()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                with fake.lock:
                    fake.requests.append({k: v[0] for k, v in parse_qs(body).items()})
                data = b"autodocs: try this"
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def hint_api():
    api = FakeHintApi()
    yield api
    api.close()


@pytest.fixture(scope="session")
def bash_preexec(tmp_path_factory):
    try:
        with urllib.request.urlopen(BASH_PREEXEC_URL, timeout=20) as r:
            data = r.read()
    except OSError as e:
        pytest.skip(f"bash-preexec could not be fetched from {BASH_PREEXEC_URL}: {e}")
    if hashlib.sha256(data).hexdigest() != BASH_PREEXEC_SHA256:
        pytest.fail("bash-preexec at the pinned commit changed: check it before updating the hash")
    path = tmp_path_factory.mktemp("bash-preexec") / "bash-preexec.sh"
    path.write_bytes(data)
    return path


def _cli(*args, **kw):
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    return subprocess.run([sys.executable, "-m", "capture.live", *args], capture_output=True, text=True, env=env, **kw)


# `fails N ...` exits with N. The leading-space command carries a value that must reach neither stage.
# `(fails 4)` is a subshell: bash runs no DEBUG trap before it, in the shell itself.
COMMANDS = ["fails 3", "true", "(fails 4)", "fails 5 --again", " fails 7 private-value", "echo done"]
# `exit` never returns to a prompt, so it stays open (no exit code) until the capture stops
RECORDED = [("fails 3", 3), ("true", 0), ("(fails 4)", 4), ("fails 5 --again", 5), ("echo done", 0), ("exit 0", None)]
HINTED = [("fails 3", "3"), ("fails 5 --again", "5")]
# bash-preexec runs no preexec for a subshell, so with it the hint hook can't send one
MAY_HINT = [("(fails 4)", "4")]


def run_both(tmp_path, api, shell, shell_name, load, histcontrol=None, commands=COMMANDS, hinted=HINTED):
    """Start a capture, run `commands` in a shell that loads `load` lines first, stop; return the session text, events, hint requests and the finished shell."""
    d = tmp_path / "s"
    r = _cli("start", "--dir", str(d), "--shell", shell_name, "--source", "t", "--consent", "synthetic",
             "--license", "none")
    assert r.returncode == 0, r.stderr
    env_sh = tmp_path / "capture-env.sh"
    env_sh.write_text(r.stdout, encoding="utf-8", newline="\n")
    tty = tmp_path / "tty"
    lines = ['fails() { return "$1"; }', *([histcontrol] if histcontrol else [])]
    lines += [line.format(capture=env_sh.as_posix(), log=(tmp_path / "log").as_posix()) for line in load]
    lines += [*commands, "exit 0", ""]
    zdot = tmp_path / "zdot"  # empty ZDOTDIR: no user rc, no new-user wizard
    zdot.mkdir()
    env = {**os.environ, "AUTODOCS_HINTS_URL": api.url, "AUTODOCS_HINTS_TTY": tty.as_posix(), "HISTFILE": os.devnull,
           "AUTODOCS_HINTS_DIR": (tmp_path / "hints").as_posix(), "ZDOTDIR": str(zdot)}
    env.pop("HISTCONTROL", None)
    done = subprocess.run(shell, input="\n".join(lines), text=True, capture_output=True, cwd=tmp_path, env=env,
                          timeout=90, start_new_session=os.name != "nt")
    r = _cli("stop", "--dir", str(d))
    assert r.returncode == 0, r.stderr + done.stderr
    text = (d / "session.events.jsonl").read_text(encoding="utf-8")
    h, evs = loads_session(text)
    assert validate_session(h, evs) == []
    # hint requests run in the background; wait until the shell's children are done with them
    deadline = time.monotonic() + 10
    while len(api.requests) < len(hinted) and time.monotonic() < deadline:
        time.sleep(0.05)
    time.sleep(0.3)  # a duplicate would arrive about now
    return text, evs, list(api.requests), done


def commands_of(evs):
    return [(e["command"], e["exit_code"]) for e in evs if e["type"] == "command"]


def check(text, evs, requests, done):
    commands = commands_of(evs)
    # lines typed after the first hook loaded (loading the second one) are ordinary commands too
    assert ("fails 3", 3) in commands, done.stderr
    assert commands[commands.index(("fails 3", 3)):] == RECORDED, done.stderr
    sent = sorted((r["command"], r["exit_code"]) for r in requests)
    assert sent in (HINTED, sorted(HINTED + MAY_HINT)), done.stderr
    assert "private-value" not in text and not any("private-value" in str(r) for r in requests)
    assert "capture hook" not in done.stderr  # the capture hook never failed quietly
    for complaint in ("unbound variable", "parameter not set", "command not found"):
        assert complaint not in done.stderr


SRC_HINTS_BASH = f"source '{(HINTS / 'autodocs-hints.bash').as_posix()}'"
SRC_HINTS_ZSH = f"source '{(HINTS / 'autodocs-hints.zsh').as_posix()}'"
SRC_CAPTURE = "source '{capture}'"
# bash-preexec installs itself at the next prompt, and each piped line is read at its own prompt
BP = ["__bp_delay_install=1", "source '{bp}'", "__bp_install_after_session_init"]

BASH_LOADS = {
    "capture-then-hints": [SRC_CAPTURE, SRC_HINTS_BASH],
    "hints-then-capture": [SRC_HINTS_BASH, SRC_CAPTURE],
    "bash-preexec, capture-then-hints": [*BP, SRC_CAPTURE, SRC_HINTS_BASH],
    "bash-preexec, hints-then-capture": [*BP, SRC_HINTS_BASH, SRC_CAPTURE],
    # capture started in a shell that already runs bash-preexec's DEBUG trap, hints loaded later
    "capture, then bash-preexec, then hints": [SRC_CAPTURE, *BP, SRC_HINTS_BASH],
    # everything on one line, before bash-preexec's first prompt installs its trap
    "all before the first prompt": ["; ".join([*BP, SRC_CAPTURE, SRC_HINTS_BASH])],
    # the user's own PROMPT_COMMAND (VTE, `history -a`, direnv ...): set before, or put in front of ours later
    "user PROMPT_COMMAND array, hints, capture": ["PROMPT_COMMAND=('true user-pc')", SRC_HINTS_BASH, SRC_CAPTURE],
    "capture, user PROMPT_COMMAND in front, hints": [SRC_CAPTURE, 'PROMPT_COMMAND="true user-pc; $PROMPT_COMMAND"',
                                                      SRC_HINTS_BASH],
}


@pytest.mark.skipif(not BASH, reason="bash is not installed")
@pytest.mark.parametrize("histcontrol", [None, "HISTCONTROL=ignorespace"], ids=["no-histcontrol", "ignorespace"])
@pytest.mark.parametrize("load", list(BASH_LOADS))
def test_bash_both_hooks(load, histcontrol, hint_api, tmp_path, request):
    lines = BASH_LOADS[load]
    if any("{bp}" in line for line in lines):
        bp = request.getfixturevalue("bash_preexec").as_posix()
        lines = [line.replace("{bp}", bp) for line in lines]
    text, evs, requests, done = run_both(tmp_path, hint_api, [BASH, "--norc", "--noprofile", "-i"], "bash", lines, histcontrol)
    check(text, evs, requests, done)


@pytest.mark.skipif(not ZSH, reason="zsh is not installed")
@pytest.mark.parametrize("histignorespace", [None, "setopt histignorespace"], ids=["default", "histignorespace"])
@pytest.mark.parametrize("load", [[SRC_CAPTURE, SRC_HINTS_ZSH], [SRC_HINTS_ZSH, SRC_CAPTURE]],
                         ids=["capture-then-hints", "hints-then-capture"])
def test_zsh_both_hooks(load, histignorespace, hint_api, tmp_path):
    text, evs, requests, done = run_both(tmp_path, hint_api, [ZSH, "-f", "+Z", "-i"], "zsh", load, histignorespace)
    check(text, evs, requests, done)


# Shell options and other users of the same hooks (review R6-robust-1, -2, -4, -5, -6). Bash without
# bash-preexec, unless the load says otherwise.
USER_TRAP = "trap 'echo \"U:$BASH_COMMAND:$?:$_\" >> {log}' DEBUG"  # logs each command with the $? and $_ it sees
BLOCKER = "trap '[[ $BASH_COMMAND != *blockme* ]]' DEBUG"  # under extdebug, its nonzero status skips the command


def _bash(request, load):
    if any("{bp}" in line for line in load):
        bp = request.getfixturevalue("bash_preexec").as_posix()
        load = [line.replace("{bp}", bp) for line in load]
    return load


@pytest.mark.skipif(not BASH, reason="bash is not installed")
# (not with bash-preexec 0.6.0: a set -e shell running it exits at the first `! true` without capture too)
@pytest.mark.parametrize("load", [[SRC_CAPTURE], [SRC_CAPTURE, SRC_HINTS_BASH], [SRC_HINTS_BASH, SRC_CAPTURE]],
                         ids=["capture", "capture-then-hints", "hints-then-capture"])
def test_bash_set_e_shell_survives(load, hint_api, tmp_path, request):
    # set -e: a hook that returns nonzero from the DEBUG trap or PROMPT_COMMAND would end the shell
    commands = ["", "true", "", "! true", "fails 3 || true", "(true)", "echo end-of-session"]
    text, evs, requests, done = run_both(tmp_path, hint_api, [BASH, "--norc", "--noprofile", "-i"], "bash",
                                         ["set -e", *_bash(request, load)], commands=commands, hinted=[])
    assert "end-of-session" in done.stdout, done.stderr
    assert commands_of(evs)[-6:] == [("true", 0), ("! true", 1), ("fails 3 || true", 0), ("(true)", 0),
                                     ("echo end-of-session", 0), ("exit 0", None)], done.stderr


@pytest.mark.skipif(not BASH, reason="bash is not installed")
def test_bash_user_debug_trap_keeps_running(hint_api, tmp_path):
    # a DEBUG trap set before capture keeps running for every command, with the $? and $_ it sees without capture
    commands = ["true lastarg_x", "fails 3", "echo after", "echo end-of-session"]
    text, evs, requests, done = run_both(tmp_path, hint_api, [BASH, "--norc", "--noprofile", "-i"], "bash",
                                         [USER_TRAP, SRC_CAPTURE], commands=commands, hinted=[])
    log = (tmp_path / "log").read_text()
    for line in ["U:fails 3:0:lastarg_x", "U:echo after:3:3", "U:echo end-of-session:0:after"]:
        assert line in log.splitlines(), log
    assert commands_of(evs)[-5:] == [("true lastarg_x", 0), ("fails 3", 3), ("echo after", 0),
                                     ("echo end-of-session", 0), ("exit 0", None)], done.stderr


@pytest.mark.skipif(not BASH, reason="bash is not installed")
def test_bash_user_extdebug_trap_still_skips_commands(hint_api, tmp_path):
    commands = ["fails 3", "echo blockme-ran", "echo end-of-session"]
    text, evs, requests, done = run_both(tmp_path, hint_api, [BASH, "--norc", "--noprofile", "-i"], "bash",
                                         ["shopt -s extdebug", BLOCKER, SRC_CAPTURE], commands=commands, hinted=[])
    assert "blockme-ran" not in done.stdout and "end-of-session" in done.stdout, done.stderr
    recorded = commands_of(evs)
    assert ("fails 3", 3) in recorded and ("echo end-of-session", 0) in recorded


@pytest.mark.skipif(not BASH, reason="bash is not installed")
@pytest.mark.parametrize("load", [[SRC_CAPTURE], [SRC_HINTS_BASH, SRC_CAPTURE], [*BP, SRC_CAPTURE]],
                         ids=["capture", "hints-then-capture", "bash-preexec"])
def test_bash_last_argument_and_repeats(load, hint_api, tmp_path, request):
    # $_ is the user's, not the hook's; a command repeated under ignoreboth (Ubuntu's default) is recorded each time
    commands = ["mkdir -p d1 && cd $_ && pwd", "cd ..", "true lastarg_x", 'echo "LAST:$_"',
                "fails 3", "fails 3", "fails 3", "(fails 4)", "true"]
    text, evs, requests, done = run_both(tmp_path, hint_api, [BASH, "--norc", "--noprofile", "-i"], "bash",
                                         _bash(request, load), histcontrol="HISTCONTROL=ignoreboth",
                                         commands=commands, hinted=[])
    assert "LAST:lastarg_x" in done.stdout and done.stdout.count("/d1") == 1, done.stderr
    recorded = commands_of(evs)
    assert recorded[recorded.index(("mkdir -p d1 && cd $_ && pwd", 0)):] == [
        ("mkdir -p d1 && cd $_ && pwd", 0), ("cd ..", 0), ("true lastarg_x", 0), ('echo "LAST:$_"', 0),
        ("fails 3", 3), ("fails 3", 3), ("fails 3", 3), ("(fails 4)", 4), ("true", 0), ("exit 0", None)], done.stderr


@pytest.mark.skipif(not BASH, reason="bash is not installed")
@pytest.mark.parametrize("load", [[SRC_CAPTURE, SRC_HINTS_BASH], [*BP, SRC_CAPTURE, SRC_HINTS_BASH]],
                         ids=["capture-then-hints", "bash-preexec"])
@pytest.mark.parametrize("option", ["set -u", "set -T"])
def test_bash_shell_options(option, load, hint_api, tmp_path, request):
    text, evs, requests, done = run_both(tmp_path, hint_api, [BASH, "--norc", "--noprofile", "-i"], "bash",
                                         [option, *_bash(request, load), "f() {{ true a; true b; }}", "f"])  # load lines go through str.format
    check(text, evs, requests, done)


@pytest.mark.skipif(not ZSH, reason="zsh is not installed")
@pytest.mark.parametrize("option", ["setopt nounset", "setopt errexit"])
def test_zsh_shell_options(option, hint_api, tmp_path):
    commands = ["true", "", "fails 3 || true", "! true", "echo end-of-session"]
    text, evs, requests, done = run_both(tmp_path, hint_api, [ZSH, "-f", "+Z", "-i"], "zsh",
                                         [option, SRC_CAPTURE, SRC_HINTS_ZSH], commands=commands, hinted=[])
    assert "end-of-session" in done.stdout, done.stderr
    assert "parameter not set" not in done.stderr
    assert commands_of(evs)[-5:] == [("true", 0), ("fails 3 || true", 0), ("! true", 1), ("echo end-of-session", 0),
                                     ("exit 0", None)], done.stderr
