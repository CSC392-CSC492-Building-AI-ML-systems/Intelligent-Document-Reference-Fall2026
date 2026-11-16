"""KAN-131: the router's scrub step is capture's scrubber, with capture's recall on its planted set.

Capture's acceptance test (capture/scrubbing/tests/test_planted_secrets.py) scrubs whole recordings.
The router never sees a recording, only prompt text built from one, so here each planted
recording becomes what a prompt can hold: the terminal text the session showed. Every planted
value in that text must be gone after the router's scrub step, and every "keep" string must stay.

Passwords typed at a no-echo prompt (sudo, ssh, mysql -p) are not in the shown text, so they
can't reach a prompt from it. Capture catches those from the keystroke stream, which the router
doesn't have; that is why capture scrubs before anything is stored.
"""

import json
import sys

import pytest

from conftest import FakeClassifier, make_router, signals
from model_router.config import Settings
from model_router.router import build_router
from model_router.schemas import RouteRequest
from model_router.scrub import _REPO_ROOT, CaptureScrubber, RegexScrubber, scrub_messages

sys.path.append(str(_REPO_ROOT))
from capture.scrubbing import read_cast
from capture.scrubbing.detect import strip_controls
from capture.scrubbing.planted_set import build_cases

CASES = build_cases()


def shown_text(case) -> str:
    """The terminal output of a planted recording, as plain text."""
    rec = read_cast(case.cast)
    return strip_controls("".join(ev[2] for ev in rec.events if ev[1] == "o" and isinstance(ev[2], str)))[0]


def present(case) -> list:
    text = shown_text(case)
    return [p for p in case.planted if p.value in text]


def leaked(case, scrubbed: str) -> list[str]:
    return [p.kind for p in present(case) if p.value in scrubbed]


def test_build_router_uses_capture_scrubber():
    router = build_router(Settings(scrub_extra_terms="Acme Corp, Globex"))
    assert isinstance(router.scrubber, CaptureScrubber)
    assert router.scrubber.extra_terms == ["Acme Corp", "Globex"]


@pytest.mark.parametrize("case", CASES, ids=[c.name for c in CASES])
def test_planted_set_through_router_scrub_step(case):
    """Each recording's shown text goes through scrub_messages, the router's scrub step."""
    messages = [{"role": "user", "content": shown_text(case)}]
    out = scrub_messages(CaptureScrubber(case.extra_terms), messages)[0]["content"]
    assert not leaked(case, out), f"leaked: {leaked(case, out)}"
    missing = [k for k in case.keep if k not in out]
    assert not missing, f"over-scrubbed, missing: {missing}"


def test_hard_negatives_untouched():
    case = next(c for c in CASES if c.name == "hard_negatives")
    assert CaptureScrubber().scrub(shown_text(case)) == shown_text(case)


def test_recall_matches_capture(capsys):
    """Recall over the whole set must be 100%, the same as capture's. Prints the old placeholder's
    recall for comparison."""
    total = sum(len(present(c)) for c in CASES)
    found = {
        name: sum(len(present(c)) - len(leaked(c, make(c).scrub(shown_text(c)))) for c in CASES)
        for name, make in (("capture", lambda c: CaptureScrubber(c.extra_terms)), ("regex", lambda c: RegexScrubber()))
    }
    with capsys.disabled():
        print(f"\nrouter scrub recall on capture's planted set: capture scrubber {found['capture']}/{total}, "
              f"old regex placeholder {found['regex']}/{total}")
    assert found["capture"] == total


def test_value_seen_in_one_message_is_scrubbed_in_all():
    """A password found by context in one message is also replaced where it appears bare in another."""
    messages = [
        {"role": "user", "content": "mysql -u app -pR7v!kQ2zLm9x shop"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": [{"type": "text", "text": "why does R7v!kQ2zLm9x not work?"}]},
    ]
    out = scrub_messages(CaptureScrubber(), messages)
    assert "R7v!kQ2zLm9x" not in json.dumps(out)
    first = out[0]["content"].split("-p", 1)[1].split()[0]
    assert first.startswith("<PASSWORD_") and first in out[2]["content"][0]["text"]
    assert messages[0]["content"] == "mysql -u app -pR7v!kQ2zLm9x shop", "input must not be modified"


def test_cloud_payload_has_no_planted_values():
    """End to end: the planted set sent through Router.complete never reaches the cloud backend."""
    router, _, cloud, _ = make_router(classifier=FakeClassifier(signals(complexity=1.9)))
    router.scrubber = CaptureScrubber()
    for case in CASES:
        if case.extra_terms:
            continue  # names to hide come from settings; covered by the scrub-step test above
        router.complete(RouteRequest(messages=[{"role": "user", "content": shown_text(case)}]))
    sent = json.dumps(cloud.payloads)
    assert len(cloud.payloads) == sum(1 for c in CASES if not c.extra_terms)
    assert not [p.kind for c in CASES if not c.extra_terms for p in present(c) if p.value in sent]


def test_sql_password_literals_get_capture_placeholders():
    """Capture's detector doesn't find these yet; the router adds them so it loses nothing the
    old placeholder caught (the mock Postgres session sets its password this way, evt_pg_03)."""
    scrub = CaptureScrubber().scrub
    assert scrub("""psql -c "ALTER ROLE app PASSWORD 'example-password';\"""") == \
        """psql -c "ALTER ROLE app PASSWORD '<PASSWORD_1>';\""""
    assert "s3cret" not in scrub('CREATE USER bob WITH PASSWORD "s3cret";')
    assert "hunter2" not in scrub("CREATE USER 'u'@'%' IDENTIFIED BY 'hunter2';")
    assert scrub("ALTER ROLE app PASSWORD NULL;") == "ALTER ROLE app PASSWORD NULL;"
    already = "ALTER ROLE app PASSWORD '<PASSWORD_1>';"
    assert scrub(already) == already, "scrubbing must be idempotent"


def test_keyword_passwords_outside_sql_statements_are_redacted():
    """Review R6-scrub-7: capture finds PASSWORD 'x' only inside a CREATE/ALTER USER or GRANT
    statement. The router redacts it everywhere, as it did before KAN-145, but keeps short
    values and common words ("password 'reset'"). Fake values only."""
    m = "fakePw7731"
    scrub = CaptureScrubber().scrub
    for text in (
        f"gpg --batch --passphrase '{m}' -d backup.gpg",
        f"CREATE\nUSER bob PASSWORD '{m}';",
        f"UPDATE mysql.user SET authentication_string = PASSWORD '{m}' WHERE User='bob';",
        f"I set the wifi password '{m}' yesterday",
        f"ALTER ROLE bob PASSWORD E'{m}';",
        f"CREATE USER \"a;b\" PASSWORD '{m}';",
        f"-- run: IDENTIFIED BY '{m}'",
    ):
        out = scrub(text)
        assert m not in out and "<PASSWORD_1>" in out, text
        assert scrub(out) == out, text
    for text in ("grep -n \"password 'reset'\" app.log", "Forgot password 'help' link", "password 'ab'",
                 "the password 'password' is an example"):
        assert scrub(text) == text, text
