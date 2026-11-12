"""Acceptance tests for the terminal copilot (KAN-98), run on the mock sessions.

Most hook tests start a real interactive shell with its input piped in and point the
hint at a file instead of the terminal; one drives each shell through a real pty. Zsh
tests skip where zsh isn't installed, and the pty test skips on Windows.
"""
import http.client
import os
import shutil
import subprocess
import threading
import time
from functools import cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import pytest

import copilot
from copilot.api import MAX_BODY, HintServer
from copilot.hints import Hinter, hint_line
from sessions.mock import Event, load_answer_key, load_sessions
from sessions.tools import SessionTools, program

HOOKS = Path(copilot.__file__).parent / "hooks"
SECRET = load_answer_key()["secret"]["text"]


@cache
def hinter():
    return Hinter(SessionTools(load_sessions()))


@pytest.mark.parametrize("command, exit_code, cwd, expected", [
    ("sudo nginx -t", 1, "/etc/nginx", "edit /etc/nginx/sites-available/default"),
    ("sudo systemctl restart nginx", 1, "/etc/nginx", "sudo chown"),
    ("python3 -m venv .venv", 1, "/home/dev/search-service", "python3.11-venv"),
    ("psql -U app -d appdb -c 'SELECT 1;'", 2, "/home/ops", "pg_hba.conf"),
    ("npm ci", 1, "/home/dev/docs-site", "nvm"),
])
def test_a_failure_fixed_before_gets_what_worked(command, exit_code, cwd, expected):
    hint = hinter().hint(command, exit_code, cwd=cwd, columns=300)
    assert hint is not None
    assert hint.text.startswith("autodocs: ") and expected in hint.text
    assert hint.fix.success.citation in hint.text


def test_a_small_difference_in_the_command_still_matches():
    assert hinter().hint("nginx -t", 1) is not None  # no sudo, other directory
    assert hinter().hint("python3 -m venv env", 1) is not None


@pytest.mark.parametrize("command, exit_code", [
    ("sudo nginx -t", 0),  # it worked
    ("sudo nginx -t", 130),  # Ctrl-C
    ("sudo systemctl restart postgresql", 1),  # same words, different service
    ("python3 -m pytest", 1),  # same program, different job
    ("ls /tmp", 2),  # never seen
    ("npm run build", 1),  # failed before, but never fixed
    ("   ", 1),
])
def test_no_hint_when_there_is_nothing_useful_to_say(command, exit_code):
    assert hinter().hint(command, exit_code) is None


def test_program_looks_past_sudo_options_and_variables():
    assert program('sudo -u postgres psql -d appdb -c "SELECT 1"') == "psql"
    assert program("PGPASSWORD=x FOO=y sudo -n pg_dump app") == "pg_dump"
    assert program("") == ""


def test_hints_never_use_secret_events():
    for event in load_sessions():
        if event.kind == "command":
            hint = hinter().hint(event.command, event.exit_code or 1, columns=500)
            assert hint is None or SECRET not in hint.text


@pytest.mark.parametrize("columns", [20, 40, 60, 100, 300])
def test_a_hint_is_one_line_that_fits_the_terminal(columns):
    text = hinter().hint("sudo nginx -t", 1, columns=columns).text
    assert "\n" not in text and len(text) < columns


def test_session_data_cannot_send_escape_codes_to_the_terminal():
    text = hint_line("bad \x1b]0;pwned\x07 reason", ["rm\x1b[2J\nfile\x9b"], "session a @ 00:00:00Z", 200)
    assert all(c.isprintable() for c in text)


def test_a_narrow_terminal_shortens_the_steps_first_then_drops_the_citation():
    line = hint_line("a reason", ["a long command " * 5], "session abc @ 00:00:00Z", 80)
    assert line.endswith("[session abc @ 00:00:00Z]") and "..." in line
    assert "[session" not in hint_line("a reason", ["a long command " * 5], "session abc @ 00:00:00Z", 50)


# -- the API ---------------------------------------------------------------


@pytest.fixture
def api():
    with HintServer(hinter(), port=0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield server
        server.shutdown()


def post(server, body, headers=None, path="/hint"):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    connection.request("POST", path, body=body, headers={"Content-Type": "application/x-www-form-urlencoded", **(headers or {})})
    response = connection.getresponse()
    return response.status, response.read().decode("utf-8")


def test_api_answers_with_one_line_or_no_content(api):
    status, body = post(api, "command=sudo+nginx+-t&exit_code=1&cwd=%2Fetc%2Fnginx&columns=200")
    assert status == 200 and body.startswith("autodocs: ") and body.count("\n") == 1
    assert post(api, "command=ls&exit_code=1")[0] == 204
    assert post(api, "command=ls&exit_code=one")[0] == 400
    assert post(api, "command=ls&exit_code=1", path="/other")[0] == 404


def test_api_refuses_what_a_web_page_could_send(api):
    assert post(api, "command=ls&exit_code=1", headers={"Origin": "https://evil.example"})[0] == 403
    assert post(api, "command=ls&exit_code=1", headers={"Host": "evil.example"})[0] == 403


def test_api_refuses_oversized_requests(api):
    connection = http.client.HTTPConnection("127.0.0.1", api.server_address[1], timeout=5)
    connection.putrequest("POST", "/hint")  # only the headers: the server refuses without reading the body
    connection.putheader("Content-Length", str(MAX_BODY + 1))
    connection.endheaders()
    assert connection.getresponse().status == 413


# -- the shell hooks --------------------------------------------------------


class FakeApi:
    """Records what the hook sends and answers after a delay."""

    def __init__(self, delay=0.0, answer="autodocs: try this"):
        fake = self
        self.requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                fake.requests.append(body)
                time.sleep(delay)
                data = answer.encode()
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


def find_shell(name):
    if os.name == "nt":  # "bash" on PATH can be the WSL launcher
        git = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / f"{name}.exe"
        return str(git) if git.exists() else None
    return shutil.which(name)


BASH = find_shell("bash")
ZSH = find_shell("zsh")
SHELLS = [
    pytest.param([BASH, "--norc", "--noprofile", "-i"], HOOKS / "autodocs-hints.bash", id="bash",
                 marks=pytest.mark.skipif(not BASH, reason="bash is not installed")),
    pytest.param([ZSH, "-f", "+Z", "-i"], HOOKS / "autodocs-hints.zsh", id="zsh",  # +Z: read the pipe, not the tty
                 marks=pytest.mark.skipif(not ZSH, reason="zsh is not installed")),
]


def run_shell(shell, hook, lines, url, tty, timeout=30):
    """Feed lines to an interactive shell with the hook loaded. `fails` always exits 1."""
    script = "\n".join(["fails() { return 1; }", f"source '{hook.as_posix()}'", *lines, "exit 0", ""])
    env = {**os.environ, "AUTODOCS_HINTS_URL": url, "AUTODOCS_HINTS_TTY": Path(tty).as_posix(), "HISTFILE": "/dev/null"}
    env.pop("HISTCONTROL", None)
    started = time.monotonic()
    # Its own session: from a terminal, an interactive zsh takes it over and is stopped for being in the background.
    done = subprocess.run(shell, input=script, text=True, capture_output=True, env=env, timeout=timeout,
                          start_new_session=os.name != "nt")
    return time.monotonic() - started, done


def read_when_written(path, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and path.read_bytes():
            return path.read_bytes()
        time.sleep(0.05)
    return b""


@pytest.fixture
def fake_api():
    made = []

    def make(**kwargs):
        made.append(FakeApi(**kwargs))
        return made[-1]

    yield make
    for fake in made:
        fake.close()


@pytest.mark.parametrize("shell, hook", SHELLS)
def test_a_failed_command_prints_one_hint(shell, hook, fake_api, tmp_path):
    api, tty = fake_api(), tmp_path / "tty"
    run_shell(shell, hook, ["fails --flag 'two words'"], api.url, tty)
    written = read_when_written(tty)
    assert written == b"\x1bD\x1b[A\x1b7\r\x1b[Lautodocs: try this\x1b8\x1bD"
    assert len(api.requests) == 1
    form = parse_qs(api.requests[0])
    assert form["command"] == ["fails --flag 'two words'"] and form["exit_code"] == ["1"]


@pytest.mark.parametrize("shell, hook", SHELLS)
def test_a_command_that_works_sends_nothing(shell, hook, fake_api, tmp_path):
    api, tty = fake_api(), tmp_path / "tty"
    run_shell(shell, hook, ["true", "echo hello"], api.url, tty)
    time.sleep(0.5)
    assert api.requests == [] and not tty.exists()


@pytest.mark.parametrize("shell, hook", SHELLS)
def test_a_slow_api_does_not_delay_the_prompt(shell, hook, fake_api, tmp_path):
    """Timed inside the shell: on Windows, subprocess also waits for background jobs that inherited its pipes."""
    api, tty = fake_api(delay=1.5), tmp_path / "tty"
    lines = ["zmodload zsh/datetime 2>/dev/null", 'echo "start $EPOCHREALTIME"', "fails", "fails", 'echo "end $EPOCHREALTIME"']
    _, done = run_shell(shell, hook, lines, api.url, tty)
    times = dict(line.split() for line in done.stdout.splitlines() if line.startswith(("start ", "end ")))
    assert float(times["end"]) - float(times["start"]) < 1.0  # a single wait would take 1.5 s
    assert read_when_written(tty)  # the hint still arrives afterwards


@pytest.mark.parametrize("shell, hook", SHELLS)
def test_the_prompt_is_unaffected_when_the_api_is_down(shell, hook, tmp_path):
    tty = tmp_path / "tty"
    _, done = run_shell(shell, hook, ["fails", "echo still-here"], "http://127.0.0.1:9", tty)
    assert "still-here" in done.stdout
    time.sleep(0.5)
    assert not tty.exists() or tty.read_bytes() == b""


@pytest.mark.parametrize("shell, hook", SHELLS)
def test_a_command_with_a_leading_space_is_never_sent(shell, hook, fake_api, tmp_path):
    api, tty = fake_api(), tmp_path / "tty"
    run_shell(shell, hook, ["HISTCONTROL=ignorespace", "setopt histignorespace 2>/dev/null", " fails secret-value"], api.url, tty)
    time.sleep(0.5)
    assert not any("secret-value" in r for r in api.requests)


@pytest.mark.skipif(not BASH, reason="bash is not installed")
def test_bash_hook_uses_bash_preexec_when_it_is_loaded(fake_api, tmp_path):
    api, tty = fake_api(), tmp_path / "tty"
    hook = HOOKS / "autodocs-hints.bash"
    lines = ["bash_preexec_imported=defined", "preexec_functions=()", "precmd_functions=()",
             f"source '{hook.as_posix()}'",
             'echo "${preexec_functions[*]}/${precmd_functions[*]}"',
             '_autodocs_preexec "fails --seen-by-preexec"', "(exit 3); _autodocs_precmd"]
    _, done = run_shell([BASH, "--norc", "--noprofile", "-i"], hook, lines, api.url, tty)
    assert "_autodocs_preexec/_autodocs_precmd" in done.stdout
    assert read_when_written(tty)
    assert any("seen-by-preexec" in r and "exit_code=3" in r for r in api.requests)


@pytest.mark.skipif(os.name == "nt", reason="needs a pty")
@pytest.mark.parametrize("shell, hook", [
    pytest.param([BASH, "--norc", "--noprofile", "-i"], HOOKS / "autodocs-hints.bash", id="bash",
                 marks=pytest.mark.skipif(not BASH, reason="bash is not installed")),
    pytest.param([ZSH, "-f", "-i"], HOOKS / "autodocs-hints.zsh", id="zsh",
                 marks=pytest.mark.skipif(not ZSH, reason="zsh is not installed")),
])
def test_the_hint_reaches_a_real_terminal(shell, hook, fake_api):
    import pty
    import select
    import signal

    api = fake_api()
    env = {**os.environ, "AUTODOCS_HINTS_URL": api.url, "HISTFILE": "/dev/null", "TERM": "xterm"}
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(shell[0], shell, env)
    try:
        os.write(fd, f"fails() {{ return 1; }}; source '{hook.as_posix()}'\r".encode())
        time.sleep(0.3)
        os.write(fd, b"fails --flag\r")
        output, deadline = b"", time.monotonic() + 10
        while b"autodocs: try this" not in output and time.monotonic() < deadline:
            if select.select([fd], [], [], 0.1)[0]:
                output += os.read(fd, 65536)
        assert b"\x1b7\r\x1b[Lautodocs: try this\x1b8" in output
    finally:
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
        os.close(fd)


def test_hooks_keep_unix_line_endings():
    for hook in HOOKS.iterdir():
        assert b"\r" not in hook.read_bytes(), hook.name


def test_fix_for_ignores_events_outside_the_subgoal():
    """The hint's steps come from the same subgoal only."""
    events = [
        Event(id="a", session_id="s", ts="2026-01-01T00:00:00Z", kind="command", goal_path=["g", "one"],
              command="make", exit_code=1, tags=["mistake"]),
        Event(id="b", session_id="s", ts="2026-01-01T00:01:00Z", kind="command", goal_path=["g", "two"],
              command="make", exit_code=0, tags=["successResult"]),
    ]
    assert Hinter(SessionTools(events)).hint("make", 1) is None
