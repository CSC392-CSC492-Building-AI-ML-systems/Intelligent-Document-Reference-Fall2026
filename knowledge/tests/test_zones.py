"""Acceptance tests for zones and change tracking (KAN-87). They use HashEmbedder, so no model download is needed."""
import asyncio
import os
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
from watchdog.events import DirModifiedEvent, FileModifiedEvent

from idr import indexer as indexer_mod
from idr.indexer import KEEP_CHANGES, MAX_PREVIOUS_CHARS, DocumentIndex
from idr.server import build_server
from idr.watch import Watcher, _Pending
from idr.zones import Zones
from search.embed import HashEmbedder

LONG_AGO = "2000-01-01"


@pytest.fixture
def docs(tmp_path):
    root = tmp_path / "docs"
    (root / "guides").mkdir(parents=True)
    (root / "private").mkdir()
    (root / "guides" / "nginx.md").write_text("# Nginx\n\nReload nginx after changing the certificate.\n", encoding="utf-8")
    (root / "private" / "notes.md").write_text("# Notes\n\nThe nginx certificate renewal is late.\n", encoding="utf-8")
    (root / "shipping_rates.csv").write_text("region,rate\nnorth,4.20\nsouth,3.10\n", encoding="utf-8")
    return root


@pytest.fixture
def doc_index(tmp_path):
    return DocumentIndex(str(tmp_path / "idr.db"), HashEmbedder())


def names(doc_index, query="nginx certificate renewal rate", k=50):
    return {h.metadata["path"].rsplit("/", 1)[-1] for h in doc_index.search_documents(query, k=k)}


def rewrite(path, text):
    path.write_text(text, encoding="utf-8")
    later = time.time() + 5
    os.utime(path, (later, later))


def changed_lines(diff):
    return [line for line in diff.splitlines() if line[:1] in "+-" and line[:3] not in ("+++", "---")]


# -- zones -------------------------------------------------------------------


def test_exclusion_wins_and_safe_defaults_always_apply(tmp_path):
    zones = Zones(include=(tmp_path,), exclude=("drafts", "*.tmp", str(tmp_path / "private")))
    assert zones.covers(tmp_path / "a.md")
    assert not zones.covers(tmp_path / "drafts" / "a.md")
    assert not zones.covers(tmp_path / "a.tmp")
    assert not zones.covers(tmp_path / "private" / "a.md")
    assert not zones.covers(tmp_path / ".env")
    assert not zones.covers(tmp_path / ".ssh" / "config")
    assert zones.covers(tmp_path / "privately.md")  # not under private/
    assert not zones.covers(tmp_path.parent / "outside.md")  # not included


@pytest.mark.parametrize("name", [
    ".env", ".env.local", "prod.env", ".envrc", ".ssh/id_rsa", ".aws/credentials", ".netrc", ".pgpass", ".npmrc",
    ".pypirc", ".git-credentials", "secrets.yaml", "server.pem", "server.key", "cert.p12", "vault.kdbx",
    ".bash_history", ".kube/config", "index.db", ".git/config", "node_modules/x/README.md",
])
def test_secrets_and_noise_are_never_indexed(docs, doc_index, name):
    path = docs / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("nginx certificate renewal rate planted-secret-value\n", encoding="utf-8")
    doc_index.scan(docs)
    assert path.name not in names(doc_index)
    assert doc_index.get_document(str(path)) is None
    assert not [c for c in doc_index.list_recent_changes(LONG_AGO) if c.path.endswith(path.name)]


def test_load_reads_one_config_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    config = tmp_path / "zones.toml"
    config.write_text('include = ["~/notes"]\nexclude = ["~/notes/private", "*.tmp"]\n', encoding="utf-8")
    zones = Zones.load(config, folders=[tmp_path / "extra"])
    assert zones.include == ((tmp_path / "notes").resolve(), (tmp_path / "extra").resolve())
    assert zones.covers((tmp_path / "notes" / "a.md").resolve())
    assert zones.covers((tmp_path / "extra" / "a.md").resolve())
    assert not zones.covers((tmp_path / "notes" / "private" / "a.md").resolve())
    assert not zones.covers((tmp_path / "notes" / "a.tmp").resolve())


def test_a_missing_config_is_empty_and_a_bad_one_is_an_error(tmp_path):
    assert Zones.load(tmp_path / "none.toml").include == ()
    bad = tmp_path / "bad.toml"
    bad.write_text("include = [", encoding="utf-8")
    with pytest.raises(ValueError):
        Zones.load(bad)
    bad.write_text('include = "not a list"', encoding="utf-8")
    with pytest.raises(ValueError):
        Zones.load(bad)


def test_excluding_a_folder_deletes_its_records(docs, doc_index):
    doc_index.apply_zones(Zones(include=(docs.resolve(),)))
    doc_index.scan(docs)
    secret = docs / "private" / "notes.md"
    assert "notes.md" in names(doc_index)

    doc_index.apply_zones(Zones(include=(docs.resolve(),), exclude=("private",)))
    assert "notes.md" not in names(doc_index)
    assert doc_index.get_document(str(secret)) is None
    assert not [c for c in doc_index.list_recent_changes(LONG_AGO) if c.path.endswith("notes.md")]
    assert doc_index.scan(docs)["excluded"] == 0  # the walk doesn't even go in


def test_a_folder_no_longer_included_leaves_the_index(tmp_path, docs, doc_index):
    other = tmp_path / "other"
    other.mkdir()
    (other / "old.md").write_text("# Old\n\nnginx certificate renewal from another folder.\n", encoding="utf-8")
    doc_index.scan(other)
    doc_index.scan(docs)
    assert "old.md" in names(doc_index)
    doc_index.apply_zones(Zones(include=(docs.resolve(),)))
    assert "old.md" not in names(doc_index)
    assert doc_index.get_document(str(other / "old.md")) is None


def symlink_or_skip(link, target):
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("creating symlinks isn't allowed here")


def test_a_link_out_of_the_folder_is_not_followed(tmp_path, docs, doc_index):
    outside = tmp_path / "outside.md"
    outside.write_text("# Outside\n\nnginx certificate renewal outside the zone.\n", encoding="utf-8")
    symlink_or_skip(docs / "link.md", outside)
    assert doc_index.scan(docs)["excluded"] == 1
    assert "outside.md" not in names(doc_index) and "link.md" not in names(doc_index)
    assert doc_index.get_document(str(outside)) is None


def test_a_link_cannot_reach_an_excluded_file(docs, doc_index):
    secret = docs / ".ssh" / "id_rsa"
    secret.parent.mkdir()
    secret.write_text("nginx certificate renewal planted-secret-value\n", encoding="utf-8")
    symlink_or_skip(docs / "innocent.md", secret)
    doc_index.scan(docs)
    assert not [h for h in doc_index.search_documents("planted-secret-value", k=50) if "planted" in h.excerpt]


def test_a_missing_folder_keeps_its_records(tmp_path, docs, doc_index):
    doc_index.scan(docs)
    moved = tmp_path / "unmounted"
    docs.rename(moved)
    assert doc_index.scan(docs)["missing"] == 1
    assert "nginx.md" in names(doc_index)


def test_one_unreadable_file_does_not_stop_the_scan(docs, doc_index, monkeypatch):
    real = indexer_mod.extract

    def fails_on_one(path):
        if path.name == "nginx.md":
            raise PermissionError("locked")
        return real(path)

    monkeypatch.setattr(indexer_mod, "extract", fails_on_one)
    outcomes = doc_index.scan(docs)
    assert outcomes["error"] == 1 and outcomes["indexed"] == 2


def test_unsupported_files_are_not_read_again_until_they_change(docs, doc_index, monkeypatch):
    blob = docs / "blob.bin"
    blob.write_bytes(b"\x00\x01 binary")
    calls = []
    real = indexer_mod.extract
    monkeypatch.setattr(indexer_mod, "extract", lambda path: calls.append(path.name) or real(path))
    assert doc_index.scan(docs)["unsupported"] == 1
    assert calls.count("blob.bin") == 1
    assert doc_index.scan(docs)["unchanged"] == 4
    assert calls.count("blob.bin") == 1
    assert doc_index.stats()["files"] == 3  # blob.bin doesn't count


def test_a_file_too_large_to_read_is_skipped(docs, doc_index, monkeypatch):
    monkeypatch.setattr(indexer_mod, "MAX_FILE_BYTES", 10)
    assert doc_index.scan(docs)["too_large"] == 3


def test_path_prefix_stops_at_a_folder_boundary(tmp_path, doc_index):
    for folder in ("work", "workshop"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / f"{folder}.md").write_text("# Plan\n\nnginx certificate renewal plan.\n", encoding="utf-8")
        doc_index.scan(tmp_path / folder)
    hits = doc_index.search_documents("nginx", k=10, path_prefix=str(tmp_path / "work"))
    assert {h.metadata["path"].rsplit("/", 1)[-1] for h in hits} == {"work.md"}


# -- change tracking ----------------------------------------------------------


def test_new_changed_and_deleted_files_are_listed(docs, doc_index):
    doc_index.scan(docs)
    rewrite(docs / "guides" / "nginx.md", "# Nginx\n\nNew text.\n")
    doc_index.scan(docs)
    (docs / "private" / "notes.md").unlink()
    doc_index.scan(docs)
    changes = {(Path(c.path).name, c.change) for c in doc_index.list_recent_changes(LONG_AGO, limit=50)}
    assert {("nginx.md", "added"), ("nginx.md", "changed"), ("notes.md", "added"), ("notes.md", "deleted"),
            ("shipping_rates.csv", "added")} == changes


def test_a_csv_change_keeps_the_previous_version_and_says_what_changed(docs, doc_index):
    rates = docs / "shipping_rates.csv"
    doc_index.scan(docs)
    rewrite(rates, "region,rate\nnorth,9.99\nsouth,3.10\n")
    doc_index.scan(docs)
    change = doc_index.list_recent_changes(LONG_AGO, file_type="csv")[0]
    assert change.change == "changed" and change.path.endswith("shipping_rates.csv")
    assert change.previous.splitlines() == ["region,rate", "north,4.20", "south,3.10"]
    assert changed_lines(change.diff) == ["-north,4.20", "+north,9.99"]


def test_a_one_line_json_change_gives_a_useful_diff(docs, doc_index):
    config = docs / "settings.json"
    config.write_text('{"timeout": 30, "retries": 3}', encoding="utf-8")
    doc_index.scan(docs)
    rewrite(config, '{"timeout": 60, "retries": 3}')
    doc_index.scan(docs)
    change = doc_index.list_recent_changes(LONG_AGO, file_type="json")[0]
    assert change.previous == '{"timeout": 30, "retries": 3}'
    assert changed_lines(change.diff) == ['-  "timeout": 30', '+  "timeout": 60']


def test_the_query_finds_the_csv_whose_last_version_updated_shipping_rates(docs, doc_index):
    """The Project 9 brief's example."""
    (docs / "inventory.csv").write_text("item,count\nbolts,4\n", encoding="utf-8")
    doc_index.scan(docs)
    rewrite(docs / "shipping_rates.csv", "region,rate\nnorth,9.99\nsouth,3.10\n")
    rewrite(docs / "inventory.csv", "item,count\nbolts,5\n")
    doc_index.scan(docs)
    found = doc_index.list_recent_changes(LONG_AGO, query="the csv with updated shipping rates", file_type="csv")
    assert found[0].path.endswith("shipping_rates.csv") and found[0].change == "changed"
    assert [Path(c.path).name for c in doc_index.list_recent_changes(LONG_AGO, query="shipping rates") if c.change == "changed"] == ["shipping_rates.csv"]


def test_text_files_are_listed_without_keeping_their_old_text(docs, doc_index):
    doc_index.scan(docs)
    rewrite(docs / "guides" / "nginx.md", "# Nginx\n\nNew text.\n")
    doc_index.scan(docs)
    change = doc_index.list_recent_changes(LONG_AGO, file_type="md")[0]
    assert change.change == "changed" and change.previous is None and change.diff is None


def test_history_is_limited_per_file_and_previous_text_is_cut(docs, doc_index):
    rates = docs / "shipping_rates.csv"
    doc_index.scan(docs)
    long_row = "x" * (MAX_PREVIOUS_CHARS + 100)
    rewrite(rates, f"region,rate\nnorth,{long_row}\n")
    doc_index.scan(docs)
    for n in range(KEEP_CHANGES + 3):
        rates.write_text(f"region,rate\nnorth,{n}\n", encoding="utf-8")
        later = time.time() + 10 + n
        os.utime(rates, (later, later))
        doc_index.scan(docs)
    changes = [c for c in doc_index.list_recent_changes(LONG_AGO, limit=100) if c.path.endswith("shipping_rates.csv")]
    assert len(changes) == KEEP_CHANGES
    assert all(c.previous is None or len(c.previous) <= MAX_PREVIOUS_CHARS for c in changes)


def test_since_filters_by_date_and_rejects_nonsense(docs, doc_index):
    doc_index.scan(docs)
    tomorrow = (date.today() + timedelta(days=2)).isoformat()
    assert doc_index.list_recent_changes(tomorrow) == []
    assert doc_index.list_recent_changes(LONG_AGO)
    with pytest.raises(ValueError):
        doc_index.list_recent_changes("last week")


def test_list_recent_changes_answers_over_mcp(docs, doc_index):
    from mcp import Client

    doc_index.scan(docs)
    rewrite(docs / "shipping_rates.csv", "region,rate\nnorth,9.99\n")
    doc_index.scan(docs)

    async def call():
        async with Client(build_server(doc_index)) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            result = await client.call_tool("list_recent_changes", {"since": LONG_AGO, "file_type": "csv"})
            return tools, result

    tools, result = asyncio.run(call())
    assert tools["list_recent_changes"].annotations.read_only_hint and not result.is_error
    assert "north,4.20" in result.structured_content["result"][0]["previous"]


# -- the watcher --------------------------------------------------------------


def wait_until(check, watcher, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        watcher.process_due()
        if check():
            return time.monotonic() + timeout - deadline
        time.sleep(0.05)
    return None


def test_changing_the_zones_file_removes_records_within_seconds(tmp_path, docs, doc_index):
    config = tmp_path / "zones.toml"
    config.write_text(f'include = ["{docs.as_posix()}"]\n', encoding="utf-8")
    doc_index.apply_zones(Zones.load(config))
    doc_index.scan(docs)
    assert "notes.md" in names(doc_index)
    watcher = Watcher(doc_index, zones_file=config)
    config.write_text(f'include = ["{docs.as_posix()}"]\nexclude = ["private"]\n', encoding="utf-8")
    later = time.time() + 5
    os.utime(config, (later, later))
    assert wait_until(lambda: "notes.md" not in names(doc_index), watcher) is not None


def test_a_broken_zones_file_keeps_the_current_zones(tmp_path, docs, doc_index):
    config = tmp_path / "zones.toml"
    config.write_text(f'include = ["{docs.as_posix()}"]\n', encoding="utf-8")
    doc_index.apply_zones(Zones.load(config))
    doc_index.scan(docs)
    watcher = Watcher(doc_index, zones_file=config)
    config.write_text("include = [", encoding="utf-8")
    later = time.time() + 5
    os.utime(config, (later, later))
    watcher.process_due()
    assert "nginx.md" in names(doc_index) and doc_index.zones.include


def test_adding_a_folder_to_the_zones_file_indexes_it(tmp_path, docs, doc_index):
    other = tmp_path / "other"
    other.mkdir()
    (other / "new.md").write_text("# New\n\nnginx certificate renewal in a new folder.\n", encoding="utf-8")
    config = tmp_path / "zones.toml"
    config.write_text(f'include = ["{docs.as_posix()}"]\n', encoding="utf-8")
    doc_index.apply_zones(Zones.load(config))
    doc_index.scan(docs)
    watcher = Watcher(doc_index, zones_file=config)
    config.write_text(f'include = ["{docs.as_posix()}", "{other.as_posix()}"]\n', encoding="utf-8")
    later = time.time() + 5
    os.utime(config, (later, later))
    assert wait_until(lambda: "new.md" in names(doc_index), watcher) is not None


def test_folder_modified_events_do_not_cause_rescans():
    pending = _Pending()
    pending.on_any_event(DirModifiedEvent("/notes"))
    assert pending.paths == {}
    pending.on_any_event(FileModifiedEvent("/notes/a.md"))
    assert list(pending.paths) == ["/notes/a.md"]


def test_one_bad_path_does_not_stop_the_watcher(docs, doc_index, monkeypatch):
    watcher = Watcher(doc_index, [docs])
    good, bad = str(docs / "guides" / "nginx.md"), str(docs / "bad.md")
    watcher.pending.paths.update({bad: 0.0, good: 0.0})
    real = watcher._process
    monkeypatch.setattr(watcher, "_process", lambda path: (_ for _ in ()).throw(RuntimeError("boom")) if path.name == "bad.md" else real(path))
    done = watcher.process_due(now=1000.0)
    assert done[bad] == "error" and done[good] == "indexed"
