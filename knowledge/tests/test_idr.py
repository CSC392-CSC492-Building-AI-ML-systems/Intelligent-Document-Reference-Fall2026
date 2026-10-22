"""Tests for the document index (KAN-86). They use HashEmbedder, so no model download is needed."""
import asyncio
import os
import time

import pytest

from idr import extract as extract_mod
from idr.chunk import MAX_CHARS, OVERLAP_CHARS, chunk, sections
from idr.indexer import DocumentIndex
from idr.server import build_server
from idr.watch import DEBOUNCE_S, Watcher
from search.embed import HashEmbedder
from search.index import Index
from search.records import Record


@pytest.fixture
def docs(tmp_path):
    root = tmp_path / "docs"
    (root / "guides").mkdir(parents=True)
    (root / "guides" / "nginx.md").write_text(
        "# Nginx setup\n\nInstall nginx with apt.\n\n## TLS\n\nPut the certificate in /etc/ssl/certs and reload.\n",
        encoding="utf-8")
    (root / "rates.csv").write_text("region,rate\nnorth,4.20\nsouth,3.10\n", encoding="utf-8")
    (root / ".env").write_text("API_TOKEN=do-not-index-me\n", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "junk.js").write_text("module.exports = 'certificate';\n", encoding="utf-8")
    (root / "blob.bin").write_bytes(b"\x00\x01\x02 certificate")
    return root


@pytest.fixture
def doc_index(tmp_path):
    return DocumentIndex(str(tmp_path / "idr.db"), HashEmbedder())


def paths(hits):
    return [h.metadata["path"].rsplit("/", 1)[-1] for h in hits]


def found(doc_index, query, k=10):
    """File names in the results. Vector search always returns its nearest chunks, so tests check rank and absence."""
    return paths(doc_index.search_documents(query, k=k))


def test_sections_split_at_headings():
    assert [h for h, _ in sections("intro\n# A\none\n## B\ntwo\n")] == [None, "A", "B"]


def test_long_text_is_chunked_with_overlap():
    para = "word " * 100
    chunks = chunk("# Big\n\n" + "\n\n".join([para.strip()] * 10))
    assert len(chunks) > 1 and all(c.heading == "Big" for c in chunks)
    assert all(len(c.text) <= MAX_CHARS + OVERLAP_CHARS + 2 for c in chunks)
    assert chunks[1].text.startswith(chunks[0].text[-OVERLAP_CHARS:])


def test_scan_indexes_text_and_skips_excluded_and_binary(docs, doc_index):
    outcomes = doc_index.scan(docs)
    assert outcomes["indexed"] == 2 and outcomes["unsupported"] == 1  # nginx.md + rates.csv; blob.bin
    assert found(doc_index, "certificate")[0] == "nginx.md"
    everything = found(doc_index, "do-not-index-me API_TOKEN certificate module exports", k=50)
    assert set(everything) == {"nginx.md", "rates.csv"}  # no .env, node_modules or blob.bin


def test_hits_carry_path_heading_and_citation(docs, doc_index):
    doc_index.scan(docs)
    hit = doc_index.search_documents("TLS certificate reload", k=1)[0]
    assert hit.metadata["heading"] == "TLS"
    assert hit.citation.endswith("guides/nginx.md › TLS")
    assert hit.excerpt


def test_unchanged_files_are_skipped_and_changes_reindexed(docs, doc_index):
    doc_index.scan(docs)
    assert doc_index.scan(docs)["indexed"] == 0
    rates = docs / "rates.csv"
    rates.write_text("region,rate\nnorth,9.99\n", encoding="utf-8")
    os.utime(rates, (time.time() + 5, time.time() + 5))
    assert doc_index.index_file(rates) == "indexed"
    assert found(doc_index, "9.99")[0] == "rates.csv"
    assert "south" not in doc_index.get_document(str(rates))


def test_deleted_files_leave_the_index(docs, doc_index):
    doc_index.scan(docs)
    (docs / "rates.csv").unlink()
    assert doc_index.scan(docs)["removed"] == 1
    assert "rates.csv" not in found(doc_index, "north rate", k=50)


def test_filters_by_path_prefix_and_file_type(docs, doc_index):
    doc_index.scan(docs)
    assert set(paths(doc_index.search_documents("rate nginx", k=10, file_type="csv"))) == {"rates.csv"}
    assert set(paths(doc_index.search_documents("rate nginx", k=10, path_prefix=str(docs / "guides")))) == {"nginx.md"}


def test_get_document_only_reads_indexed_files(docs, doc_index):
    doc_index.scan(docs)
    assert "Install nginx" in doc_index.get_document(str(docs / "guides" / "nginx.md"))
    assert doc_index.get_document(str(docs / ".env")) is None


def test_hybrid_search_fuses_keyword_and_vector_results():
    index = Index(embedder=HashEmbedder())
    index.add([Record(id="a", source="document", text="reload nginx", metadata={}),
               Record(id="b", source="document", text="postgres database", metadata={})])
    hits = index.search("reload nginx", k=2)
    assert [h.record_id for h in hits] == ["a", "b"]
    assert hits[0].score == pytest.approx(2 / 61)  # rank 1 in both lists: 1/(60+1) twice
    assert hits[1].score == pytest.approx(1 / 62)  # vector list only, rank 2


def test_index_refuses_a_different_embedder(tmp_path):
    db = str(tmp_path / "x.db")
    Index(db, HashEmbedder(64))
    with pytest.raises(ValueError):
        Index(db, HashEmbedder(32))


def test_docling_formats_are_skipped_without_docling(tmp_path, monkeypatch):
    monkeypatch.setattr(extract_mod, "_converter", lambda: None)
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.4 not really")
    assert extract_mod.extract(pdf) is None


def test_watcher_indexes_new_files_after_debounce(docs, doc_index):
    watcher = Watcher(doc_index, [docs])
    watcher.start()
    try:
        (docs / "new.md").write_text("# Postgres\n\nUse scram-sha-256 in pg_hba.conf.\n", encoding="utf-8")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and "new.md" not in found(doc_index, "scram pg_hba"):
            time.sleep(0.2)
            watcher.process_due()
        assert found(doc_index, "scram pg_hba")[0] == "new.md"
        (docs / "new.md").unlink()
        time.sleep(DEBOUNCE_S + 0.5)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and "new.md" in found(doc_index, "scram pg_hba"):
            time.sleep(0.2)
            watcher.process_due()
        assert "new.md" not in found(doc_index, "scram pg_hba")
    finally:
        watcher.stop()


def test_mcp_server_answers_search_documents(docs, doc_index):
    from mcp import Client

    doc_index.scan(docs)
    server = build_server(doc_index)

    async def call():
        async with Client(server) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            result = await client.call_tool("search_documents", {"query": "TLS certificate", "k": 3})
            return tools, result

    tools, result = asyncio.run(call())
    assert {"search_documents", "get_document"} <= set(tools)
    assert tools["search_documents"].annotations.read_only_hint
    assert not result.is_error
    hits = result.structured_content["result"]
    assert hits[0]["citation"].endswith("nginx.md › TLS") and hits[0]["excerpt"]
