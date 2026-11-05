from fastapi.testclient import TestClient

from conftest import FakeClassifier, make_router, make_settings, signals
from model_router.app import create_app

BODY = {"model": "ignored", "messages": [{"role": "user", "content": "tag: ls -la"}], "temperature": 0}


def client_for(**kwargs):
    router, local, cloud, clf = make_router(**kwargs)
    return TestClient(create_app(router)), local, cloud, clf


def test_chat_completions_local_with_route_headers():
    client, local, cloud, _ = client_for(settings=make_settings(routing_enabled=False))
    r = client.post("/v1/chat/completions", json=BODY)
    assert r.status_code == 200 and r.json()["choices"][0]["message"]["content"] == "from local"
    assert r.headers["x-route-target"] == "local" and r.headers["x-route-rule"] == "routing_disabled"
    assert local.payloads[0]["temperature"] == 0 and local.payloads[0]["model"] == "local-model"


def test_chat_completions_cloud():
    client, _, cloud, _ = client_for(classifier=FakeClassifier(signals(complexity=1.9)))
    r = client.post("/v1/chat/completions", json=BODY)
    assert r.headers["x-route-target"] == "cloud" and r.headers["x-route-model"] == "cloud-model"


def test_local_only_body_flag():
    client, _, cloud, clf = client_for(classifier=FakeClassifier(signals(complexity=1.9)))
    r = client.post("/v1/chat/completions", json={**BODY, "local_only": True})
    assert r.headers["x-route-rule"] == "request_local_only" and cloud.payloads == [] and clf.calls == []


def test_route_dry_run_does_not_call_models():
    client, local, cloud, _ = client_for(classifier=FakeClassifier(signals(complexity=1.9)))
    r = client.post("/route", json={"messages": BODY["messages"]})
    assert r.json()["decision"]["target"] == "cloud" and r.json()["signals"]["complexity"] == 1.9
    assert local.payloads == [] and cloud.payloads == []


def test_toggle_routing_flag():
    client, *_ = client_for(settings=make_settings(routing_enabled=False, cloud_allowed=True),
                            classifier=FakeClassifier(signals(complexity=1.9)))
    assert client.get("/routing").json()["routing_enabled"] is False
    assert client.put("/routing", json={"routing_enabled": True}).json()["routing_enabled"] is True
    assert client.post("/v1/chat/completions", json=BODY).headers["x-route-target"] == "cloud"


def test_local_failure_is_502():
    client, *_ = client_for(settings=make_settings(routing_enabled=False), local_fail=True)
    assert client.post("/v1/chat/completions", json=BODY).status_code == 502


def test_stream_rejected():
    client, *_ = client_for()
    assert client.post("/v1/chat/completions", json={**BODY, "stream": True}).status_code == 400


def test_health():
    client, *_ = client_for()
    assert client.get("/health").json()["status"] == "ok"
