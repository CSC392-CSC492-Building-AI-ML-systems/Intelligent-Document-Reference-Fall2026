"""Acceptance tests for the AutoDocs MCP tools (KAN-18), run on the mock sessions.

The tools don't exist yet. Each test is marked with the story that builds it
and is expected to fail until then; remove the mark when the story lands.
The interface they pin down:

    tools = SessionTools(load_sessions())
    tools.search_events(query, k=10, session_id=None, tags=None) -> list[Hit]
    tools.how_did_i_fix(error, command=None) -> Fix | None
        # Fix.mistake: Hit, Fix.steps: list[Hit], Fix.success: Hit
    tools.get_file_history(path) -> list[Hit]               # newest first
    tools.generate_runbook(goal, complete) -> Runbook        # Runbook.sources: record ids
        # complete(prompt) -> text is the LLM call, so tests can pass a fake

No tool may return an event with a secret tag (search.records.SECRET_TAGS).
"""
from functools import cache

import pytest

from sessions.mock import load_answer_key, load_sessions

KEY = load_answer_key()
KAN_90 = pytest.mark.xfail(reason="search_events and how_did_i_fix land in KAN-90", strict=True)
KAN_91 = pytest.mark.xfail(reason="get_file_history lands in KAN-91", strict=True)
KAN_92 = pytest.mark.xfail(reason="generate_runbook lands in KAN-92", strict=True)


@cache
def tools():
    from sessions.tools import SessionTools
    return SessionTools(load_sessions())


@KAN_90
@pytest.mark.parametrize("case", KEY["search_events"], ids=lambda c: c["query"])
def test_search_events_finds_the_event(case):
    hits = tools().search_events(case["query"], k=3)
    assert case["top3_includes"] in [h.record_id for h in hits]
    assert all(h.citation and h.excerpt for h in hits)


@KAN_90
def test_search_events_filters_by_session_and_tag():
    hits = tools().search_events("restart nginx", session_id="s_2026-09-14_nginx")
    assert hits and all(h.metadata["session_id"] == "s_2026-09-14_nginx" for h in hits)
    hits = tools().search_events("error", tags=["mistake"])
    assert hits and all("mistake" in h.metadata["tags"] for h in hits)


@KAN_90
@pytest.mark.parametrize("case", KEY["how_did_i_fix"], ids=lambda c: c["mistake"])
def test_how_did_i_fix_returns_the_fix(case):
    fix = tools().how_did_i_fix(case["error"], command=case.get("command"))
    assert fix is not None
    assert fix.mistake.record_id == case["mistake"]
    assert [h.record_id for h in fix.steps] == case["steps"]
    assert fix.success.record_id == case["success"]


@KAN_90
@pytest.mark.parametrize("error", KEY["how_did_i_fix_none"])
def test_how_did_i_fix_returns_none_when_never_fixed(error):
    assert tools().how_did_i_fix(error) is None


@KAN_90
def test_search_never_returns_the_secret_event():
    secret = KEY["secret"]
    hits = tools().search_events("ALTER ROLE app PASSWORD", k=50)
    assert secret["event"] not in [h.record_id for h in hits]
    assert all(secret["text"] not in h.excerpt for h in hits)


@KAN_91
@pytest.mark.parametrize("case", KEY["get_file_history"], ids=lambda c: c["path"])
def test_get_file_history_is_newest_first(case):
    assert [h.record_id for h in tools().get_file_history(case["path"])] == case["ids"]


@KAN_92
@pytest.mark.parametrize("case", KEY["generate_runbook"], ids=lambda c: c["goal"])
def test_generate_runbook_uses_only_clean_events(case):
    prompts = []

    def fake_llm(prompt):
        prompts.append(prompt)
        return "1. a step"

    runbook = tools().generate_runbook(case["goal"], complete=fake_llm)
    assert runbook.sources == case["sources"]
    assert prompts and KEY["secret"]["text"] not in prompts[0]
