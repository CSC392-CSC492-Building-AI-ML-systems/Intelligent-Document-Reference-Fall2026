"""Shared harness for the end-to-end suite (KAN-22, handoff §6A/§7).

Every test here runs the published CLIs as real subprocesses (``sys.executable -m ...``), the way a user
types them, in a sandbox: a temp HOME, a temp session store ($AUTODOCS_SESSIONS) and a temp working folder.
No model: ROUTER_URL points at a closed port (127.0.0.1:9) and the proxy variables are dropped, so nothing
leaves the machine. Every subprocess has a timeout, and waits are on conditions (a prompt on the pty, a line
in a log), never fixed sleeps.

The ``e2e`` marker is registered here, not in a shared file: the repo has no central pytest config.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import signal
import select
import shutil
import struct
import subprocess
import sys
import time
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import pytest

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
GOLDEN_CAST = REPO / "data" / "samples" / "golden" / "nginx-fix.cast"
CLI_TIMEOUT_S = 180  # generous: CI machines are slow, and a hang should fail, not block the job
PROMPT = "E2E-READY> "


def pytest_configure(config):
    config.addinivalue_line("markers", "e2e: end-to-end test that runs the real CLIs as subprocesses (evals/e2e)")


def planted_secret() -> str:
    """A fresh fake secret, built at run time so no token-looking literal is ever committed."""
    return "e2e" + "-planted-" + secrets.token_hex(10)


def wait_for(condition, timeout: float, what: str, interval: float = 0.05):
    """Poll ``condition`` until it returns something truthy; fail with ``what`` after ``timeout`` seconds."""
    deadline = time.monotonic() + timeout
    while True:
        value = condition()
        if value:
            return value
        if time.monotonic() > deadline:
            pytest.fail(f"timed out after {timeout}s waiting for {what}")
        time.sleep(interval)


@dataclass
class Capture:
    """What one live capture produced."""

    shell: str
    capture_dir: Path
    session: Path
    header: dict
    events: list[dict]
    screen: str  # everything the pty showed, as text
    stop_output: str

    def commands(self) -> list[dict]:
        return [e for e in self.events if e["type"] == "command"]

    def command(self, text: str) -> dict:
        return next(e for e in self.commands() if e["command"] == text)


@dataclass
class E2E:
    root: Path
    home: Path = field(init=False)
    store: Path = field(init=False)
    work: Path = field(init=False)
    env: dict = field(init=False)

    def __post_init__(self):
        self.home = self.root / "home"
        self.store = self.root / "sessions"  # not created: the CLIs must make it
        self.work = self.root / "work"
        self.home.mkdir()
        self.work.mkdir()
        env = {k: v for k, v in os.environ.items()
               if "proxy" not in k.lower() and not k.startswith(("AUTODOCS_", "CAPTURE_"))}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), AUTODOCS_SESSIONS=str(self.store),
                   AUTODOCS_SETTINGS=str(self.root / "privacy-settings.json"),
                   ROUTER_URL="http://127.0.0.1:9", PYTHONDONTWRITEBYTECODE="1",
                   PYTHONIOENCODING="utf-8", BASH_SILENCE_DEPRECATION_WARNING="1", TERM="xterm",
                   HISTFILE=os.devnull)
        # no PYTHONPATH: each CLI must import from its working folder alone, as in the README
        env.pop("PYTHONPATH", None)
        env.pop("PYTHONSTARTUP", None)
        self.env = env

    repo = REPO
    wait_for = staticmethod(wait_for)

    # -- running CLIs ---------------------------------------------------------------------------

    def run(self, *args: str, cwd: Path | None = None, check: bool = True, timeout: float = CLI_TIMEOUT_S,
            env: dict | None = None) -> subprocess.CompletedProcess:
        """``python -m <args>`` in the sandbox, from the repo root unless ``cwd`` says otherwise."""
        argv = [sys.executable, "-m", *args]
        done = subprocess.run(argv, cwd=cwd or REPO, env={**self.env, **(env or {})}, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout)
        if check:
            assert done.returncode == 0, f"{' '.join(args)} exited {done.returncode}\n{done.stdout}\n{done.stderr}"
        return done

    def sessions(self) -> list[Path]:
        """Finished sessions at the top of the store."""
        return sorted(self.store.glob("*.events.jsonl")) if self.store.is_dir() else []

    def import_cast(self, cast: Path = GOLDEN_CAST, *extra: str) -> Path:
        before = set(self.sessions())
        done = self.run("capture.live", "import", str(cast), "--source", "sample", "--consent", "synthetic",
                        "--license", "CC0-1.0", *extra)
        report = json_report(done)
        new = set(self.sessions()) - before
        assert len(new) == 1 and Path(report["events"]) in new, (report, new)
        return Path(report["events"])

    def search(self, query: str, *extra: str) -> str:
        """Group 6's search CLI, run from knowledge/ as its README says; reads the store by default."""
        return self.run("sessions.tools", "search", query, *extra, cwd=REPO / "knowledge").stdout

    def leaks(self, value: str, *paths: Path) -> list[str]:
        """Files under ``paths`` (default: the whole sandbox) that contain ``value``."""
        found = []
        for base in paths or (self.root,):
            for p in ([base] if base.is_file() else base.rglob("*")):
                if p.is_file() and value in p.read_text(encoding="utf-8", errors="replace"):
                    found.append(str(p))
        return found

    # -- live capture through the daemon, in a real shell on a real pty ---------------------------

    def live_capture(self, shell: str, steps: list) -> Capture:
        """``capture.live start`` → a real interactive shell on a pty that loads what start printed → the steps
        → ``exit`` → ``capture.live stop``. A step is a command line (str) or ("resize", cols, rows).

        The test is the terminal emulator: it writes what the pty shows to the raw .cast path that ``start``
        names for asciinema (asciinema itself is not a dependency of this repo), in asciinema's v2 format,
        with an "r" event for the resize, exactly as ``capture.live record`` would."""
        if os.name == "nt":
            pytest.skip("needs a pty")
        exe = shutil.which(shell)
        if exe is None:
            pytest.skip(f"{shell} is not installed")
        started = self.run("capture.live", "start", "--shell", shell, "--annotate", "rules", "--source", "e2e",
                           "--consent", "synthetic", "--license", "CC0-1.0")
        exports = dict(re.findall(r"^export (CAPTURE_DIR)=(.+)$", started.stdout, re.M))
        assert "CAPTURE_DIR" in exports and f"capture.{shell}" in started.stdout, started.stdout
        capture_dir = Path(exports["CAPTURE_DIR"])
        cast_hint = re.search(r"raw cast path for asciinema: (\S+)", started.stdout + started.stderr)
        raw_cast = Path(cast_hint.group(1)) if cast_hint else capture_dir / ".spool" / "raw.cast"
        daemon_file = capture_dir / ".spool" / "daemon.json"
        assert daemon_file.exists(), "start did not leave a running daemon"
        daemon_pid = json.loads(daemon_file.read_text(encoding="utf-8"))["pid"]

        try:
            screen = self._drive(shell, exe, started.stdout, raw_cast, steps)
            stopped = self.run("capture.live", "stop", env={"CAPTURE_DIR": str(capture_dir)})
        finally:
            if capture_dir.exists():  # something failed before stop finished: don't leave a daemon behind
                if _alive(daemon_pid):
                    os.kill(daemon_pid, signal.SIGKILL)
                self.run("capture.live", "purge", "--dir", str(capture_dir), "--force", check=False)
        wait_for(lambda: not _alive(daemon_pid), 30, "the capture daemon to exit after stop")
        session = Path(json_report(stopped)["events"])
        from contracts import loads_session

        header, events = loads_session(session.read_text(encoding="utf-8"))
        return Capture(shell, capture_dir, session, header, events, screen, stopped.stdout + stopped.stderr)

    def _drive(self, shell: str, exe: str, start_lines: str, raw_cast: Path, steps: list) -> str:
        """Run ``steps`` in an interactive ``shell`` on a pty whose rc file is what ``start`` printed. Returns
        the screen as text; writes the asciinema-style recording to ``raw_cast``."""
        import fcntl  # POSIX only: imported here so the module still loads on Windows, where these tests skip
        import pty
        import termios

        rc = self.root / f"{shell}-rc"
        rc.write_text(start_lines + f"\nPS1='{PROMPT}'\n"
                      + ("shopt -s checkwinsize\n" if shell == "bash" else f"PROMPT='{PROMPT}'\nPROMPT_EOL_MARK=''\n"),
                      encoding="utf-8")
        env = dict(self.env)
        if shell == "bash":
            argv = [exe, "--noprofile", "--rcfile", str(rc), "-i"]
        else:
            zdot = self.root / "zdotdir"
            zdot.mkdir(exist_ok=True)
            # -d (no global rc files) is zsh's --noprofile: Ubuntu's /etc/zsh/zshrc runs compinit, which stops at
            # an "insecure directories" question on CI runners; skip_global_compinit covers any that still run it
            (zdot / ".zshenv").write_text("skip_global_compinit=1\n", encoding="utf-8")
            (zdot / ".zshrc").write_text(f"source '{rc}'\n", encoding="utf-8")
            env["ZDOTDIR"] = str(zdot)
            argv = [exe, "-d", "-i"]

        screen = bytearray()
        with warnings.catch_warnings():
            # "multi-threaded, use of forkpty() may lead to deadlocks": the child below makes only system calls
            # (chdir, ioctl, execve) before exec, so it takes no lock another thread could hold
            warnings.filterwarnings("ignore", "This process .* is multi-threaded", DeprecationWarning)
            pid, fd = pty.fork()
        if pid == 0:  # the shell, on the pty's slave side, in the work folder
            try:
                os.chdir(self.work)
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
                os.execve(exe, argv, env)
            finally:
                os._exit(127)
        t0 = time.time()
        cast = raw_cast.open("w", encoding="utf-8")
        cast.write(json.dumps({"version": 2, "width": 80, "height": 24, "timestamp": t0,
                               "env": {"SHELL": exe, "TERM": "xterm"}}) + "\n")

        def record(code: str, data: str) -> None:
            cast.write(json.dumps([round(time.time() - t0, 6), code, data]) + "\n")
            cast.flush()

        def read_some() -> bool:
            """Read what the pty has within 0.1 s. False once the shell side is closed."""
            if not select.select([fd], [], [], 0.1)[0]:
                return True
            try:
                data = os.read(fd, 65536)
            except OSError:  # EIO on Linux: the shell is gone
                return False
            if not data:
                return False
            screen.extend(data)
            record("o", data.decode("utf-8", "replace"))
            return True

        def pump(until, timeout: float, what: str) -> None:
            deadline = time.monotonic() + timeout
            while not until():
                if time.monotonic() > deadline:
                    pytest.fail(f"{shell}: timed out after {timeout}s waiting for {what}; the pty showed:\n"
                                + screen[-2000:].decode("utf-8", "replace"))
                if not read_some():
                    pytest.fail(f"{shell} exited while waiting for {what}:\n" + screen[-2000:].decode("utf-8", "replace"))

        def run_line(line: str) -> None:
            mark = len(screen)
            os.write(fd, line.encode() + b"\r")

            def back_at_prompt():  # the line echoed, then a fresh prompt after it
                echoed = screen.find(line.encode(), mark)
                return echoed != -1 and screen.find(PROMPT.encode(), echoed + len(line)) != -1

            pump(back_at_prompt, 60, f"the prompt after {line!r}")

        try:
            pump(lambda: PROMPT.encode() in screen, 60, "the first prompt")
            for step in steps:
                if isinstance(step, tuple) and step[0] == "resize":
                    _, cols, rows = step
                    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))  # the shell gets SIGWINCH
                    record("r", f"{cols}x{rows}")
                else:
                    run_line(step)
            os.write(fd, b"exit\r")
            deadline = time.monotonic() + 60
            while os.waitpid(pid, os.WNOHANG)[0] == 0:
                if time.monotonic() > deadline:
                    pytest.fail(f"{shell} did not exit")
                read_some()
            pid = 0
            while select.select([fd], [], [], 0)[0] and read_some():  # what was left on the pty
                pass
        finally:
            cast.close()
            if pid:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            os.close(fd)
        return bytes(screen).decode("utf-8", "replace")

    @staticmethod
    def live_steps(secret: str) -> list:
        """The commands of handoff §7 step 2, plus two that make the later stages meaningful: one that prints the
        planted value (the scrubber must catch it in output, not only in the command) and one failure (so a
        post-mortem has an incident)."""
        return [
            "echo hi",
            f"export API_TOKEN={secret}",
            "ls",
            'echo "token is $API_TOKEN"',
            "cat no-such-file",
            ("resize", 120, 40),
            "echo resized $COLUMNS",
            "clear",
            "make -n || true",
        ]


def json_report(done: subprocess.CompletedProcess) -> dict:
    """The JSON report a capture command prints (on stderr, so stdout stays free for shell lines)."""
    for line in reversed((done.stdout + "\n" + done.stderr).splitlines()):
        if line.startswith("{"):
            return json.loads(line)
    raise AssertionError(f"no JSON report in:\n{done.stdout}\n{done.stderr}")


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # a zombie child of someone else still answers kill 0; ps tells the truth
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=10).stdout
    return bool(state.strip()) and not state.strip().startswith("Z")


if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


@pytest.fixture
def e2e(tmp_path) -> E2E:
    return E2E(tmp_path)


@pytest.fixture
def planted() -> str:
    """A fake secret, new for each test, made at run time."""
    return planted_secret()
