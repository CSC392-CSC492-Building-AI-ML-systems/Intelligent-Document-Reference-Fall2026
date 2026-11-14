"""Stage failures during a running session (KAN-139): capture, the annotator's model and the router.

Each test runs a live capture and stops one stage in the middle of it:

* the model behind the router (the router answers 502, as runtime/model_router does),
  then a hung model, then the router itself, then the router comes back;
* the capture daemon, killed while a real bash shell is using it.

The shell side is the real hook command (``python -m capture.live hook``), the one the
bash and zsh hooks run, so its time and its stderr are what the shell would see. The
router is a local fake HTTP server that annotates with the rule model: no real model.
What must hold: no hook call waits long or prints anything, every command reaches the
live file and the final session, and events the model never labelled are listed in
the header (``annotation.unannotated``) instead of silently missing.
The search side (hints, ``ask``) is tested in knowledge/tests/test_stage_failures.py.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from capture.live import Session
from capture.live.daemon import CaptureDaemon, serve
from capture.scrubbing.planted_set import build_cases
from contracts import loads_session, validate_session
from understanding.modelio import Guarded
from understanding.modelio.router import RouterModel
from understanding.modelio.rules import RuleAnnotator
from understanding.streaming import StreamingAnnotator

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
SECRET = next(p.value for c in build_cases() for p in c.planted if p.kind == "TOKEN")  # synthetic token
MODEL_TIMEOUT_S = 1.0
HOOK_BUDGET_S = 4.0  # Python start-up plus the bounded model call, with room for a slow CI machine
TERM = "fakeSensitiveMarker123"  # a synthetic --term name


class FakeRouter:
    """POST /v1/chat/completions like runtime/model_router: rule-model answers, 502 when its model is down."""

    def __init__(self):
        fake = self
        self.mode = "ok"  # ok | model_down | hang
        self.release = threading.Event()
        self.calls = 0

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.calls += 1
                if fake.mode == "hang":
                    fake.release.wait(30)
                if fake.mode == "model_down":
                    return self._send(502, {"detail": "local backend unreachable"})
                prompt = body["messages"][-1]["content"]
                text = RuleAnnotator().complete("annotate", [], prompt)
                self._send(200, {"choices": [{"message": {"role": "assistant", "content": text}}]})

            def _send(self, status, obj):
                data = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


class RouterHttpClient:
    """The part of model_router.client.RouterClient that RouterModel uses, over urllib (no httpx here).
    Like RouterClient, it raises on a refused connection and on an error status."""

    def __init__(self, url):
        self.url = url  # a callable, so the test can bring the router back on another port

    def chat(self, messages, *, task=None, local_only=False):
        data = json.dumps({"messages": messages, "task": task, "local_only": local_only}).encode()
        request = urllib.request.Request(self.url() + "/v1/chat/completions", data=data,
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as r:
            body = json.loads(r.read())
        return type("Reply", (), {"text": body["choices"][0]["message"]["content"]})()


def hook(d, *args):
    """One hook call as the shell makes it. Returns (seconds, stderr)."""
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    started = time.monotonic()
    r = subprocess.run([sys.executable, "-m", "capture.live", "hook", *args, "--dir", str(d)],
                       capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0
    return time.monotonic() - started, r.stderr


def run_command(d, cwd, command, exit_code):
    took_pre, err_pre = hook(d, "pre", "--cwd", str(cwd), f"--cmd={command}")
    took_post, err_post = hook(d, "post", "--exit", str(exit_code))
    return max(took_pre, took_post), err_pre + err_post


def live_commands(d):
    _, evs = loads_session((d / "live.events.jsonl").read_text(encoding="utf-8"), strict=False)
    return [e["command"] for e in evs if e["type"] == "command"]


@pytest.fixture
def routers():
    made = []

    def make():
        made.append(FakeRouter())
        return made[-1]

    yield make
    for r in made:
        try:
            r.stop()
        except OSError:
            pass


def test_model_and_router_failures_never_hold_up_the_shell_or_lose_events(tmp_path, routers):
    current = [routers()]
    model = Guarded(RouterModel(client=RouterHttpClient(lambda: current[0].url)))
    session = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", cols=80, rows=24)
    # retry at once after a failure, so every outage below is met by a real call
    daemon = CaptureDaemon(session, lambda h: StreamingAnnotator(model, h, model_name="router"),
                           model_timeout_s=MODEL_TIMEOUT_S, model_retry_s=0.0)
    ready = threading.Event()
    threading.Thread(target=serve, args=(daemon,), kwargs={"ready": ready}, daemon=True).start()
    assert ready.wait(5)
    d = session.dir

    steps = [
        ("ok", "make build", 2),
        ("model_down", "make test", 1),
        ("hang", f"curl -H 'Authorization: token {SECRET}' https://example.invalid/api", 7),
        ("router_stopped", "git status", 0),
        ("router_back", "make build", 0),
    ]
    for n, (stage, command, exit_code) in enumerate(steps, 1):
        if stage in ("model_down", "hang"):
            current[0].mode = stage
        elif stage == "router_stopped":
            current[0].stop()
        elif stage == "router_back":
            current[0] = routers()
        took, err = run_command(d, tmp_path, command, exit_code)
        assert took < HOOK_BUDGET_S, f"{stage}: a hook took {took:.1f} s"
        assert err == "", f"{stage}: the hook printed {err!r}"
        assert len(live_commands(d)) == n, f"{stage}: the event didn't reach the live file"
    calls_after_restart = current[0].calls

    started = time.monotonic()
    reply = json.loads(subprocess.run([sys.executable, "-m", "capture.live", "stop", "--dir", str(d)],
                                      capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(REPO)},
                                      timeout=60).stdout)
    assert time.monotonic() - started < 10
    text = Path(reply["events"]).read_text(encoding="utf-8")
    header, evs = loads_session(text)
    assert validate_session(header, evs) == []
    assert SECRET not in text
    commands = [e for e in evs if e["type"] == "command"]
    assert [(e["command"].split()[0], e["exit_code"]) for e in commands] == [
        ("make", 2), ("make", 1), ("curl", 7), ("git", 0), ("make", 0)]
    ids = [e["id"] for e in commands]
    annotated = {e["target"] for e in evs if e["type"] == "annotation"}
    assert annotated == {ids[0], ids[4]}  # before the model stopped and after the router came back
    assert header["annotation"] == {"model": "router", "unannotated": ids[1:4]}
    assert calls_after_restart >= 1  # the router really was called once it came back


def test_a_killed_capture_daemon_never_hangs_the_shell_and_its_events_are_kept(tmp_path):
    bash = shutil.which("bash") if os.name != "nt" else str(
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe")
    if not bash or not Path(bash).exists():
        pytest.skip("bash is not installed")
    env = {**os.environ, "PYTHONPATH": str(REPO), "HISTFILE": os.devnull,
           "AUTODOCS_SETTINGS": str(tmp_path / "no-settings.json")}
    env.pop("HISTCONTROL", None)
    d = tmp_path / "s"
    r = subprocess.run([sys.executable, "-m", "capture.live", "start", "--dir", str(d), "--shell", "bash",
                        "--source", "t", "--consent", "synthetic", "--license", "none", "--annotate", "rules",
                        "--term", TERM], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    env_sh = tmp_path / "capture-env.sh"
    env_sh.write_text(r.stdout, encoding="utf-8", newline="\n")
    pid = json.loads((d / ".spool" / "daemon.json").read_text(encoding="utf-8"))["pid"]
    marker = tmp_path / "killed"
    kill = (f'"$CAPTURE_PY" -c "import os, signal; os.kill({pid}, signal.SIGTERM)"; '
            f"while [ ! -e '{marker.as_posix()}' ]; do :; done")  # the test confirms the daemon is gone
    script = "\n".join([
        f"source '{env_sh.as_posix()}'",
        "echo before > a.txt",
        "false",
        kill,
        f"export API_TOKEN={SECRET}",
        f"echo {TERM} after",  # a --term from start: the daemon that knew it is gone (review R6-robust-7)
        "sh -c 'exit 3'",
        "exit 0",
        "",
    ])
    shell = subprocess.Popen([bash, "--norc", "--noprofile", "-i"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, cwd=tmp_path, env=env)
    shell.stdin.write(script)
    shell.stdin.close()
    deadline = time.monotonic() + 30
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _alive(pid), "the daemon wasn't killed"
    marker.touch()
    started = time.monotonic()
    shell.wait(60)
    after_kill = time.monotonic() - started
    stderr = shell.stderr.read()
    assert "capture hook" not in stderr and "Traceback" not in stderr, stderr
    # four commands, two hooks each, ran with the daemon gone: at most one waited for a refused connection
    assert after_kill < 4 * 2 * 1.5 + 3, f"the shell took {after_kill:.1f} s after the daemon died"

    r = subprocess.run([sys.executable, "-m", "capture.live", "stop", "--dir", str(d)], capture_output=True,
                       text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    out = Path(json.loads(r.stdout)["events"])
    text = out.read_text(encoding="utf-8")
    header, evs = loads_session(text)
    assert validate_session(header, evs) == []
    assert SECRET not in text and TERM not in text and not (d / ".spool").exists()
    # (without KAN-135's hook fix, the line that loads the hooks is recorded too)
    commands = [(e["command"], e["exit_code"]) for e in evs if e["type"] == "command"
                and not e["command"].startswith("source ")]
    # the command that killed the daemon was in flight at the crash, so it is the one thing lost
    assert commands == [("echo before > a.txt", 0), ("false", 1), ("export API_TOKEN=<TOKEN_1>", 0),
                        ("echo <NAME_1> after", 0), ("sh -c 'exit 3'", 3), ("exit 0", None)]
    assert header["capture"]["daemon_lost"] is True
    annotated = {e["target"] for e in evs if e["type"] == "annotation"}
    ids = {c: e["id"] for e in evs if e["type"] == "command" for c in [e["command"]]}
    edit = next(e for e in evs if e["type"] == "file_edit")  # `echo before > a.txt` is labelled through its edit
    assert edit["command_id"] == ids["echo before > a.txt"]
    assert {edit["id"], ids["false"]} <= annotated  # streamed before the crash, kept
    assert set(header["annotation"]["unannotated"]) == {ids[c] for c, _ in commands[2:]}


# -- the daemon is alive, dead or gone quiet: stop and purge ask it (review R6-robust-8, -9) --------


def _cli(*args, env=None):
    return subprocess.run([sys.executable, "-m", "capture.live", *args], capture_output=True, text=True,
                          env=env or {**os.environ, "PYTHONPATH": str(REPO)}, timeout=60)


def _start_daemon(d):
    r = _cli("start", "--dir", str(d), "--shell", "bash", "--source", "t", "--consent", "synthetic",
             "--license", "none")
    assert r.returncode == 0, r.stderr
    return json.loads((d / ".spool" / "daemon.json").read_text(encoding="utf-8"))["pid"]


def _wait_gone(pid, seconds=15):
    deadline = time.monotonic() + seconds
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    return not _alive(pid)


def test_purge_deletes_the_raw_data_a_killed_daemon_left_behind(tmp_path):
    d = tmp_path / "s"
    pid = _start_daemon(d)
    os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
    assert _wait_gone(pid)
    hook(d, "pre", "--cwd", str(tmp_path), f"--cmd=export API_TOKEN={SECRET}")
    assert SECRET in (d / ".spool" / "missed.jsonl").read_text(encoding="utf-8")  # raw, waiting for stop or purge
    assert (d / ".spool" / "daemon.json").exists()  # the killed daemon never removed it
    r = _cli("purge", "--dir", str(d))
    assert r.returncode == 0, r.stderr
    assert not (d / ".spool").exists()


def test_purge_still_refuses_while_the_daemon_answers(tmp_path):
    d = tmp_path / "s"
    pid = _start_daemon(d)
    try:
        r = _cli("purge", "--dir", str(d))
        assert r.returncode == 1 and "running" in r.stderr
        assert (d / ".spool" / "daemon.json").exists()
    finally:
        assert _cli("stop", "--dir", str(d)).returncode == 0
    assert _wait_gone(pid)


def test_one_failed_hook_or_a_slow_stop_never_orphans_a_live_daemon(tmp_path, monkeypatch, capsys):
    import capture.live.daemon as daemon_module
    from capture.live.__main__ import main

    monkeypatch.setenv("PYTHONPATH", str(REPO))
    d = tmp_path / "s"
    pid = _start_daemon(d)
    real_send = daemon_module.send

    def flaky(directory, msg, timeout=5.0):  # one connection reset on one hook, then a stop slower than its timeout
        if msg.get("op") == "pre" and "flaky" in msg.get("cmd", ""):
            raise ConnectionResetError("simulated")
        if msg.get("op") == "stop":
            raise TimeoutError("simulated")
        return real_send(directory, msg, timeout)

    monkeypatch.setattr(daemon_module, "send", flaky)
    for command in ["echo one", "echo flaky", "echo three"]:
        assert main(["hook", "--dir", str(d), "pre", "--cwd", str(tmp_path), f"--cmd={command}"]) == 0
        assert main(["hook", "--dir", str(d), "post", "--exit", "0"]) == 0
    assert not (d / ".spool" / "daemon.lost").exists()  # one reset doesn't write the daemon off
    assert main(["stop", "--dir", str(d)]) == 1  # it didn't finish in time: nothing is rebuilt or deleted
    assert _alive(pid) and (d / ".spool" / "daemon.json").exists()
    assert "nothing was deleted" in capsys.readouterr().err

    monkeypatch.setattr(daemon_module, "send", real_send)
    assert main(["stop", "--dir", str(d)]) == 0
    assert _wait_gone(pid), "stop left the daemon running"
    assert not (d / ".spool").exists()
    _, evs = loads_session((d / "session.events.jsonl").read_text(encoding="utf-8"))
    assert [e["command"] for e in evs if e["type"] == "command"] == ["echo one", "echo three"]


def test_stop_hands_a_daemon_that_still_answers_the_hooks_it_missed(tmp_path):
    # a refused connection marked the daemon lost, but it was only briefly unreachable
    from capture.live.recover import note_missed

    d = tmp_path / "s"
    pid = _start_daemon(d)
    run_command(d, tmp_path, "echo one", 0)
    note_missed(d, {"op": "pre", "cmd": "echo two", "cwd": str(tmp_path)})
    note_missed(d, {"op": "post", "exit": 4, "jobs": [], "cols": 0, "rows": 0})
    r = _cli("stop", "--dir", str(d))
    assert r.returncode == 0, r.stderr
    assert _wait_gone(pid), "stop left the daemon running"
    assert not (d / ".spool").exists()
    header, evs = loads_session((d / "session.events.jsonl").read_text(encoding="utf-8"))
    assert [(e["command"], e["exit_code"]) for e in evs if e["type"] == "command"] == [("echo one", 0), ("echo two", 4)]
    assert "daemon_lost" not in header.get("capture", {})


def _alive(pid):
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:  # a killed child of ours that nobody reaped yet is a zombie: gone for this test
        return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
    except OSError:
        return True
