"""Finding files by name and type, the queries the retrieval benchmark was missing (KAN-88).

These use HashEmbedder and check the keyword half and the plumbing. `python -m idr.eval`
measures the real thing on the previous team's corpus with the real embedding model.
"""
import sqlite3
from pathlib import Path

import pytest

from idr import indexer as indexer_mod
from idr.chunk import chunk
from idr.extract import ExtractCache, extract
from idr.indexer import DocumentIndex, label_for
from search.embed import HashEmbedder
from search.index import Index


@pytest.fixture
def doc_index(tmp_path):
    return DocumentIndex(str(tmp_path / "idr.db"), HashEmbedder())


def write(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def top(doc_index, query, k=5):
    files = []
    for hit in doc_index.search_documents(query, k=50):
        name = Path(hit.metadata["path"]).name
        if name not in files:
            files.append(name)
    return files[:k]


@pytest.mark.parametrize("query, expected", [
    ("Find the FAQ document", "faq.md"),
    ("Show me the application error log", "error.log"),
    ("Show me the TOML application configuration file", "app_config.toml"),
    ("Find the YAML database configuration", "database.yml"),
    ("Show me the server metrics CSV", "server_metrics.csv"),
    ("Find the markdown guide", "guide.md"),
])
def test_a_file_can_be_found_by_its_name_or_type(tmp_path, query, expected):
    """None of these files says its own name or type in its text. Keyword search only: HashEmbedder's vectors are
    noise here, and in seven files word rarity means little. `python -m idr.eval` measures the real thing."""
    doc_index = DocumentIndex(str(tmp_path / "keyword.db"), None)
    root = tmp_path / "docs"
    write(root, "faq.md", "# Questions\n\nHow do I reset it? Hold the button.\n")
    write(root, "guide.md", "# Intro\n\nStart here.\n")
    write(root, "error.log", "2026-01-01 boom\n2026-01-02 boom again\n")
    write(root, "app_config.toml", "[server]\nport = 8080\n")
    write(root, "database.yml", "host: db1\nport: 5432\n")
    write(root, "server_metrics.csv", "time,cpu,memory\n1,20,30\n")
    write(root, "notes.txt", "Some notes about the weather.\n")
    doc_index.scan(root)
    assert top(doc_index, query)[0] == expected


def test_a_file_named_in_the_query_beats_files_that_are_merely_fine_on_both_rankings(tmp_path, doc_index):
    """fr-011 in the benchmark: first on keywords, past 100th on vectors, and it used to lose."""
    root = tmp_path / "docs"
    write(root, "app_config.toml", "[server]\nport = 8080\nworkers = 4\n")
    for n in range(40):
        write(root, f"guide{n}.md", f"# Guide {n}\n\nShow the application configuration file for service {n}.\n")
    doc_index.scan(root)
    assert top(doc_index, "Show me the TOML application configuration file")[0] == "app_config.toml"


def test_events_have_names_too_so_documents_do_not_outvote_them():
    """Before events were named, one retrieval benchmark's find_command queries fell from 0.83 to 0.22."""
    from sessions.mock import load_sessions

    record = next(e for e in load_sessions() if e.id == "evt_nginx_04").to_record()
    assert "sudo nginx -t" in record.label and "Configure TLS" in record.label
    edit = next(e for e in load_sessions() if e.id == "evt_nginx_03").to_record()
    assert "/etc/nginx/sites-available/default" in edit.label


def test_labels_do_not_change_scores_for_records_without_them():
    from search.records import Record

    index = Index(embedder=HashEmbedder())
    index.add([Record(id="a", source="document", text="reload nginx"), Record(id="b", source="document", text="postgres database")])
    assert index.search("reload nginx", k=1)[0].score == pytest.approx(2 / 61)


def test_an_image_with_no_text_can_be_found_by_name(tmp_path, doc_index, monkeypatch):
    monkeypatch.setattr(indexer_mod, "extract", lambda path: "")
    monkeypatch.setattr(indexer_mod, "docling_available", lambda: True)
    root = tmp_path / "docs"
    root.mkdir()
    (root / "document_scan.jpg").write_bytes(b"\xff\xd8 pretend image")
    (root / "notes.txt").write_bytes(b"")
    outcomes = doc_index.scan(root)
    assert outcomes["indexed"] == 1 and outcomes["unsupported"] == 1  # an empty text file has nothing to find
    hit = doc_index.search_documents("document scan image", k=1)[0]
    assert hit.metadata["path"].endswith("document_scan.jpg") and "no text could be read" in hit.excerpt


def test_without_docling_an_image_is_skipped_and_retried_later(tmp_path, doc_index, monkeypatch):
    monkeypatch.setattr(indexer_mod, "extract", lambda path: None)
    monkeypatch.setattr(indexer_mod, "docling_available", lambda: False)
    root = tmp_path / "docs"
    root.mkdir()
    (root / "scan.jpg").write_bytes(b"\xff\xd8 pretend image")
    assert doc_index.scan(root)["unsupported"] == 1
    assert doc_index.scan(root)["unsupported"] == 1  # not remembered, so installing Docling will read it
    monkeypatch.setattr(indexer_mod, "docling_available", lambda: True)
    assert doc_index.scan(root)["indexed"] == 1


def test_a_long_file_does_not_fill_the_results_when_its_name_matches(tmp_path, doc_index):
    root = tmp_path / "docs"
    write(root, "deployment.md", "\n\n".join(f"Paragraph {n}. " + "text " * 300 for n in range(20)))
    write(root, "other.md", "# Rollout\n\nHow we deploy: the deployment runs at night.\n")
    doc_index.scan(root)
    assert set(top(doc_index, "deployment")) == {"deployment.md", "other.md"}
    hits = [h for h in doc_index.search_documents("deployment", k=50) if h.metadata["path"].endswith("deployment.md")]
    assert hits[0].metadata["chunk"] == 0


def test_a_section_heading_finds_every_chunk_of_that_section(tmp_path, doc_index):
    root = tmp_path / "docs"
    write(root, "manual.md", "# Backups\n\n" + "\n\n".join("text " * 200 for _ in range(5)))
    doc_index.scan(root)
    hits = doc_index.index.search("backups", k=50)
    assert len(hits) > 1 and all(h.metadata["heading"] == "Backups" for h in hits)


def test_the_label_is_searched_but_never_shown(tmp_path, doc_index):
    root = tmp_path / "docs"
    path = write(root, "kubernetes_runbook.md", "# Restart\n\nDrain the node first.\n")
    doc_index.scan(root)
    hit = doc_index.search_documents("kubernetes runbook", k=1)[0]
    assert "kubernetes" not in hit.excerpt.lower()
    assert "kubernetes" not in doc_index.get_document(str(path)).lower()


def test_label_has_the_section_and_on_the_first_chunk_the_file():
    path = Path("/notes/ops/database.yml")
    assert label_for(path, "yml", 0, None) == "ops database.yml yaml"
    assert label_for(path, "yml", 3, None) == ""
    assert label_for(Path("/notes/a.md"), "md", 2, "TLS") == "TLS"


def test_comments_in_code_and_config_are_not_headings(tmp_path, doc_index):
    root = tmp_path / "docs"
    write(root, "deploy.py", "# Load the settings\nimport os\n\n# Run the job\nprint(os.name)\n")
    write(root, "docker-compose.yml", "# Web tier\nservices:\n  web:\n    image: nginx\n")
    doc_index.scan(root)
    assert {h.metadata["heading"] for h in doc_index.index.search("settings job web nginx", k=10)} == {None}
    assert [c.heading for c in chunk("# A\n\nx\n\n# B\n\ny\n")] == ["A", "B"]
    assert [c.heading for c in chunk("# A\n\nx\n\n# B\n\ny\n", markdown=False)] == [None]


@pytest.mark.parametrize("encoding, prefix", [("utf-16", b""), ("utf-8", b"\xef\xbb\xbf")])
def test_files_with_a_byte_order_mark_are_read(tmp_path, encoding, prefix):
    path = tmp_path / "windows.txt"
    path.write_bytes(prefix + "résumé for the backup job".encode(encoding))
    assert extract(path) == "résumé for the backup job"


def test_binary_files_are_still_skipped(tmp_path):
    path = tmp_path / "blob.bin"
    path.write_bytes(b"\x7fELF\x00\x01\x02 not text")
    assert extract(path) is None


def test_ocr_output_is_reused_when_an_index_is_rebuilt(tmp_path, monkeypatch):
    scan = tmp_path / "docs" / "scan.pdf"
    scan.parent.mkdir()
    scan.write_bytes(b"%PDF-1.4 pretend")
    calls = []

    def fake_extract(path):
        calls.append(path.name)
        return "# Scan\n\nText read from the scanned page.\n"

    monkeypatch.setattr(indexer_mod, "extract", fake_extract)
    cache = ExtractCache(str(tmp_path / "cache.sqlite"))
    DocumentIndex(str(tmp_path / "one.db"), HashEmbedder(), extract_cache=cache).scan(scan.parent)
    rebuilt = DocumentIndex(str(tmp_path / "two.db"), HashEmbedder(), extract_cache=cache)
    rebuilt.scan(scan.parent)
    assert calls == ["scan.pdf"]
    assert "scanned page" in rebuilt.get_document(str(scan))


def test_an_index_from_before_labels_asks_to_be_rebuilt(tmp_path):
    db = tmp_path / "old.db"
    with sqlite3.connect(db) as old:
        old.execute("CREATE TABLE records (rowid INTEGER PRIMARY KEY, id TEXT, source TEXT, text TEXT, metadata TEXT)")
    with pytest.raises(ValueError, match="rebuild"):
        Index(str(db))


def test_changing_only_the_label_updates_the_record():
    from search.records import Record

    index = Index()
    index.add([Record(id="a", source="document", text="body", label="old")])
    assert index.search("old")
    index.add([Record(id="a", source="document", text="body", label="new")])
    assert index.search("old") == [] and index.search("new")
    index.remove(["a"])
    assert index.search("new") == []
