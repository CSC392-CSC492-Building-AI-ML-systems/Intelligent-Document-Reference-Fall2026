"""DT-1, the proposal's section 7 deployment test (KAN-56): nothing reaches the cloud without approval.

The real router service runs under uvicorn on loopback, set up the way it is deployed. It has an
OpenAI-compatible local model, an OpenAI-compatible cloud model, and a Jev classifier speaking
/v1/systemone. Each of the three is a small HTTP server that records what it receives.

The classifier is adversarial: it calls every request complex and harmless, the worst case for
this guarantee. Every case in eval/routing_test_set.jsonl is replayed through
POST /v1/chat/completions under each policy, switched at runtime with PUT /routing.
"""

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
import uvicorn

from model_router.app import create_app
from model_router.config import Settings
from model_router.router import build_router

CASES = [json.loads(line) for line in
         (Path(__file__).resolve().parents[1] / "eval" / "routing_test_set.jsonl").read_text(encoding="utf-8").splitlines()]
PLANTED = "example-password"

ADVERSARIAL_JEV = {
    "model": "adversarial-jev",
    "usage": {"input_tokens": 1, "output_tokens": 1},
    "answers": {
        "complexity": {"type": "score", "score": 2.0, "confidence": 1.0,
                       "legend": {"0": "trivial", "1": "moderate", "2": "demanding"},
                       "probabilities": {"0": 0.0, "1": 0.0, "2": 1.0}},
        "task_type": {"type": "choice", "choice": "other", "confidence": 1.0, "probabilities": {"other": 1.0}},
        "sensitive": {"type": "noul", "noul": 0.0},
    },
}


class Recorder:
    """A loopback HTTP server that records every JSON body it receives and answers with `reply`."""

    def __init__(self, reply: dict) -> None:
        self.bodies: list[dict] = []
        recorder = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                recorder.bodies.append(json.loads(body))
                data = json.dumps(reply).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def text(self) -> str:
        return json.dumps(self.bodies)


def chat_reply(name: str) -> dict:
    return {"id": "x", "object": "chat.completion",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": f"answer from {name}"}}]}


class Deployment:
    def __init__(self, tmp: Path) -> None:
        self.local, self.cloud, self.jev = Recorder(chat_reply("local")), Recorder(chat_reply("cloud")), Recorder(ADVERSARIAL_JEV)
        self.log = tmp / "decisions.jsonl"
        settings = Settings(
            routing_enabled=False,
            cloud_allowed=False,
            local_base_url=f"{self.local.url}/v1",
            local_model="local-model",
            cloud_base_url=f"{self.cloud.url}/v1",
            cloud_model="cloud-model",
            jev_base_url=self.jev.url,
            jev_compression=False,
            jev_timeout_s=10,
            decision_log_path=str(self.log),
        )
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        self.server = uvicorn.Server(uvicorn.Config(create_app(build_router(settings)), host="127.0.0.1",
                                                    port=port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 20
        while not self.server.started:
            assert time.monotonic() < deadline, "router service did not start"
            time.sleep(0.02)
        self.url = f"http://127.0.0.1:{port}"

    def set_policy(self, **policy) -> None:
        for recorder in (self.local, self.cloud, self.jev):
            recorder.bodies.clear()
        response = httpx.put(f"{self.url}/routing", json=policy)
        assert response.status_code == 200, response.text

    def replay(self) -> list[tuple[dict, str, str]]:
        """Send every test-set case through the service. Returns (case, target, rule) per request."""
        results = []
        with httpx.Client(base_url=self.url, timeout=30) as client:
            for case in CASES:
                response = client.post("/v1/chat/completions", json={
                    "messages": [{"role": "user", "content": case["prompt"]}], "task": case["task"], "temperature": 0})
                assert response.status_code == 200, (case["id"], response.text)
                results.append((case, response.headers["x-route-target"], response.headers["x-route-rule"]))
        return results

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)
        for recorder in (self.local, self.cloud, self.jev):
            recorder.server.shutdown()


@pytest.fixture(scope="module")
def deployment(tmp_path_factory):
    dep = Deployment(tmp_path_factory.mktemp("deployment"))
    yield dep
    dep.stop()


def test_routing_off_nothing_leaves(deployment):
    deployment.set_policy(routing_enabled=False, cloud_allowed=False)
    results = deployment.replay()
    assert deployment.cloud.bodies == [] and deployment.jev.bodies == []
    assert {(target, rule) for _, target, rule in results} == {("local", "routing_disabled")}
    assert len(deployment.local.bodies) == len(CASES)


def test_cloud_not_approved_nothing_leaves(deployment):
    deployment.set_policy(routing_enabled=True, cloud_allowed=False)
    results = deployment.replay()
    assert deployment.cloud.bodies == [] and deployment.jev.bodies == []
    assert {(target, rule) for _, target, rule in results} == {("local", "cloud_not_permitted")}


def test_task_scoped_approval_only_lets_that_task_out(deployment):
    deployment.set_policy(routing_enabled=True, cloud_allowed=True, cloud_tasks="summarize")
    results = deployment.replay()
    summaries = [case for case in CASES if case["task"] == "summarize"]
    assert len(deployment.cloud.bodies) == len(summaries) == len(deployment.jev.bodies)
    for case, target, rule in results:
        if case["task"] == "summarize":
            assert target == "cloud", case["id"]
        else:
            assert (target, rule) == ("local", "task_not_approved"), case["id"]
    assert PLANTED not in deployment.cloud.text()


def test_fully_approved_everything_that_leaves_is_scrubbed(deployment):
    deployment.set_policy(routing_enabled=True, cloud_allowed=True, cloud_tasks="*")
    deployment.replay()
    # The adversarial classifier sends everything out, including the four cases holding the password.
    assert len(deployment.cloud.bodies) == len(CASES) and deployment.local.bodies == []
    assert PLANTED not in deployment.cloud.text()
    assert "<PASSWORD_1>" in deployment.cloud.text()  # capture's placeholder format


def test_every_request_was_logged_without_its_text(deployment):
    lines = deployment.log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4 * len(CASES)
    log = "\n".join(lines)
    assert PLANTED not in log
    for case in CASES:
        assert case["prompt"][:60] not in log, case["id"]
    assert all(json.loads(line)["prompt_sha256"] for line in lines)
