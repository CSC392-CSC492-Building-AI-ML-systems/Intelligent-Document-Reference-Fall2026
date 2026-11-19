"""Live annotation with Model 1 through the router (KAN-127).

``capture.live start --annotate model1`` builds the annotator with
``capture.live.__main__._annotator_factory("model1")``: the streaming annotator,
the scrub guard, and ``understanding.modelio.router.model1()``, which calls the
router with the real ``RouterClient`` (httpx) at ``$ROUTER_URL``. Here the
router is a local fake that answers like a served Model 1: one JSON object per
call, after some reasoning text, the way gpt-oss writes when the server doesn't
enforce the schema. No real model runs (that is KAN-128).

What must hold:

* every call is ``tag_event``, local only, with KAN-38's decoding (temperature 0,
  seed 42, 700 tokens) and the AnnotationStandard reply schema;
* Model 1's replies become ``annotation`` events, ``model: model1``, in a session
  that passes ``validate_session``;
* the post-mortem CLI and knowledge's session loader read that session and use
  Model 1's labels.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

pytest.importorskip("httpx")  # the router client (runtime/requirements.txt)

from capture.live import Session
from capture.live.__main__ import _annotator_factory
from capture.live.daemon import CaptureDaemon, send, serve
from contracts import loads_session, validate_session
from contracts import store as session_store
from understanding.modelio.router import MODEL1_MAX_TOKENS, MODEL1_NAME, MODEL1_SEED

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
STEPS = [("make deploy", 2, None), ("cat app.cfg", 0, None), ("vim app.cfg", 0, "port = 8080\n"),
         ("make deploy", 0, None)]
# what the fake Model 1 says about each step, keyed by (command or edited file name, exit code)
REPLIES = {
    ("make deploy", 2): {"goal": "Deploy the web app", "tool": "make", "result": "failure",
                                       "mistake": "environment", "mistake_note": "port 80 needs root",
                                       "summary": "Deploy fails: port 80 is taken.", "depth": -1},
    ("cat app.cfg", 0): {"goal": "Check the configured port", "tool": "cat", "result": "success", "mistake": "none",
                      "summary": "Read app.cfg.", "depth": 0},
    ("app.cfg", None): {"goal": "Move the app to port 8080", "tool": "vim", "result": "success",
                            "mistake": "none", "summary": "Set port = 8080 in app.cfg.", "depth": 0},
    ("make deploy", 0): {"goal": "Deploy the web app", "tool": "make", "result": "success",
                                       "mistake": "none", "summary": "Deploy succeeds on port 8080.", "depth": 1},
}


class FakeModel1Router:
    """POST /v1/chat/completions like runtime/model_router in front of a served Model 1."""

    def __init__(self):
        fake = self
        self.bodies: list[dict] = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.bodies.append(body)
                target = json.loads(body["messages"][-1]["content"].rsplit("Event to annotate:", 1)[1])
                key = (target.get("command") or Path(target.get("path", "")).name, target.get("exit_code"))
                reply = REPLIES.get(key)
                text = ("The event shows the command and its exit code. " + json.dumps(reply)) if reply else "no idea"
                data = json.dumps({"choices": [{"message": {"role": "assistant", "content": text}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("x-route-target", "local")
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
def router(monkeypatch):
    r = FakeModel1Router()
    monkeypatch.setenv("ROUTER_URL", r.url)
    yield r
    r.stop()


def test_model1_annotates_a_live_session_that_postmortem_and_knowledge_read(tmp_path, router, monkeypatch):
    store = tmp_path / "store"
    monkeypatch.setenv(session_store.ENV, str(store))
    work = tmp_path / "w"
    work.mkdir()
    (work / "app.cfg").write_text("port = 80\n")

    s = Session.start(session_store.new_capture_dir(), source="t", consent="synthetic", license="CC0-1.0",
                      now=0.0, memory=True, store=store)
    d = CaptureDaemon(s, _annotator_factory("model1"), model_timeout_s=4.0)
    ready = threading.Event()
    t = threading.Thread(target=serve, args=(d,), kwargs={"ready": ready}, daemon=True)
    t.start()
    assert ready.wait(5)
    for i, (cmd, code, edit) in enumerate(STEPS):
        send(s.dir, {"op": "pre", "cmd": cmd, "cwd": str(work), "t": i * 2.0 + 1})
        if edit:
            (work / "app.cfg").write_text(edit)
        send(s.dir, {"op": "post", "exit": code, "t": i * 2.0 + 2})
    reply = send(s.dir, {"op": "stop"})
    t.join(5)
    assert reply["ok"], reply

    # every call went to the router as Model 1 tagging
    assert len(router.bodies) == len(STEPS)
    for body in router.bodies:
        assert body["task"] == "tag_event" and body["local_only"] is True
        assert (body["temperature"], body["seed"], body["max_tokens"]) == (0.0, MODEL1_SEED, MODEL1_MAX_TOKENS)
        schema = body["response_format"]["json_schema"]["schema"]
        assert set(schema["required"]) >= {"goal", "tool", "result", "mistake", "summary", "depth"}
        assert "uniqueItems" not in json.dumps(schema)

    # Model 1's replies are annotation events in a valid session
    final = Path(reply["events"])
    header, events = loads_session(final.read_text(encoding="utf-8"))
    assert validate_session(header, events) == []
    assert header["annotation"] == {"model": MODEL1_NAME, "unannotated": []}
    anns = [e for e in events if e["type"] == "annotation"]
    assert {a["model"] for a in anns} == {MODEL1_NAME}
    by_target = {a["target"]: a for a in anns}
    commands = [e for e in events if e["type"] == "command"]
    edit = next(e for e in events if e["type"] == "file_edit")
    # the vim command is annotated through its edit (the streaming annotator's rule)
    assert set(by_target) == {commands[0]["id"], commands[1]["id"], edit["id"], commands[3]["id"]}
    assert by_target[commands[0]["id"]]["mistake"] == "environment"
    assert by_target[edit["id"]]["goal"] == "Move the app to port 8080"
    assert [by_target[c["id"]]["result"] for c in (commands[0], commands[3])] == ["failure", "success"]

    env = {**os.environ, "PYTHONPATH": str(REPO), session_store.ENV: str(store)}
    # post-mortem: the failed deploy and its fix, under Model 1's goal
    r = subprocess.run([sys.executable, "-m", "artifacts.postmortem", header["id"], "--json"],
                       capture_output=True, text=True, cwd=REPO, env=env, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    (report,) = json.loads(r.stdout)
    assert report["status"] == "resolved"
    assert "Deploy the web app" in json.dumps(report)

    # knowledge: the session loader reads the store and carries Model 1's labels
    pytest.importorskip("pydantic")
    sys.path.insert(0, str(REPO / "knowledge"))
    try:
        from sessions.adapter import load_events
    finally:
        sys.path.remove(str(REPO / "knowledge"))
    loaded = {e.id: e for e in load_events()}
    failed = loaded[f"{header['id']}#{commands[0]['id']}"]
    assert failed.goal_path == ["Deploy the web app"] and "mistake" in failed.tags
    assert failed.notes["mistake"] == "environment" and failed.notes["summary"] == "Deploy fails: port 80 is taken."


def test_annotate_model1_is_offered_and_its_time_limit_stays_under_the_hook_wait(capsys):
    from capture.live.__main__ import ANNOTATE_TIMEOUT_MAX_S, HOOK_TIMEOUT_S, main

    r = subprocess.run([sys.executable, "-m", "capture.live", "start", "--help"], capture_output=True, text=True,
                       cwd=REPO, env={**os.environ, "PYTHONPATH": str(REPO)})
    assert "model1" in r.stdout and "--annotate-timeout" in r.stdout
    assert ANNOTATE_TIMEOUT_MAX_S < HOOK_TIMEOUT_S
    with pytest.raises(SystemExit) as e:
        main(["daemon", "--dir", "x", "--annotate", "model1", "--annotate-timeout", str(HOOK_TIMEOUT_S)])
    assert e.value.code == 2 and "at most" in capsys.readouterr().err
