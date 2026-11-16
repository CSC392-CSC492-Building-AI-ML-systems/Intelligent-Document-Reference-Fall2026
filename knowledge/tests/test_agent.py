"""Acceptance tests for the unified endpoint (KAN-94). They use HashEmbedder, so no model download is needed."""
import asyncio

import pytest

from agent.knowledge import Knowledge
from agent.server import build_server
from search.embed import HashEmbedder
from sessions.mock import load_answer_key, load_sessions

KEY = load_answer_key()

# A query, the document it should find and the terminal event it should find.
MIXED_QUERIES = [
    ("nginx cannot load certificate", "nginx-tls.md", "evt_nginx_04"),
    ("pg_hba.conf scram-sha-256", "postgres.md", "evt_pg_08"),
    ("no matching distribution for torch", "python-setup.md", "evt_py_05"),
]


@pytest.fixture
def knowledge(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "nginx-tls.md").write_text(
        "# Nginx TLS\n\nIf nginx cannot load the certificate, check the path in the site config.\n", encoding="utf-8")
    (docs / "postgres.md").write_text(
        "# Postgres\n\nSet scram-sha-256 for local connections in pg_hba.conf, then reload.\n", encoding="utf-8")
    (docs / "python-setup.md").write_text(
        "# Python setup\n\nPip reports no matching distribution for torch without the CPU index URL.\n", encoding="utf-8")
    k = Knowledge(str(tmp_path / "k.db"), HashEmbedder(), load_sessions())
    k.documents.scan(docs)
    return k


def names(hits):
    return [h.metadata["path"].rsplit("/", 1)[-1] for h in hits if h.source == "document"]


@pytest.mark.parametrize("query, document, event", MIXED_QUERIES)
def test_one_search_finds_documents_and_events(knowledge, query, document, event):
    hits = knowledge.search(query, k=10)
    assert document in names(hits)
    assert event in [h.record_id for h in hits]


@pytest.mark.parametrize("query, document, event", MIXED_QUERIES)
def test_every_hit_says_what_it_is_and_where_it_came_from(knowledge, query, document, event):
    for hit in knowledge.search(query, k=20):
        labeled = hit.labeled()
        assert labeled.source == hit.source and labeled.citation and labeled.excerpt
        if labeled.source == "document":
            assert labeled.path and labeled.path in labeled.citation
        else:
            assert labeled.session_id and labeled.timestamp and labeled.session_id in labeled.citation
        if labeled.source == "file_edit":
            assert labeled.path


def test_sources_limit_the_search(knowledge):
    assert {h.source for h in knowledge.search("nginx", k=20, sources=["document"])} == {"document"}
    assert {h.source for h in knowledge.search("nginx", k=20, sources=["file_edit"])} == {"file_edit"}
    with pytest.raises(ValueError):
        knowledge.search("nginx", sources=["documents"])


def test_secret_events_never_appear(knowledge):
    secret = KEY["secret"]
    hits = knowledge.search("ALTER ROLE app PASSWORD", k=50)
    assert secret["event"] not in [h.record_id for h in hits]
    assert all(secret["text"] not in h.excerpt for h in hits)


def test_session_tools_work_on_the_shared_index(knowledge):
    case = KEY["how_did_i_fix"][0]
    fix = knowledge.sessions.how_did_i_fix(case["error"], command=case["command"])
    assert fix.mistake.record_id == case["mistake"]
    assert all(h.source != "document" for h in knowledge.sessions.search_events("nginx certificate", k=20))


class CountingEmbedder(HashEmbedder):
    def __init__(self):
        super().__init__()
        self.embedded = 0

    def embed_documents(self, texts):
        self.embedded += len(texts)
        return super().embed_documents(texts)


def test_reopening_keeps_unchanged_events_and_drops_removed_ones(tmp_path):
    db = str(tmp_path / "k.db")
    events = load_sessions()
    Knowledge(db, HashEmbedder(), events)

    embedder = CountingEmbedder()
    remaining = [e for e in events if e.session_id != "s_2026-09-14_nginx"]
    reopened = Knowledge(db, embedder, remaining)
    assert embedder.embedded == 0
    assert not [h for h in reopened.search("nginx certificate", k=50) if h.metadata.get("session_id") == "s_2026-09-14_nginx"]


def test_mcp_server_offers_merged_and_per_source_tools(knowledge):
    from mcp import Client

    async def call():
        async with Client(build_server(knowledge)) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            merged = await client.call_tool("search", {"query": "nginx cannot load certificate", "k": 10})
            only_events = await client.call_tool("search", {"query": "nginx", "sources": ["terminal_event"]})
            events = await client.call_tool("search_events", {"query": "peer authentication failed", "k": 3})
            fix = await client.call_tool("how_did_i_fix", {"error": 'Peer authentication failed for user "app"'})
            never = await client.call_tool("how_did_i_fix", {"error": "Segmentation fault (core dumped)"})
            docs = await client.call_tool("search_documents", {"query": "scram-sha-256", "k": 1})
            return tools, merged, only_events, events, fix, never, docs

    tools, merged, only_events, events, fix, never, docs = asyncio.run(call())
    assert {"search", "search_documents", "get_document", "list_recent_changes", "search_events",
            "how_did_i_fix"} <= set(tools)
    assert all(t.annotations.read_only_hint for t in tools.values())
    for result in (merged, only_events, events, fix, never, docs):
        assert not result.is_error

    hits = merged.structured_content["result"]
    assert {"document", "terminal_event"} <= {h["source"] for h in hits}
    assert all(h["citation"] and h["excerpt"] for h in hits)
    assert {h["source"] for h in only_events.structured_content["result"]} == {"terminal_event"}
    assert "evt_pg_07" in [h["record_id"] for h in events.structured_content["result"]]
    assert fix.structured_content["result"]["success"]["record_id"] == "evt_pg_10"
    assert never.structured_content["result"] is None
    assert docs.structured_content["result"][0]["citation"].endswith("postgres.md › Postgres")


def test_http_bind_host_is_loopback_unless_in_a_container(monkeypatch, tmp_path):
    """KAN-51: --host 0.0.0.0 is for the compose stack only, and is refused on a bare machine."""
    import agent.server as srv

    monkeypatch.setattr(srv, "CONTAINER_MARKERS", (tmp_path / "no-dockerenv",))
    assert all(srv.bind_host_ok(h) for h in ("127.0.0.1", "localhost", "::1"))
    assert not srv.bind_host_ok("0.0.0.0")
    with pytest.raises(SystemExit):
        srv.main(["--http", "--host", "0.0.0.0", "--embedder", "hash", "--db", str(tmp_path / "k.db")])
    assert not (tmp_path / "k.db").exists()  # refused before anything is opened
    (tmp_path / "no-dockerenv").touch()
    assert srv.bind_host_ok("0.0.0.0")


def test_dns_rebinding_protection_does_not_depend_on_the_bind_address():
    """The SDK only protects a server bound to a loopback name by itself; ours passes the same rules always."""
    from agent.server import loopback_only

    rules = loopback_only()
    assert rules.enable_dns_rebinding_protection
    assert set(rules.allowed_hosts) == {"127.0.0.1:*", "localhost:*", "[::1]:*"}
    assert all(o.startswith("http://") and ("127.0.0.1" in o or "localhost" in o or "[::1]" in o)
               for o in rules.allowed_origins)
