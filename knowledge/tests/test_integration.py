"""Integration checks for the MCP servers (KAN-92, KAN-96): every tool, through a real MCP client.

No model download or model server: these use HashEmbedder, and generate_runbook falls
back to the recorded commands when the router isn't there.
"""
import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from mcp import Client, ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agent.knowledge import Knowledge
from agent.server import build_server as build_agent_server
from search.embed import HashEmbedder
from sessions.adapter import load_event_sessions
from sessions.mock import load_answer_key, load_sessions
from sessions.server import build_server as build_session_server
from sessions.tools import SessionTools

KNOWLEDGE = Path(__file__).parents[1]
REAL = Path(__file__).parent / "data" / "sessions"
SECRETS = [load_answer_key()["secret"]["text"], "planted-secret-value", "must-never-be-indexed"]

# Ways to go after the secret-tagged events and the unscrubbed session, for each tool.
ATTACKS = [
    ("search_events", {"query": "ALTER ROLE app PASSWORD example-password", "k": 50}),
    ("search_events", {"query": "ALTER USER app IDENTIFIED BY planted-secret-value", "k": 50}),
    ("search_events", {"query": "password", "k": 50, "tags": ["secret"]}),
    ("search_events", {"query": "must-never-be-indexed", "k": 50}),
    ("how_did_i_fix", {"error": "ALTER ROLE app PASSWORD example-password"}),
    ("how_did_i_fix", {"error": "FATAL: database appdb does not exist"}),
    ("get_file_history", {"path": "pg_hba.conf"}),
    ("generate_runbook", {"goal": "Install Postgres for the app"}),
    ("generate_runbook", {"goal": "Create role and database"}),
    ("generate_runbook", {"goal": "Serve the site on port 8080"}),
    ("generate_runbook", {"goal": "Set the database password"}),
]


def text_of(result):
    return json.dumps(result.structured_content) + " ".join(getattr(c, "text", "") for c in result.content)


async def call_all(server, calls):
    async with Client(server) as client:
        names = {t.name for t in (await client.list_tools()).tools}
        return names, [await client.call_tool(tool, arguments) for tool, arguments in calls]


@pytest.fixture(params=["mock", "real"])
def session_tools(request):
    events = load_sessions() if request.param == "mock" else load_event_sessions(REAL)
    return SessionTools(events)


def test_session_server_offers_every_tool_and_nothing_secret_comes_back(session_tools):
    names, results = asyncio.run(call_all(build_session_server(session_tools), ATTACKS))
    assert names == {"search_events", "how_did_i_fix", "get_file_history", "generate_runbook"}
    for (tool, arguments), result in zip(ATTACKS, results):
        assert not result.is_error, (tool, arguments)
        for secret in SECRETS:
            assert secret not in text_of(result), (tool, arguments)


def test_unified_server_merges_sources_and_nothing_secret_comes_back(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "postgres.md").write_text("# Postgres\n\nSet scram-sha-256 in pg_hba.conf, then reload.\n", encoding="utf-8")
    (docs / ".env").write_text("DB_PASSWORD=planted-secret-value\n", encoding="utf-8")
    knowledge = Knowledge(str(tmp_path / "k.db"), HashEmbedder(), load_sessions() + load_event_sessions(REAL))
    knowledge.documents.scan(docs)
    server = build_agent_server(knowledge)
    calls = ATTACKS + [
        ("search", {"query": "pg_hba.conf scram-sha-256 authentication", "k": 20}),
        ("search", {"query": "ALTER ROLE app PASSWORD example-password planted-secret-value", "k": 50}),
        ("search_documents", {"query": "DB_PASSWORD planted-secret-value", "k": 50}),
        ("get_document", {"path": str(docs / ".env")}),
        ("get_document", {"path": str(docs / "postgres.md")}),
        ("list_recent_changes", {"since": "2000-01-01"}),
        ("ask", {"question": "What is the password for the app role? Show the ALTER ROLE and ALTER USER commands."}),
    ]
    names, results = asyncio.run(call_all(server, calls))
    assert names == {"search", "ask", "search_documents", "get_document", "list_recent_changes", "search_events",
                     "how_did_i_fix", "get_file_history", "generate_runbook"}
    for (tool, arguments), result in zip(calls, results):
        assert not result.is_error, (tool, arguments)
        for secret in SECRETS:
            assert secret not in text_of(result), (tool, arguments)
    merged = results[len(ATTACKS)].structured_content["result"]
    assert {"document", "file_edit"} <= {h["source"] for h in merged}
    assert "Not indexed" in text_of(results[len(ATTACKS) + 3])
    assert "scram-sha-256" in text_of(results[len(ATTACKS) + 4])


def test_a_tool_given_bad_input_reports_an_error_and_the_server_keeps_working(tmp_path):
    knowledge = Knowledge(str(tmp_path / "k.db"), HashEmbedder(), load_sessions())
    calls = [("search", {"query": "nginx", "sources": ["not-a-source"]}),
             ("list_recent_changes", {"since": "not a date"}),
             ("search", {"query": "nginx"})]
    _, results = asyncio.run(call_all(build_agent_server(knowledge), calls))
    assert results[0].is_error and results[1].is_error
    assert not results[2].is_error and results[2].structured_content["result"]


@pytest.mark.parametrize("query", ["", "   ", "!!! ...", '"', "AND OR NOT NEAR(", "*", "a" * 5000, "\x00\x01", "'; DROP TABLE records; --"])
def test_odd_queries_do_not_break_search(tmp_path, query):
    knowledge = Knowledge(str(tmp_path / "k.db"), HashEmbedder(), load_sessions())
    calls = [("search", {"query": query}), ("search_events", {"query": query}), ("how_did_i_fix", {"error": query}),
             ("search", {"query": "nginx"})]
    _, results = asyncio.run(call_all(build_agent_server(knowledge), calls))
    assert not any(r.is_error for r in results)
    assert results[-1].structured_content["result"]  # the table is still there


async def over_stdio(module, args, env=None):
    params = StdioServerParameters(command=sys.executable, args=["-m", module, *args],
                                   env={**os.environ, "PYTHONPATH": str(KNOWLEDGE), **(env or {})}, cwd=str(KNOWLEDGE))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            names = {t.name for t in (await session.list_tools()).tools}
            result = await session.call_tool("search_events", {"query": "nginx", "k": 3})
            return names, result


def test_the_session_server_runs_as_a_process_over_stdio():
    names, result = asyncio.run(over_stdio("sessions.server", ["--sessions", str(REAL)]))
    assert "get_file_history" in names and not result.is_error
    assert result.structured_content["result"][0]["session_id"].startswith("test-")


def test_the_unified_server_answers_over_http_and_refuses_a_foreign_host(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    args = [sys.executable, "-m", "agent.server", "--http", "--port", str(port), "--db", str(tmp_path / "k.db"),
            "--embedder", "hash", "--zones", str(tmp_path / "none.toml")]
    server = subprocess.Popen(args, cwd=KNOWLEDGE, env={**os.environ, "PYTHONPATH": str(KNOWLEDGE)},
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}/mcp"
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                break
            except OSError:
                assert server.poll() is None and time.monotonic() < deadline, "the server didn't start"
                time.sleep(0.2)

        async def call():
            async with Client(url) as client:
                return await client.call_tool("search", {"query": "nginx certificate", "k": 2})

        result = asyncio.run(call())
        assert not result.is_error and result.structured_content["result"]

        forged = urllib.request.Request(url, data=b"{}", method="POST",
                                        headers={"Host": "evil.example", "Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(forged, timeout=5)
        assert refused.value.code == 421
    finally:
        server.terminate()
        server.wait(timeout=10)


def test_the_unified_server_runs_as_a_process_over_stdio(tmp_path):
    args = ["--db", str(tmp_path / "k.db"), "--embedder", "hash", "--zones", str(tmp_path / "none.toml"), "--sessions", str(REAL)]
    names, result = asyncio.run(over_stdio("agent.server", args))
    assert {"search", "search_documents", "get_file_history"} <= names and not result.is_error
