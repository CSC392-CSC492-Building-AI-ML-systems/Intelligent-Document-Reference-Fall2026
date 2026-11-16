"""The real-model smoke test (KAN-128) against the real router service and a fake llama.cpp server.

The router is runtime/model_router's app under uvicorn, as deployed (routing off: every call is
served locally). Behind it is a small OpenAI-compatible server that answers each caller the way a
cooperative model would. CI has no model, so this checks the script's wiring: every caller reaches
the model through the router with its own task and parameters, each stage passes on good replies
and fails on bad ones, and a missing model or router skips everything with exit status 0.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pytest.importorskip("uvicorn")
pytest.importorskip("sqlite_vec")

from evals.model_smoke import smoke  # noqa: E402

TAG = {"goal": "Change the nginx listen port", "tool": "vim", "subtools": ["sudo"], "result": "success",
       "mistake": "none", "summary": "Edit the nginx site config.", "depth": 0}


def good_reply(body: dict) -> str:
    prompt = body["messages"][-1]["content"]
    if body.get("response_format"):
        return json.dumps(TAG)
    if prompt.startswith("Rephrase this question"):
        return "What did you expect to happen, and what do you think went wrong?"
    if prompt.startswith("Answer the question"):
        return "The edited config had a syntax error, which nginx -t reported [1]."
    if "Reply with the word OK" in prompt:
        return "OK"
    return "1. Edit the listen port in the site config.\n2. Test the config.\n3. Reload nginx."


class FakeLlamaServer:
    """POST /v1/chat/completions like llama-server; records every body."""

    def __init__(self, answer):
        fake = self
        self.bodies: list[dict] = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.bodies.append(body)
                data = json.dumps({"id": "x", "object": "chat.completion", "model": body.get("model"),
                                   "choices": [{"index": 0, "message": {"role": "assistant",
                                                                        "content": answer(body)}}]}).encode()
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


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class RouterService:
    def __init__(self, local_url: str, tmp):
        import uvicorn

        smoke._paths()
        from model_router.app import create_app
        from model_router.config import Settings
        from model_router.router import build_router

        settings = Settings(routing_enabled=False, cloud_allowed=False, local_base_url=f"{local_url}/v1",
                            local_model="fake-llama", jev_base_url="http://127.0.0.1:9", jev_compression=False,
                            decision_log_path=str(tmp / "decisions.jsonl"))
        port = _free_port()
        self.server = uvicorn.Server(uvicorn.Config(create_app(build_router(settings)), host="127.0.0.1",
                                                    port=port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 20
        while not self.server.started:
            assert time.monotonic() < deadline, "router did not start"
            time.sleep(0.02)
        self.url = f"http://127.0.0.1:{port}"

    def stop(self):
        self.server.should_exit = True
        self.thread.join(timeout=10)


@pytest.fixture
def stack(tmp_path, monkeypatch):
    monkeypatch.delenv("ROUTER_URL", raising=False)
    made = []

    def make(answer):
        model = FakeLlamaServer(answer)
        router = RouterService(model.url, tmp_path)
        made.append((model, router))
        return model, router

    yield make
    for model, router in made:
        router.stop()
        model.stop()


def test_every_caller_reaches_the_served_model_through_the_router(tmp_path, stack):
    model, router = stack(good_reply)
    assert smoke.main(["--router", router.url, "--out", str(tmp_path / "out")]) == 0
    summary = json.loads((tmp_path / "out" / "summary.json").read_text(encoding="utf-8"))
    stages = summary["stages"]
    assert summary["model"] == "fake-llama"
    assert {n: s["status"] for n, s in stages.items()} == {
        "model1_tagging": "passed", "interviewer": "passed", "generate_runbook": "passed", "ask": "passed",
        "model0": "skipped"}
    assert all(isinstance(s["seconds"], float) for n, s in stages.items() if n != "model0")
    assert stages["model1_tagging"]["annotations"] >= 3 and stages["model1_tagging"]["replies_not_matching_schema"] == 0
    # Model 1's decoding reached the model server through the router
    tagging = [b for b in model.bodies if b.get("response_format")]
    assert tagging and all((b["temperature"], b["seed"], b["max_tokens"]) == (0.0, 42, 700) for b in tagging)
    assert all(b["model"] == "fake-llama" for b in model.bodies)
    # nothing was sent to a cloud model: the router logged every call as local
    log = [json.loads(line) for line in (tmp_path / "decisions.jsonl").read_text(encoding="utf-8").splitlines()]
    assert log and {row["served_by"] for row in log} == {"local"}


def test_replies_the_callers_reject_fail_their_stage(tmp_path, stack):
    _, router = stack(lambda body: "OK" if "Reply with the word OK" in body["messages"][-1]["content"]
                      else "I am not sure what you mean.")
    assert smoke.main(["--router", router.url, "--out", str(tmp_path / "out")]) == 1
    stages = json.loads((tmp_path / "out" / "summary.json").read_text(encoding="utf-8"))["stages"]
    assert {n: s["status"] for n, s in stages.items()} == {
        "model1_tagging": "failed", "interviewer": "failed", "generate_runbook": "failed", "ask": "failed",
        "model0": "skipped"}
    assert stages["generate_runbook"]["written_by"] == "events" and stages["ask"]["answered_by"] == "search"


def test_no_router_or_no_model_skips_everything(tmp_path, stack):
    assert smoke.main(["--router", f"http://127.0.0.1:{_free_port()}", "--out", str(tmp_path / "a")]) == 0
    stages = json.loads((tmp_path / "a" / "summary.json").read_text(encoding="utf-8"))["stages"]
    assert {s["status"] for s in stages.values()} == {"skipped"}
    assert "no router" in stages["ask"]["reason"]

    model, router = stack(good_reply)
    model.stop()  # the router is up, its local model is not
    assert smoke.main(["--router", router.url, "--out", str(tmp_path / "b")]) == 0
    stages = json.loads((tmp_path / "b" / "summary.json").read_text(encoding="utf-8"))["stages"]
    assert {s["status"] for s in stages.values()} == {"skipped"}
    assert "didn't answer" in stages["ask"]["reason"]
