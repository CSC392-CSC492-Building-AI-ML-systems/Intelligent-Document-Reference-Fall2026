"""KAN-50: the Model 0 service contract, with a fake llama.cpp server (no weights needed)."""

import json
import math

import httpx
import pytest
from fastapi.testclient import TestClient

from model0.client import Model0Client
from model0.config import DEFAULT_LLAMA_URL, Model0Settings
from model0.prompt import build_prompt, Chunk, reply_grammar
from model0.service import LlamaServerClassifier, create_app, main, new_probability

SETTINGS = Model0Settings(llama_url="http://llama.test", model="phi-4+model_0_streaming_timestamp", quant="Q4_K_M",
                          timeout_s=5)
WINDOW = [{"kind": "system_output", "timestamp": "0.5", "text": "demo@box:~$ "},
          {"kind": "user_input", "timestamp": "1.25", "text": "l"}]


class FakeLlama:
    """Answers /completion like llama-server does, recording what it was sent."""

    def __init__(self, label="new", probs=True, status=200, content=None):
        self.label, self.probs, self.status, self.content = label, probs, status, content
        self.bodies = []
        self.healthy = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200 if self.healthy else 503, json={"status": "ok"})
        body = json.loads(request.content)
        self.bodies.append(body)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "boom"})
        ts = body["grammar"].split('"')[1].split(",")[0]
        data = {"content": self.content if self.content is not None else f"{ts}, {self.label} event"}
        if self.probs:
            data["completion_probabilities"] = [
                {"token": ts, "logprob": 0.0, "top_logprobs": [{"token": ts, "logprob": 0.0}]},
                {"token": ",", "logprob": 0.0, "top_logprobs": [{"token": ",", "logprob": 0.0}]},
                {"token": " " + self.label, "logprob": math.log(0.8),
                 "top_logprobs": [{"token": " new", "logprob": math.log(0.8 if self.label == "new" else 0.2)},
                                  {"token": " old", "logprob": math.log(0.2 if self.label == "new" else 0.8)}]},
            ]
        return httpx.Response(200, json=data)


def service(fake: FakeLlama) -> TestClient:
    clf = LlamaServerClassifier("http://llama.test", transport=httpx.MockTransport(fake))
    return TestClient(create_app(clf, SETTINGS))


def test_boundary_answers_with_the_decision_and_its_labels():
    fake = FakeLlama("new")
    r = service(fake).post("/boundary", json={"window": WINDOW, "recording_id": "rec-1"})
    assert r.status_code == 200
    out = r.json()
    assert out["timestamp"] == "1.25" and out["new_event"] is True and out["label"] == "new event"
    assert out["score"] == pytest.approx(0.8)
    assert (out["model"], out["quant"], out["backend"], out["window"]) == (SETTINGS.model, "Q4_K_M", "llama.cpp", 2)
    assert out["latency_ms"] >= 0


def test_the_llama_request_is_the_trained_prompt_greedy_and_constrained():
    fake = FakeLlama("old")
    out = service(fake).post("/boundary", json={"window": WINDOW}).json()
    assert out["new_event"] is False and out["score"] == pytest.approx(0.2)
    sent = fake.bodies[0]
    assert sent["prompt"] == build_prompt([Chunk(**c) for c in WINDOW])
    assert sent["grammar"] == reply_grammar("1.25")
    assert sent["temperature"] == 0.0 and sent["n_predict"] <= 32


def test_score_is_null_when_the_server_reports_no_probabilities():
    out = service(FakeLlama("new", probs=False)).post("/boundary", json={"window": WINDOW}).json()
    assert out["new_event"] is True and out["score"] is None


def test_new_probability_reads_old_style_probs_too():
    assert new_probability([{"probs": [{"tok_str": "old", "prob": 0.75}, {"tok_str": "new", "prob": 0.25}]}]) == 0.25
    assert new_probability(None) is None and new_probability([{"top_logprobs": []}]) is None


@pytest.mark.parametrize("bad", [
    {"window": []},
    {"window": [{"kind": "stdout", "timestamp": "1", "text": ""}]},
    {"window": [{"kind": "user_input", "timestamp": "one", "text": ""}]},
    {"window": WINDOW * 8},  # 16 chunks: more than the trained window
])
def test_bad_requests_are_rejected_before_the_model(bad):
    fake = FakeLlama()
    assert service(fake).post("/boundary", json=bad).status_code == 422
    assert fake.bodies == []


def test_backend_down_is_503_and_a_wrong_answer_is_502():
    assert service(FakeLlama(status=500)).post("/boundary", json={"window": WINDOW}).status_code == 503
    assert service(FakeLlama(content="maybe")).post("/boundary", json={"window": WINDOW}).status_code == 502
    assert service(FakeLlama(content="9.99, new event")).post("/boundary", json={"window": WINDOW}).status_code == 502


def test_health_reports_the_backend_and_the_weights():
    fake = FakeLlama()
    body = service(fake).get("/health").json()
    assert body == {"status": "ok", "backend": "llama.cpp", "backend_ready": True, "model": SETTINGS.model,
                    "quant": "Q4_K_M", "window": 15}
    fake.healthy = False
    assert service(fake).get("/health").json()["status"] == "unavailable"


def test_no_chunk_text_reaches_the_log(caplog):
    caplog.set_level("INFO", logger="model0")
    private = [{"kind": "user_input", "timestamp": "2.0", "text": "cat notes-project-zephyr.txt"}]
    service(FakeLlama()).post("/boundary", json={"window": private})
    assert caplog.records and "zephyr" not in caplog.text


def test_client_round_trip_through_the_app():
    app = service(FakeLlama("new"))

    def forward(request: httpx.Request) -> httpx.Response:
        r = app.request(request.method, request.url.path, content=request.content,
                        headers={"content-type": "application/json"})
        return httpx.Response(r.status_code, json=r.json())

    client = Model0Client("http://model0.test", transport=httpx.MockTransport(forward))
    out = client.boundary([Chunk(**c) for c in WINDOW], recording_id="rec-2")
    assert out["new_event"] is True and client.health()["backend_ready"] is True


def test_settings_defaults_and_overrides(monkeypatch):
    for var in ("MODEL0_LLAMA_URL", "MODEL0_MODEL", "MODEL0_QUANT", "MODEL0_TIMEOUT_S"):
        monkeypatch.delenv(var, raising=False)
    s = Model0Settings.from_env()
    assert s.llama_url == DEFAULT_LLAMA_URL == "http://127.0.0.1:8082" and s.quant == "Q4_K_M"
    monkeypatch.setenv("MODEL0_LLAMA_URL", "http://127.0.0.1:9999/")
    monkeypatch.setenv("MODEL0_QUANT", "Q8_0")
    s = Model0Settings.from_env()
    assert s.llama_url == "http://127.0.0.1:9999" and s.quant == "Q8_0"


def test_the_cli_refuses_a_non_loopback_host():
    assert main(["--host", "0.0.0.0"]) == 2
