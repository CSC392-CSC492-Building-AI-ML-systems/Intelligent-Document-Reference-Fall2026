import pytest

from conftest import make_settings, signals
from model_router.policy import decide, precheck
from model_router.schemas import RouteRequest

REQ = RouteRequest(messages=[{"role": "user", "content": "hi"}])
ON = dict(routing_enabled=True, cloud_allowed=True)


def test_flag_off_routes_local_without_classification():
    d = precheck(make_settings(routing_enabled=False, cloud_allowed=True), REQ)
    assert d is not None and (d.target, d.rule) == ("local", "routing_disabled")


def test_cloud_not_permitted_routes_local():
    d = precheck(make_settings(routing_enabled=True, cloud_allowed=False), REQ)
    assert (d.target, d.rule) == ("local", "cloud_not_permitted")


def test_request_local_only_routes_local():
    d = precheck(make_settings(**ON), RouteRequest(messages=REQ.messages, local_only=True))
    assert (d.target, d.rule) == ("local", "request_local_only")


def test_precheck_passes_when_routing_possible():
    assert precheck(make_settings(**ON), REQ) is None


@pytest.mark.parametrize(
    "sig, target, rule",
    [
        (None, "local", "classifier_unavailable"),
        (signals(complexity=1.9, sensitive=0.8), "local", "sensitive"),
        (signals(complexity=0.1, confidence=0.3), "cloud", "low_confidence"),
        (signals(complexity=1.5), "cloud", "complex"),
        (signals(complexity=1.3), "cloud", "complex"),  # threshold is inclusive
        (signals(complexity=0.8), "local", "simple"),
    ],
)
def test_decision_rules(sig, target, rule):
    d = decide(make_settings(**ON), REQ, sig)
    assert (d.target, d.rule) == (target, rule)


def test_sensitive_beats_low_confidence():
    d = decide(make_settings(**ON), REQ, signals(confidence=0.1, sensitive=0.6))
    assert d.rule == "sensitive"


def test_thresholds_are_configurable():
    settings = make_settings(**ON, complexity_threshold=0.5)
    assert decide(settings, REQ, signals(complexity=0.8)).target == "cloud"


def test_flag_off_overrides_signals():
    d = decide(make_settings(routing_enabled=False, cloud_allowed=True), REQ, signals(complexity=2.0))
    assert d.target == "local"
