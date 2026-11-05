import json
from typing import Any

import httpx
import pytest

from model_router.backends import ChatBackend
from model_router.config import Settings
from model_router.log import DecisionLogger
from model_router.router import Router
from model_router.schemas import RouteSignals
from model_router.scrub import RegexScrubber

# Every environment variable Settings reads, so a developer's shell can't change test results.
SETTING_VARS = [name.upper() for name in Settings.model_fields] + ["TYPESAFE_API_KEY"]


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch, tmp_path):
    """Keep tests independent of the developer's environment and .env file."""
    for var in SETTING_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Fail any test that opens a non-loopback connection. All model traffic must be faked."""
    import socket

    real_connect = socket.socket.connect

    def guarded(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise RuntimeError(f"test tried to reach the network: {address!r}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


def make_settings(**overrides: Any) -> Settings:
    base = dict(cloud_base_url="https://cloud.example/v1", cloud_model="cloud-model", decision_log_path="")
    return Settings(**{**base, **overrides})


def signals(complexity=0.2, confidence=0.9, sensitive=0.05, task_type="tag_event") -> RouteSignals:
    return RouteSignals(
        complexity=complexity,
        complexity_confidence=confidence,
        task_type=task_type,
        task_type_confidence=0.9,
        sensitive=sensitive,
        classifier_model="fake-jev",
        latency_ms=1.0,
    )


class FakeClassifier:
    def __init__(self, result: RouteSignals | Exception | None = None) -> None:
        self.result = result if result is not None else signals()
        self.calls: list[list[dict[str, Any]]] = []

    def classify(self, messages):
        self.calls.append(messages)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeBackend:
    """A ChatBackend over httpx.MockTransport that records every payload it receives."""

    def __init__(self, name: str, fail: bool = False) -> None:
        self.payloads: list[dict[str, Any]] = []
        self.fail = fail

        def handler(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content)
            self.payloads.append(payload)
            if self.fail:
                return httpx.Response(503, json={"error": "down"})
            return httpx.Response(200, json={"id": "x", "object": "chat.completion",
                                             "choices": [{"index": 0, "message": {"role": "assistant", "content": f"from {name}"}}]})

        self.backend = ChatBackend(name, f"http://{name}.test/v1", f"{name}-model", transport=httpx.MockTransport(handler))


def make_router(settings=None, classifier=None, local_fail=False, cloud_fail=False, log_path=None):
    settings = settings or make_settings(routing_enabled=True, cloud_allowed=True)
    local, cloud = FakeBackend("local", local_fail), FakeBackend("cloud", cloud_fail)
    classifier = classifier if classifier is not None else FakeClassifier()
    router = Router(settings, local.backend, cloud.backend, classifier, RegexScrubber(), DecisionLogger(log_path))
    return router, local, cloud, classifier
