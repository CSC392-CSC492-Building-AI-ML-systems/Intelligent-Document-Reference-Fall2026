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

from evals.real_model import smoke  # noqa: E402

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
    monkeypatch.setenv("MODEL0_URL", f"http://127.0.0.1:{_free_port()}")  # no Model 0 here: that stage skips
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
    assert smoke.main(["--router", router.url, "--out", str(tmp_path / "out.json")]) == 0
    summary = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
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
    assert smoke.main(["--router", router.url, "--out", str(tmp_path / "out.json")]) == 1
    stages = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["stages"]
    assert {n: s["status"] for n, s in stages.items()} == {
        "model1_tagging": "failed", "interviewer": "failed", "generate_runbook": "failed", "ask": "failed",
        "model0": "skipped"}
    assert stages["generate_runbook"]["written_by"] == "events" and stages["ask"]["answered_by"] == "search"


def test_no_router_or_no_model_skips_everything(tmp_path, stack):
    assert smoke.main(["--router", f"http://127.0.0.1:{_free_port()}", "--out", str(tmp_path / "a.json")]) == 0
    stages = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))["stages"]
    assert {s["status"] for s in stages.values()} == {"skipped"}
    assert "no router" in stages["ask"]["reason"]

    model, router = stack(good_reply)
    model.stop()  # the router is up, its local model is not
    assert smoke.main(["--router", router.url, "--out", str(tmp_path / "b.json")]) == 0
    stages = json.loads((tmp_path / "b.json").read_text(encoding="utf-8"))["stages"]
    assert {s["status"] for s in stages.values()} == {"skipped"}
    assert "didn't answer" in stages["ask"]["reason"]


class FakeModel0Llama:
    """llama-server's /completion and /health for the Model 0 service: typed chunks are new events."""

    def __init__(self, reply=None):
        self.prompts: list[str] = []
        self.reply = reply
        self.healthy = True

    def __call__(self, request):
        import httpx

        if request.url.path == "/health":
            return httpx.Response(200 if self.healthy else 503, json={"status": "ok"})
        body = json.loads(request.content)
        self.prompts.append(body["prompt"])
        ts = body["grammar"].split('"')[1].split(",")[0]
        target = body["prompt"].rsplit("### TARGET LINE", 1)[1]
        label = "new" if "<user_input" in target else "old"
        return httpx.Response(200, json={"content": self.reply or f"{ts}, {label} event"})


class Model0Service:
    """runtime/model0's real service under uvicorn, with a fake llama.cpp server behind it."""

    def __init__(self, llama):
        import httpx
        import uvicorn

        smoke._paths()
        from model0.config import Model0Settings
        from model0.service import LlamaServerClassifier, create_app

        settings = Model0Settings(llama_url="http://llama.test", model="phi-4+model_0_streaming_timestamp",
                                  quant="Q4_K_M", timeout_s=5)
        clf = LlamaServerClassifier("http://llama.test", transport=httpx.MockTransport(llama))
        port = _free_port()
        self.server = uvicorn.Server(uvicorn.Config(create_app(clf, settings), host="127.0.0.1", port=port,
                                                    log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 20
        while not self.server.started:
            assert time.monotonic() < deadline, "Model 0 service did not start"
            time.sleep(0.02)
        self.url = f"http://127.0.0.1:{port}"

    def stop(self):
        self.server.should_exit = True
        self.thread.join(timeout=10)


@pytest.fixture
def model0(monkeypatch):
    made = []

    def make(llama):
        svc = Model0Service(llama)
        made.append(svc)
        monkeypatch.setenv("MODEL0_URL", svc.url)
        return svc

    yield make
    for svc in made:
        svc.stop()


def test_model0_stage_checks_the_served_boundary_model_without_a_router(tmp_path, model0, monkeypatch):
    llama = FakeModel0Llama()
    model0(llama)
    out = tmp_path / "out.json"
    # no router: the router stages skip, Model 0 still runs (it isn't behind the router)
    assert smoke.main(["--router", f"http://127.0.0.1:{_free_port()}", "--stage", "model0", "--stage", "ask",
                       "--out", str(out)]) == 0
    summary = json.loads(out.read_text(encoding="utf-8"))
    stages = summary["stages"]
    assert stages["ask"]["status"] == "skipped"
    m0 = stages["model0"]
    assert m0["status"] == "passed", m0
    assert m0["model"] == "phi-4+model_0_streaming_timestamp" and m0["quant"] == "Q4_K_M"
    assert m0["decisions"] == m0["chunks"] == len(llama.prompts) > 0
    assert m0["commands"] > 0 and m0["commands_marked_new"] == m0["commands"] == m0["new_events"]
    assert isinstance(m0["median_ms"], float) and isinstance(m0["seconds"], float)
    # each call was Model 0's trained prompt layout, and no window is longer than 15 chunks
    assert all(p.startswith("<|im_start|>user<|im_sep|>") for p in llama.prompts)
    assert all(p.count("timestamp=") <= 15 for p in llama.prompts)


def test_model0_answers_out_of_format_fail_the_stage(tmp_path, model0):
    model0(FakeModel0Llama(reply="I think this is a new event"))
    out = tmp_path / "out.json"
    assert smoke.main(["--router", f"http://127.0.0.1:{_free_port()}", "--stage", "model0", "--out", str(out)]) == 1
    m0 = json.loads(out.read_text(encoding="utf-8"))["stages"]["model0"]
    assert m0["status"] == "failed" and m0["decisions"] == 0 and "HTTP 502" in m0["errors"][0]


def test_model0_stage_skips_without_the_service_or_its_model(tmp_path, monkeypatch, model0):
    monkeypatch.setenv("MODEL0_URL", f"http://127.0.0.1:{_free_port()}")
    out = tmp_path / "a.json"
    assert smoke.main(["--router", f"http://127.0.0.1:{_free_port()}", "--stage", "model0", "--out", str(out)]) == 0
    m0 = json.loads(out.read_text(encoding="utf-8"))["stages"]["model0"]
    assert m0["status"] == "skipped" and "no Model 0 service" in m0["reason"]

    llama = FakeModel0Llama()
    svc = model0(llama)
    llama.healthy = False  # the service is up, the llama.cpp server behind it is not
    assert smoke.main(["--model0", svc.url, "--router", f"http://127.0.0.1:{_free_port()}", "--stage", "model0",
                       "--out", str(out)]) == 0
    m0 = json.loads(out.read_text(encoding="utf-8"))["stages"]["model0"]
    assert m0["status"] == "skipped" and "no model behind it" in m0["reason"]
