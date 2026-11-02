from typing import Any

import pytest

from model_router.config import Settings
from model_router.schemas import RouteSignals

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
