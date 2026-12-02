"""Start and stop a live capture from the Sessions page (KAN-154), with no typed command.

Start runs ``python -m capture.live start`` (the same command a person types), then opens a terminal
window whose shell has the capture hooks loaded, the way ``capture.live record`` starts its shell.
Stop runs ``python -m capture.live stop`` on that capture, which writes the scrubbed session to the
folder the dashboard shows. This module never reads what was typed: the raw data stays with capture.

Which captures are running is read from the session folder (``<store>/live/<capture>/.spool``), not
kept here, so a capture started from a typed command is listed and can be stopped too, and a restart
of the dashboard loses nothing.

A terminal window can be opened on Windows (Git Bash), macOS (Terminal) and a Linux desktop. Where it
can't (a container, a machine with no desktop), the capture still starts and the page shows the
lines to paste into a terminal that is already open. Only the Windows path has been run by hand;
the macOS and Linux launchers follow ``capture.live record`` and are covered by tests with a
stand-in launcher only.
"""

from __future__ import annotations

import calendar
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from contracts import store as session_store

from .generator import is_inside, session_name
from .pipeline import REPO, TAGGERS, PipelineError, _provenance, unwritable

HOOKS = REPO / "capture" / "live" / "hooks"
START_TIMEOUT_S = 30
STOP_TIMEOUT_S = 150  # capture's own stop waits up to 120 s for its daemon
SAVED_ON_CLOSE_S = 120  # how long Capture still opens the session a closed terminal saved
MAX_STREAM = 16 * 1024 * 1024  # bytes of a live stream read to count its commands
LINUX_TERMINALS = (("x-terminal-emulator", ["-e"]), ("gnome-terminal", ["--"]), ("konsole", ["-e"]),
                   ("xfce4-terminal", ["-x"]), ("xterm", ["-e"]))


@dataclass
class Capture:
    key: str  # the capture's folder name under <store>/live/: what a form posts, never a path
    folder: Path
    started: float | None  # from the folder name
    commands: int | None  # commands in the scrubbed live stream; None when this capture keeps no stream
    attach: str  # the lines that make a terminal that is already open part of this capture


def default_shell() -> str:
    """The shell the recorded terminal runs: the hooks exist for bash and zsh."""
    if os.name == "nt":
        return "bash"
    return "zsh" if "zsh" in Path(os.environ.get("SHELL", "bash")).name else "bash"


def _environment(folder: Path) -> dict[str, str]:
    """What the hooks need, as ``capture.live start`` exports it."""
    return {"CAPTURE_DIR": str(folder.resolve()), "CAPTURE_PY": sys.executable,
            "PYTHONPATH": os.pathsep.join(filter(None, [str(REPO), os.environ.get("PYTHONPATH")]))}


def attach_lines(folder: Path, shell: str | None = None) -> str:
    shell = shell or default_shell()
    env = _environment(folder)
    return "\n".join([f"export {k}={shlex.quote(v)}" for k, v in env.items()]
                     + [f"source {shlex.quote(str(HOOKS / ('capture.' + shell)))}"])


def _started(name: str) -> float | None:
    try:
        return float(calendar.timegm(time.strptime(name[:15], "%Y%m%dT%H%M%S")))
    except ValueError:
        return None


def _commands(folder: Path) -> int | None:
    stream = folder / session_store.LIVE_FILE
    try:
        if stream.stat().st_size > MAX_STREAM:
            return None
        lines = stream.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    count = 0
    for line in lines:
        try:
            count += json.loads(line).get("type") == "command"
        except (ValueError, AttributeError):
            continue
    return count


def discover(sessions_dir: Path) -> list[Capture]:
    """The captures running in this session folder, oldest first: each ``live/<capture>`` folder that
    still has its spool (capture's stop removes it). A folder whose real location is elsewhere is left out."""
    root = Path(sessions_dir) / session_store.LIVE_DIR
    try:
        real = root.resolve()
        folders = sorted(d for d in root.iterdir() if d.is_dir() and is_inside(real, d))
    except OSError:
        return []
    out = []
    for d in folders:
        spool = d / session_store.SPOOL
        if (spool / "daemon.json").exists() or (spool / "state.json").exists():
            out.append(Capture(d.name, d, _started(d.name), _commands(d), attach_lines(d)))
    return out


def run_capture(args: list[str], timeout: float) -> subprocess.CompletedProcess:
    """``python -m capture.live <args>`` in its own process, as a person would run it from the repository."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8",
           "PYTHONPATH": os.pathsep.join(filter(None, [str(REPO), os.environ.get("PYTHONPATH")]))}
    env.pop("CAPTURE_DIR", None)  # the dashboard's own shell may be a recorded one; this is a new capture
    return subprocess.run([sys.executable, "-m", "capture.live", *args], cwd=REPO, env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)


def _git_bash() -> str | None:
    """Git for Windows' bash. Not ``bash`` from PATH: on Windows that is often WSL's launcher, a different machine
    as far as the hooks and this Python are concerned."""
    places = []
    git = shutil.which("git")
    if git:
        root = Path(git).resolve().parent.parent
        places += [root / "bin" / "bash.exe", root.parent / "bin" / "bash.exe"]
    for base in filter(None, (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                              os.environ.get("LocalAppData") and os.path.join(os.environ["LocalAppData"], "Programs"))):
        places.append(Path(base) / "Git" / "bin" / "bash.exe")
    return next((str(p) for p in places if p.is_file()), None)


def open_terminal(folder: Path, shell: str) -> tuple[subprocess.Popen | None, bool]:
    """Open a terminal window whose shell is recorded into ``folder``. Returns (process, waits): ``waits``
    says the process lives as long as the window, so its exit means the person closed the terminal.
    (None, False) when this machine has no terminal window to open."""
    env = {**os.environ, **_environment(folder)}
    if shell == "zsh":
        env["ZDOTDIR"] = str(HOOKS / "zdotdir")
        child = ["zsh", "-i"]
    else:
        child = ["bash", "--rcfile", str(HOOKS / "bashrc"), "-i"]
    home = str(Path.home())
    try:
        if os.name == "nt":
            bash = _git_bash()
            if bash is None:
                return None, False
            return subprocess.Popen([bash, *child[1:]], env=env, cwd=home,
                                    creationflags=subprocess.CREATE_NEW_CONSOLE), True
        if sys.platform == "darwin":
            # Terminal runs a file, not a command line: a private script that sets the hooks' variables
            script = folder / session_store.SPOOL / "terminal.command"
            lines = ["#!/bin/sh"] + [f"export {k}={shlex.quote(v)}" for k, v in _environment(folder).items()]
            if shell == "zsh":
                lines.append(f"export ZDOTDIR={shlex.quote(env['ZDOTDIR'])}")
            lines += ['cd "$HOME"', "exec " + " ".join(shlex.quote(c) for c in child)]
            session_store.write_private(script, "\n".join(lines) + "\n")
            os.chmod(script, 0o700)
            return subprocess.Popen(["open", "-a", "Terminal", str(script)], env=env), False
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            return None, False
        for name, flag in LINUX_TERMINALS:
            found = shutil.which(name)
            if found:
                return subprocess.Popen([found, *flag, *child], env=env, cwd=home, start_new_session=True), name == "xterm"
    except OSError:
        return None, False
    return None, False


def _close(proc: subprocess.Popen) -> None:
    """Close a terminal this dashboard opened. On Windows the window belongs to the shell's whole process tree."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=10)
        else:
            proc.terminate()
    except (OSError, subprocess.SubprocessError):
        pass


@dataclass
class Started:
    key: str
    opened: bool  # a terminal window opened for it


class Recorder:
    """Starts and stops captures for the Sessions page. ``run`` and ``terminal`` are replaced in tests."""

    def __init__(self, run: Callable[[list[str], float], subprocess.CompletedProcess] = run_capture,
                 terminal: Callable[[Path, str], tuple[subprocess.Popen | None, bool]] = open_terminal):
        self._run, self._terminal = run, terminal
        self._lock = threading.Lock()  # one start or stop at a time
        self._opened: dict[str, subprocess.Popen] = {}  # capture key -> the terminal this dashboard opened for it
        # a session saved because its terminal was closed, and when: the Capture page that was watching it
        # opens that session on its next reload, as Stop and save does
        self._saved_on_close: tuple[str, float] | None = None

    def start(self, sessions_dir: Path, *, source: str, consent: str, license: str, tagger: str = "rules",
              extra_terms: list[str] | tuple[str, ...] = ()) -> Started:
        problem = unwritable(sessions_dir)
        if problem:
            raise PipelineError(problem)
        source, consent, license = (_provenance(source, "Source"), _provenance(consent, "Consent"),
                                    _provenance(license, "License"))
        shell = default_shell()
        args = ["start", "--store", str(sessions_dir), "--shell", shell, "--source", source, "--consent", consent,
                "--license", license, "--annotate", tagger if tagger in TAGGERS else "rules"]
        args += [x for term in extra_terms for x in ("--term", term)]
        with self._lock:
            if discover(sessions_dir):
                raise PipelineError("a recording is already running; stop it before you start another")
            try:
                done = self._run(args, START_TIMEOUT_S)
            except (OSError, subprocess.SubprocessError) as e:
                raise PipelineError(f"the capture could not be started ({type(e).__name__})") from None
            folder = _capture_folder(done.stdout or "")
            if done.returncode != 0 or folder is None:
                raise PipelineError("the capture did not start" + _reason(done.stderr))
            if not is_inside((Path(sessions_dir) / session_store.LIVE_DIR).resolve(), folder):
                raise PipelineError("the capture started somewhere other than this session folder")
            proc, waits = self._terminal(folder, shell)
            if proc is not None and waits:
                self._opened[folder.name] = proc
                threading.Thread(target=self._closed, args=(Path(sessions_dir), folder.name, proc), daemon=True).start()
        return Started(folder.name, proc is not None)

    def _closed(self, sessions_dir: Path, key: str, proc: subprocess.Popen) -> None:
        """The person closed the recorded terminal: that ends the recording, so save it."""
        proc.wait()
        try:
            name = self.stop(sessions_dir, key)
        except PipelineError:
            return  # already stopped from the page, or it could not be saved: the row stays and says so on Stop
        with self._lock:
            self._saved_on_close = (name, time.monotonic())

    def take_saved_on_close(self, within_s: float = SAVED_ON_CLOSE_S) -> str | None:
        """The session a closed terminal just saved, once, if it was saved in the last ``within_s`` seconds.
        Later than that, someone opening Capture wants to record, not to be sent to an old session."""
        with self._lock:
            saved, self._saved_on_close = self._saved_on_close, None
        if saved is None or time.monotonic() - saved[1] > within_s:
            return None
        return saved[0]

    def stop(self, sessions_dir: Path, key: str) -> str:
        """Stop one running capture. Returns the saved session's name in the folder, as a URL uses it."""
        with self._lock:
            capture = {c.key: c for c in discover(sessions_dir)}.get(key)
            if capture is None:
                raise PipelineError("that recording is not running any more")
            try:
                done = self._run(["stop", "--dir", str(capture.folder)], STOP_TIMEOUT_S)
            except (OSError, subprocess.SubprocessError) as e:
                raise PipelineError(f"the recording could not be stopped ({type(e).__name__}); nothing was "
                                    "deleted") from None
            proc = self._opened.pop(key, None)
        if proc is not None and proc.poll() is None:
            _close(proc)
        try:
            saved = Path(json.loads((done.stdout or "").strip().splitlines()[-1])["events"])
        except (ValueError, KeyError, IndexError, TypeError):
            saved = None
        if done.returncode != 0 or saved is None:
            raise PipelineError("the recording was not saved" + _reason(done.stderr))
        return session_name(sessions_dir, saved)


def _capture_folder(stdout: str) -> Path | None:
    """The folder from the ``export CAPTURE_DIR=...`` line ``capture.live start`` prints."""
    for line in stdout.splitlines():
        try:
            words = shlex.split(line)
        except ValueError:
            continue
        if len(words) == 2 and words[0] == "export" and words[1].startswith("CAPTURE_DIR="):
            return Path(words[1].split("=", 1)[1])
    return None


def _reason(stderr: str | None) -> str:
    """Capture's own last line about what went wrong. Its messages name folders and error types, never
    recorded text (``capture/live/__main__.py``: "Hooks never print secrets")."""
    lines = [ln.strip() for ln in (stderr or "").splitlines() if ln.strip() and not ln.startswith("#")]
    return f": {lines[-1][:300]}" if lines else ""
