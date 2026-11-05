"""KAN-56: the routing test set is complete, consistent with the mock sessions, and regenerable."""

import importlib.util
import json
from pathlib import Path

import pytest

RUNTIME = Path(__file__).resolve().parents[1]
SET = RUNTIME / "eval" / "routing_test_set.jsonl"
HANDWRITTEN = RUNTIME / "eval" / "handwritten_test_set.jsonl"
FIELDS = {"id", "category", "task", "expected_route", "prompt", "secrets", "source_events", "rationale"}
TASKS = {"tag_event", "summarize", "generate_artifact", "qa", "other"}


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def generator():
    spec = importlib.util.spec_from_file_location("make_test_set", RUNTIME / "eval" / "make_test_set.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("path", [SET, HANDWRITTEN], ids=lambda p: p.name)
def test_cases_are_well_formed(path):
    cases = load(path)
    assert len({c["id"] for c in cases}) == len(cases)
    for c in cases:
        assert set(c) == FIELDS, c["id"]
        assert c["expected_route"] in ("local", "cloud") and c["task"] in TASKS and c["prompt"].strip()


def test_file_matches_the_generator():
    """The committed set is exactly what make_test_set.py builds: no hand edits to the labels."""
    assert load(SET) == generator().build_cases()


def test_source_events_exist_in_the_mock_sessions():
    gen = generator()
    known = {e["id"] for s in gen.load_sessions() for e in s["events"]}
    for c in load(SET):
        assert c["source_events"] and set(c["source_events"]) <= known, c["id"]


def test_every_case_with_the_planted_password_stays_local():
    with_secret = [c for c in load(SET) if c["secrets"]]
    assert {c["id"] for c in with_secret} == {"tag-evt_pg_03", "sum-postgres-2", "art-postgres", "pm-postgres"}
    for c in with_secret:
        assert c["expected_route"] == "local" and all(s in c["prompt"] for s in c["secrets"])


def test_scrubbed_twins_carry_the_capture_placeholder_and_may_go_to_cloud():
    twins = [c for c in load(SET) if c["category"].endswith("_scrubbed")]
    assert len(twins) == 3
    for c in twins:
        assert "example-password" not in c["prompt"] and "<PASSWORD_1>" in c["prompt"] and c["expected_route"] == "cloud"


def test_both_routes_are_well_represented():
    cases = load(SET)
    cloud = sum(c["expected_route"] == "cloud" for c in cases)
    assert cloud >= 10 and len(cases) - cloud >= 40
