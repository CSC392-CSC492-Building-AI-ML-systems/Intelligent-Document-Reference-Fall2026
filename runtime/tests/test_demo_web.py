from fastapi.testclient import TestClient

from conftest import FakeClassifier, make_settings, signals
from model_router.demo import SAMPLES
from model_router.demo_web import create_app


def client(sig):
    return TestClient(create_app(make_settings(), FakeClassifier(sig)))


def test_page_and_config():
    c = client(signals())
    assert "Where would this request go?" in c.get("/").text
    cfg = c.get("/api/config").json()
    assert cfg["sensitive_gate"] == 0.5 and len(cfg["samples"]) == len(SAMPLES)


def test_sensitive_request_returns_censored_text():
    d = client(signals(complexity=1.8, sensitive=0.93)).post("/api/grade", json={"text": SAMPLES[3]}).json()
    assert d["target"] == "local" and d["rule"] == "sensitive" and d["sensitive_over_limit"]
    assert "sk_live" not in d["scrubbed"] and d["redactions"] == {"secret": 1, "ip": 1}


def test_complex_clean_request_goes_cloud_without_censoring():
    d = client(signals(complexity=1.8, sensitive=0.05)).post("/api/grade", json={"text": SAMPLES[1]}).json()
    assert (d["target"], d["rule"], d["scrubbed"]) == ("cloud", "complex", None)


def test_jev_down_is_a_clear_error():
    r = client(TimeoutError("down")).post("/api/grade", json={"text": "x"})
    assert r.status_code == 502 and "Could not reach Jev" in r.json()["error"]


def test_empty_text_rejected():
    assert client(signals()).post("/api/grade", json={"text": "  "}).status_code == 400
