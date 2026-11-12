"""Planted fake secrets must never reach the decision log, the cloud model, or a remote classifier."""

import json

from conftest import FakeClassifier, make_router, make_settings, signals
import pytest

from model_router.scrub import CaptureScrubber, RegexScrubber
from model_router.schemas import RouteRequest

SECRETS = [
    "sk_live_51HxQpL2eZvKYlo2C0123456789abcd",
    "AKIAIOSFODNN7EXAMPLE",
    "hunter2-db-password",
    "ghp_aBcDeFgHiJkLmNoPqRsTuVwXyZ012345",
    "10.20.30.40",
    "ops@customer-corp.com",
    "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC",
]
PROMPT = (
    f"export STRIPE_API_KEY={SECRETS[0]}\n"
    f"aws configure set aws_access_key_id {SECRETS[1]}\n"
    f"psql postgres://admin:{SECRETS[2]}@db.internal/app\n"
    f"git clone https://{SECRETS[3]}@github.com/acme/repo\n"
    f"ssh deploy@{SECRETS[4]}  # contact {SECRETS[5]}\n"
    f"-----BEGIN PRIVATE KEY-----\n{SECRETS[6]}\n-----END PRIVATE KEY-----\n"
    "Now write a Dockerfile that reproduces this setup."
)
REQ = RouteRequest(messages=[{"role": "user", "content": PROMPT}])


def assert_clean(text: str) -> None:
    for secret in SECRETS:
        assert secret not in text, f"leaked {secret!r}"


SCRUBBERS = pytest.mark.parametrize("scrubber", [CaptureScrubber, RegexScrubber], ids=["capture", "regex"])


@SCRUBBERS
def test_scrubber_removes_planted_secrets(scrubber):
    out = scrubber().scrub(PROMPT)
    assert_clean(out)
    assert "Dockerfile" in out and "STRIPE_API_KEY=" in out


@SCRUBBERS
def test_cloud_payload_is_scrubbed(scrubber):
    router, local, cloud, _ = make_router(classifier=FakeClassifier(signals(complexity=1.9)))
    router.scrubber = scrubber()
    router.complete(REQ)
    assert len(cloud.payloads) == 1
    assert_clean(json.dumps(cloud.payloads))


def test_local_payload_is_untouched():
    router, local, cloud, _ = make_router(make_settings(routing_enabled=False))
    router.complete(REQ)
    assert SECRETS[0] in json.dumps(local.payloads)


@SCRUBBERS
def test_remote_classifier_sees_only_scrubbed_text(scrubber):
    settings = make_settings(routing_enabled=True, cloud_allowed=True,
                             jev_base_url="https://api.typesafe.ai", jev_allow_remote=True)
    clf = FakeClassifier(signals(complexity=0.1))
    router, *_ = make_router(settings, classifier=clf)
    router.scrubber = scrubber()
    router.complete(REQ)
    assert len(clf.calls) == 1
    assert_clean(json.dumps(clf.calls))


def test_local_classifier_sees_raw_text_for_sensitivity_detection():
    clf = FakeClassifier(signals(sensitive=0.95))
    router, local, cloud, _ = make_router(classifier=clf)
    result = router.complete(REQ)
    assert SECRETS[0] in json.dumps(clf.calls)
    assert result.decision.rule == "sensitive" and cloud.payloads == []


def test_decision_log_contains_no_prompt_text(tmp_path):
    path = tmp_path / "d.jsonl"
    router, *_ = make_router(classifier=FakeClassifier(signals(complexity=1.9)), log_path=path, cloud_fail=True)
    router.complete(REQ)
    log = path.read_text()
    assert_clean(log)
    assert "Dockerfile" not in log


def test_sql_password_literals_are_scrubbed():
    """The mock Postgres session sets its password this way (evt_pg_03)."""
    scrub = RegexScrubber().scrub
    assert scrub("""psql -c "ALTER ROLE app PASSWORD 'example-password';\"""") == \
        """psql -c "ALTER ROLE app PASSWORD [REDACTED:secret];\""""
    assert "s3cret" not in scrub('CREATE USER bob WITH PASSWORD "s3cret";')
    assert "hunter2" not in scrub("CREATE USER 'u'@'%' IDENTIFIED BY 'hunter2';")
    assert scrub("ALTER ROLE app PASSWORD NULL;") == "ALTER ROLE app PASSWORD NULL;"
