"""Stage failures during a running session, on the search side (KAN-139).

* The hint API (the copilot's view of the index) stops while a shell is using it: the
  shell keeps going at full speed, prints nothing, and hints simply stop.
* The router stops while sessions are being answered from: `ask` falls back to what
  the search found, with citations, instead of failing or waiting. The real
  RouterClient (runtime/model_router/client.py) talks to a local fake router.

Capture, the annotator's model and the router on the capture side are tested in
evals/integration/test_stage_failures.py.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import copilot
from agent.ask import ask
from agent.knowledge import Knowledge
from copilot.api import HintServer, RateLimit
from copilot.hints import Hinter
from copilot.live import LiveSessions
from llm import router_complete
from sessions.adapter import load_event_sessions

REPO = Path(__file__).resolve().parents[2]
HOOK = Path(copilot.__file__).parent / "hooks" / "autodocs-hints.bash"


def header(session_id, started="2026-01-01T00:00:00+00:00"):
    return {"type": "session", "schema": "events-v1", "id": session_id, "origin": "live", "started": started,
            "provenance": {"source": "t", "consent": "synthetic", "license": "CC0-1.0"},
            "redaction": {"version": "synthetic", "replaced": {}}}


def command(event_id, t, text, exit_code, output=""):
    return {"type": "command", "id": event_id, "t": t, "t_end": t + 1, "duration": 1.0, "command": text, "cwd": "/srv",
            "exit_code": exit_code, "output": output, "output_truncated": False}


def write_session(path, *objects):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(o) + "\n" for o in objects), encoding="utf-8")


def sessions(tmp_path):
    """A past session where `pip install requests` failed and a venv fixed it, and one being captured now."""
    folder = tmp_path / "sessions"
    write_session(folder / "past" / "session.events.jsonl", header("past"),
                  command("c1", 1, "pip install requests", 1, "error: externally-managed-environment"),
                  command("c2", 2, "python3 -m venv .venv", 0),
                  command("c3", 3, "pip install requests", 0, "Successfully installed requests"))
    write_session(folder / "now" / "live.events.jsonl", header("now", "2026-11-13T09:00:00+00:00"),
                  command("c1", 1, "ls", 0))
    (folder / "now" / ".spool").mkdir()
    return folder


def find_bash():
    if os.name == "nt":  # "bash" on PATH can be the WSL launcher
        git = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
        return str(git) if git.exists() else None
    return shutil.which("bash")


BASH = find_bash()


@pytest.mark.skipif(not BASH or not shutil.which("curl"), reason="needs bash and curl")
def test_hints_go_quiet_when_the_hint_api_stops_during_a_session(tmp_path):
    live = LiveSessions(sessions(tmp_path))
    server = HintServer(Hinter(live.tools, live=live), port=0, rate=RateLimit(0, 0))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    tty = tmp_path / "tty"
    env = {**os.environ, "AUTODOCS_HINTS_URL": f"http://127.0.0.1:{server.server_address[1]}",
           "AUTODOCS_HINTS_TTY": tty.as_posix(), "AUTODOCS_HINTS_DIR": (tmp_path / "hints").as_posix(),
           "HISTFILE": "/dev/null"}
    env.pop("HISTCONTROL", None)
    shell = subprocess.Popen([BASH, "--norc", "--noprofile", "-i"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, env=env, start_new_session=os.name != "nt")
    try:
        shell.stdin.write(f"pip() {{ return 1; }}\nsource '{HOOK.as_posix()}'\npip install requests\n")
        shell.stdin.flush()
        deadline = time.monotonic() + 15
        while not (tty.exists() and tty.read_bytes()) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert b"venv" in tty.read_bytes(), "no hint while the API was up"

        server.shutdown()  # the index goes away mid-session
        server.server_close()
        started = time.monotonic()
        shell.stdin.write("pip install requests\npip install requests\necho still-here\nexit 0\n")
        shell.stdin.close()
        shell.wait(30)
        took = time.monotonic() - started
    finally:
        if shell.poll() is None:
            shell.kill()
    time.sleep(3)  # hint requests run in the background: give any late one time to show up
    out, err = shell.stdout.read(), shell.stderr.read()
    assert "still-here" in out
    assert took < 5, f"the shell took {took:.1f} s with the hint API stopped"
    assert tty.read_bytes().count(b"\x1b[L") == 1  # the one hint from before; nothing after
    assert "curl" not in err and "refused" not in err.lower(), err


class FakeRouter:
    def __init__(self, reply):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                data = json.dumps({"choices": [{"message": {"role": "assistant", "content": reply}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def real_router_client(monkeypatch):
    """runtime/model_router/client.py as `model_router.client`, without the router's own dependencies."""
    pytest.importorskip("httpx")
    path = REPO / "runtime" / "model_router" / "client.py"
    if not path.exists():
        pytest.skip("runtime/model_router is not in this checkout")
    spec = importlib.util.spec_from_file_location("model_router.client", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    package = types.ModuleType("model_router")
    package.client = module
    monkeypatch.setitem(sys.modules, "model_router", package)
    monkeypatch.setitem(sys.modules, "model_router.client", module)


def test_ask_falls_back_to_search_when_the_router_stops_during_a_session(tmp_path, monkeypatch, real_router_client):
    router = FakeRouter("Make a virtual environment first [1].")
    monkeypatch.setenv("ROUTER_URL", router.url)
    knowledge = Knowledge(str(tmp_path / "k.db"), None, load_event_sessions(sessions(tmp_path)))
    question = "how did I fix pip install requests failing with externally-managed-environment?"

    answer = ask(knowledge, question, complete=router_complete("qa"))
    assert answer.answered_by == "model" and answer.citations

    router.stop()
    started = time.monotonic()
    answer = ask(knowledge, question, complete=router_complete("qa"))
    assert time.monotonic() - started < 5
    assert answer.answered_by == "search" and answer.citations
    assert "isn't available" in answer.text
    assert "past" in {c.session_id for c in answer.citations}
