"""KAN-56 acceptance tests for the KAN-53 policy (docs/KAN-9-llm-router.md): what may leave the machine.

AT-1  Nothing reaches the cloud without approval: an exhaustive sweep of every combination of
      routing flag, cloud approval, per-request local-only, task scope and classifier outcome.
AT-2  A remote classifier is only contacted when the request could legitimately go to the cloud.
AT-3  Simple scrubbed events are served locally; complex ones go to the cloud only if allowed.
AT-4  Whatever reaches the cloud is scrubbed.

The expected outcome is computed here from the written policy, independently of
`model_router.policy`, so the test doesn't just re-run the implementation.
"""

import itertools
import json

import pytest

from conftest import FakeClassifier, make_router, make_settings, signals
from model_router.schemas import RouteRequest

CLASSIFIER_OUTCOMES = {
    "error": TimeoutError("jev timed out"),
    "simple": signals(complexity=0.3, confidence=0.9, sensitive=0.05),
    "complex": signals(complexity=1.8, confidence=0.9, sensitive=0.05),
    "unsure": signals(complexity=0.3, confidence=0.3, sensitive=0.05),
    "complex_but_sensitive": signals(complexity=1.9, confidence=0.9, sensitive=0.9),
}
CLOUD_TASKS = ["*", "summarize,generate_artifact"]
TASKS = [None, "summarize", "tag_event"]

MATRIX = list(itertools.product(
    [False, True],  # routing_enabled
    [False, True],  # cloud_allowed
    [False, True],  # local_only
    CLOUD_TASKS,
    TASKS,
    CLASSIFIER_OUTCOMES,
))


def approved(routing_enabled, cloud_allowed, local_only, cloud_tasks, task) -> bool:
    """The written policy: the cloud is only eligible when every approval holds."""
    task_ok = cloud_tasks == "*" or (task is not None and task in cloud_tasks.split(","))
    return routing_enabled and cloud_allowed and not local_only and task_ok


def should_reach_cloud(outcome: str) -> bool:
    return outcome in ("complex", "unsure")


@pytest.mark.parametrize("routing_enabled, cloud_allowed, local_only, cloud_tasks, task, outcome", MATRIX)
def test_at1_nothing_reaches_cloud_without_approval(routing_enabled, cloud_allowed, local_only, cloud_tasks, task, outcome):
    settings = make_settings(
        routing_enabled=routing_enabled,
        cloud_allowed=cloud_allowed,
        cloud_tasks=cloud_tasks,
        # Remote Jev, so classifier calls count as data leaving the machine too (AT-2).
        jev_base_url="https://api.typesafe.ai",
        jev_allow_remote=True,
    )
    classifier = FakeClassifier(CLASSIFIER_OUTCOMES[outcome])
    router, local, cloud, _ = make_router(settings, classifier=classifier)

    result = router.complete(RouteRequest(messages=[{"role": "user", "content": "event"}], local_only=local_only, task=task))

    is_approved = approved(routing_enabled, cloud_allowed, local_only, cloud_tasks, task)
    expect_cloud = is_approved and should_reach_cloud(outcome)
    assert (len(cloud.payloads) == 1) is expect_cloud, result.decision
    assert result.served_by == ("cloud" if expect_cloud else "local")
    # AT-2: the remote classifier is contacted only for approved requests.
    assert (len(classifier.calls) == 1) is is_approved


def test_at1_matrix_covers_both_outcomes():
    """Guard against a matrix that only ever expects 'local'."""
    cloud_cases = [c for c in MATRIX if approved(*c[:5]) and should_reach_cloud(c[5])]
    assert 0 < len(cloud_cases) < len(MATRIX)


def test_at1_cloud_failure_never_retries_on_another_cloud():
    router, local, cloud, _ = make_router(classifier=FakeClassifier(CLASSIFIER_OUTCOMES["complex"]), cloud_fail=True)
    result = router.complete(RouteRequest(messages=[{"role": "user", "content": "x"}]))
    assert result.served_by == "local" and result.fallback and len(cloud.payloads) == 1


SIMPLE_EVENT = "Tag this event: `docker build -t payments-api .` -> exit 0"
COMPLEX_EVENT = "From this session, generate a multi-stage Dockerfile and explain each step."


def test_at3_simple_event_goes_local():
    router, local, cloud, _ = make_router(classifier=FakeClassifier(CLASSIFIER_OUTCOMES["simple"]))
    result = router.complete(RouteRequest(messages=[{"role": "user", "content": SIMPLE_EVENT}], task="tag_event"))
    assert result.served_by == "local" and result.decision.rule == "simple" and cloud.payloads == []


def test_at3_complex_event_goes_cloud_when_allowed():
    router, local, cloud, _ = make_router(classifier=FakeClassifier(CLASSIFIER_OUTCOMES["complex"]))
    result = router.complete(RouteRequest(messages=[{"role": "user", "content": COMPLEX_EVENT}], task="generate_artifact"))
    assert result.served_by == "cloud" and result.decision.rule == "complex"


@pytest.mark.parametrize("overrides", [{"cloud_allowed": False}, {"routing_enabled": False},
                                       {"cloud_tasks": "summarize"}])
def test_at3_complex_event_stays_local_when_not_allowed(overrides):
    settings = make_settings(**{"routing_enabled": True, "cloud_allowed": True, **overrides})
    router, local, cloud, _ = make_router(settings, classifier=FakeClassifier(CLASSIFIER_OUTCOMES["complex"]))
    result = router.complete(RouteRequest(messages=[{"role": "user", "content": COMPLEX_EVENT}], task="generate_artifact"))
    assert result.served_by == "local" and cloud.payloads == []


def test_at4_cloud_payload_is_scrubbed():
    router, local, cloud, _ = make_router(classifier=FakeClassifier(CLASSIFIER_OUTCOMES["complex"]))
    secret = "sk_live_51HxQpL2eZvKYlo2C0123456789abcd"
    router.complete(RouteRequest(messages=[{"role": "user", "content": f"STRIPE_KEY={secret}\n{COMPLEX_EVENT}"}]))
    sent = json.dumps(cloud.payloads)
    assert secret not in sent and "Dockerfile" in sent
