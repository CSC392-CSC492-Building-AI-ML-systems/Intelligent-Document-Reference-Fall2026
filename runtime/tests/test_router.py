import json

import pytest

from conftest import FakeClassifier, make_router, make_settings, signals
from model_router.backends import BackendError
from model_router.schemas import RouteRequest

REQ = RouteRequest(messages=[{"role": "user", "content": "Write a Dockerfile for this session"}])


def test_flag_off_never_calls_classifier_or_cloud():
    router, local, cloud, clf = make_router(make_settings(routing_enabled=False, cloud_allowed=True))
    result = router.complete(REQ)
    assert result.served_by == "local" and result.decision.rule == "routing_disabled"
    assert clf.calls == [] and cloud.payloads == [] and len(local.payloads) == 1


def test_cloud_disallowed_never_calls_classifier_or_cloud():
    router, local, cloud, clf = make_router(make_settings(routing_enabled=True, cloud_allowed=False))
    router.complete(REQ)
    assert clf.calls == [] and cloud.payloads == []


def test_complex_request_goes_to_cloud_with_cloud_model():
    router, local, cloud, _ = make_router(classifier=FakeClassifier(signals(complexity=1.8)))
    result = router.complete(REQ, {"temperature": 0.2})
    assert result.served_by == "cloud" and result.model == "cloud-model"
    assert cloud.payloads[0]["model"] == "cloud-model" and cloud.payloads[0]["temperature"] == 0.2
    assert local.payloads == []


def test_simple_request_stays_local():
    router, local, cloud, _ = make_router(classifier=FakeClassifier(signals(complexity=0.1)))
    assert router.complete(REQ).served_by == "local" and cloud.payloads == []


def test_classifier_exception_routes_local():
    router, local, cloud, _ = make_router(classifier=FakeClassifier(TimeoutError("jev slow")))
    decision, sig, error = router.route(REQ)
    assert decision.rule == "classifier_unavailable" and sig is None and "TimeoutError" in error
    assert router.complete(REQ).served_by == "local" and cloud.payloads == []


def test_cloud_failure_falls_back_to_local():
    router, local, cloud, _ = make_router(classifier=FakeClassifier(signals(complexity=1.8)), cloud_fail=True)
    result = router.complete(REQ)
    assert result.decision.target == "cloud" and result.served_by == "local" and result.fallback
    assert len(cloud.payloads) == 1 and len(local.payloads) == 1


def test_local_failure_raises_and_never_uses_cloud():
    router, local, cloud, _ = make_router(classifier=FakeClassifier(signals(complexity=0.1)), local_fail=True)
    with pytest.raises(BackendError):
        router.complete(REQ)
    assert cloud.payloads == []


def test_runtime_toggle():
    router, local, cloud, clf = make_router(make_settings(routing_enabled=False, cloud_allowed=True),
                                            classifier=FakeClassifier(signals(complexity=1.8)))
    assert router.complete(REQ).served_by == "local"
    router.set_policy(routing_enabled=True)
    assert router.complete(REQ).served_by == "cloud"
    router.set_policy(routing_enabled=False)
    assert router.complete(REQ).served_by == "local" and len(clf.calls) == 1


def test_decision_log_record(tmp_path):
    path = tmp_path / "d.jsonl"
    router, *_ = make_router(classifier=FakeClassifier(signals(complexity=1.8)), log_path=path)
    router.complete(REQ)
    record = json.loads(path.read_text().splitlines()[0])
    assert record["decision"]["rule"] == "complex" and record["served_by"] == "cloud"
    assert record["signals"]["complexity"] == 1.8 and len(record["prompt_sha256"]) == 64
