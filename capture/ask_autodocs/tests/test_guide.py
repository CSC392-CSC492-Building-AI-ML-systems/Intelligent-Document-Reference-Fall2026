"""project_guide: every command is still in the doc it cites, and plain questions reach the right task."""

from __future__ import annotations

import asyncio

import pytest

from capture.ask_autodocs import docs, guide
from capture.ask_autodocs.checks import ROOT, CheckError


@pytest.mark.parametrize("doc,command", guide.commands())
def test_every_command_is_still_in_its_doc(doc, command):
    """The guide cannot drift: change the README, and this fails until the guide matches it."""
    text = guide.normalise((ROOT / doc).read_text(encoding="utf-8"))
    assert guide.normalise(command) in text, f"{command!r} is no longer in {doc}"


def test_every_cited_doc_is_readable_by_read_doc():
    readable = set(docs.doc_paths())
    cited = {s["doc"] for t in guide.TASKS for s in t["steps"] if "doc" in s} | {p for t in guide.TASKS for p in t["read_more"]}
    assert cited <= readable, cited - readable


def test_no_task_gives_the_overview_and_the_menu():
    r = guide.project_guide()
    assert "dashboard" in r["overview"] and len(r["tasks"]) == len(guide.TASKS)
    assert {"install", "dashboard", "record_live", "generate", "search_past", "connect_claude"} <= {t["id"] for t in r["tasks"]}


@pytest.mark.parametrize("question,task", [
    ("how do I install it", "install"),
    ("open the dashboard", "dashboard"),
    ("start the web ui", "dashboard"),
    ("how do I record my terminal", "record_live"),
    ("import an asciinema cast file", "import_cast"),
    ("make a dockerfile from a session", "generate"),
    ("write a post-mortem", "generate"),
    ("how did I fix this error before", "search_past"),
    ("connect claude desktop over mcp", "connect_claude"),
    ("run it with docker compose", "run_stack"),
    ("will my wifi password be hidden", "check_scrubbing"),
    ("correct a wrong tag", "review_tags"),
    ("run the tests before a pull request", "test_and_contribute"),
    ("generate", "generate"),  # a task id works as is
])
def test_plain_questions_reach_the_right_task(question, task):
    r = guide.project_guide(question)
    assert r["matched"] == task
    assert r["steps"] and all("do" in s for s in r["steps"])


def test_nothing_matching_says_so_and_offers_the_menu():
    r = guide.project_guide("bake a sourdough loaf")
    assert r["matched"] is None and r["tasks"]
    with pytest.raises(CheckError):
        guide.project_guide("the of and")


def test_a_how_to_search_points_at_the_guide_and_not_the_paper():
    for q, want in [("how do I record a terminal session", "record_live"), ("start the dashboard", "dashboard"),
                    ("generate a dockerfile from a session", "generate")]:
        assert guide.match(q)["id"] == want, q
        paths = [h["path"] for h in docs.search_docs(q, k=3)["hits"]]
        assert not paths[0].startswith(("docs/paper/", "docs/presentation/")), (q, paths)
        assert len(paths) - len(set(paths)) <= 1, paths  # at most two sections of one file
    assert guide.match("planted secret recall numbers") is None


def test_guide_and_prompt_over_mcp(tmp_path):
    pytest.importorskip("mcp")
    from mcp import Client

    from capture.ask_autodocs.server import Audit, RateLimiter, build_server

    server = build_server(RateLimiter(), Audit(tmp_path / "audit.log"))

    async def call():
        async with Client(server) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            prompts = {p.name for p in (await client.list_prompts()).prompts}
            menu = await client.call_tool("project_guide", {})
            dash = await client.call_tool("project_guide", {"task": "open the dashboard"})
            prompt = await client.get_prompt("how_do_i", {"task": "open the dashboard"})
            found = await client.call_tool("search_docs", {"query": "how do I start the dashboard"})
            return tools, prompts, menu, dash, prompt, found

    tools, prompts, menu, dash, prompt, found = asyncio.run(call())
    assert found.structured_content["guide"]["id"] == "dashboard"
    assert "project_guide" in tools and "how_do_i" in prompts
    assert menu.structured_content["overview"]
    assert dash.structured_content["matched"] == "dashboard"
    assert "python -m web.dashboard" in dash.structured_content["steps"][0]["run"]
    assert "project_guide" in prompt.messages[0].content.text
