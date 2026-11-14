"""The query set is only worth something if every expected id resolves (KAN-70).

    cd evals/retrieval && .venv/bin/python -m pytest tests -q

These tests are the acceptance test for KAN-70 and the guard rail for KAN-71:
a dangling expected id, a secret-tagged id, a silently edited corpus file or a
set that is all near-verbatim string matches would each make recall@k and MRR
meaningless, so each of those is a failure here.
"""
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from retrieval import schema
from retrieval.build_corpus import build
from retrieval.schema import (QUERY_KINDS, REPO_ROOT, document_id_prefix, is_event_ref,
                              load_corpus, load_queries, matches, mock_events, parse_doc_ref,
                              resolve_expected, resolve_reference, split_for, validate_all, validate_query)

# Jira gives no split and no floor (handoff §2), so these are this ticket's stated
# assumptions, recorded in docs/KAN-13-retrieval-eval.md and asserted here.
MIN_QUERIES = 100
MIN_DOCUMENT = 30
MIN_CROSS_SOURCE = 10
MIN_MULTI_EXPECTED = 30
MIN_TWO_LABELER = 30
# file_history is deliberately low: the corpus holds only three file_edit events over
# two paths, so more queries of that kind would be paraphrase padding, not coverage.
KIND_FLOORS = {"how_did_i_fix": 10, "explain_error": 10, "find_command": 10, "file_history": 4,
               "runbook": 8, "document": MIN_DOCUMENT, "cross_source": MIN_CROSS_SOURCE}
MAX_VERBATIM_SHARE = 0.35

STOPWORDS = frozenset(
    "a an the i my me did do what when where which why is was to of in on for and or it with that so"
    " they them there their he she we you your our can could should would does done no not any all each"
    " from at by as be been being this these those into over after before again still only just more"
    " most other some such than then too very will".split())
WORD = re.compile(r"[a-z0-9_.+/\-]+")


@pytest.fixture(scope="module")
def queries():
    return load_queries()


@pytest.fixture(scope="module")
def corpus():
    return load_corpus()


@pytest.fixture(scope="module")
def events():
    """id -> searchable text, straight from Group 6's loader (never a local copy)."""
    from sessions.mock import load_sessions

    return {e.id: e.to_record().text for e in load_sessions()}


def content_words(text):
    return {w for w in WORD.findall(text.lower()) if w not in STOPWORDS}


def overlap(query, texts):
    """Share of the query's content words that appear in the best of these texts."""
    wanted = content_words(query)
    if not wanted:
        return 0.0
    return max((len(wanted & content_words(t)) / len(wanted) for t in texts), default=0.0)


# -- the file itself ---------------------------------------------------------------

def test_every_query_validates(queries, corpus):
    assert validate_all(queries, corpus) == []


def test_at_least_100_queries(queries):
    assert len(queries) >= MIN_QUERIES


def test_every_query_has_at_least_one_expected_id(queries):
    assert [q["id"] for q in queries if not q["expected"]] == []


def test_query_ids_are_unique_and_contiguous(queries):
    ids = [q["id"] for q in queries]
    assert len(set(ids)) == len(ids)
    assert ids == [f"q{n:03d}" for n in range(1, len(ids) + 1)]


def test_query_text_is_not_duplicated(queries):
    """The same question twice would inflate the count and double-weight one answer.

    Two queries may share wording only when they ask it of a different kind or source
    and therefore have a different right answer — "docusaurus broken links" is asked
    once of the sessions and once of the documents on purpose.
    """
    repeated = [key for key, n in Counter((q["query"].lower(), q["kind"], q["source"]) for q in queries).items()
                if n > 1]
    assert repeated == []
    by_text = {}
    for q in queries:
        by_text.setdefault(q["query"].lower(), []).append(q)
    for text, group in by_text.items():
        answers = {frozenset(q["expected"]) for q in group}
        assert len(answers) == len(group), f"{text!r} is asked {len(group)} times with the same answer"


def test_held_out_split_follows_the_id_rule(queries):
    """KAN-71 must be able to report dev and test separately without a stored split file."""
    assert [q["id"] for q in queries if q["split"] != split_for(q["id"])] == []
    assert sum(q["split"] == "test" for q in queries) >= len(queries) // 10


def test_validate_query_rejects_a_bad_row():
    bad = {"id": "q999", "kind": "nonsense", "source": "session", "difficulty": "verbatim",
           "split": "dev", "query": "", "expected": [], "corpus": "x", "family": "f", "labelers": []}
    errors = validate_query(bad)
    assert any("kind" in e for e in errors)
    assert any("expected is empty" in e for e in errors)
    assert any("query is empty" in e for e in errors)


# -- coverage and difficulty mix ---------------------------------------------------

def test_every_kind_meets_its_floor(queries):
    counts = Counter(q["kind"] for q in queries)
    assert set(counts) <= set(QUERY_KINDS)
    short = {kind: counts.get(kind, 0) for kind, floor in KIND_FLOORS.items() if counts.get(kind, 0) < floor}
    assert short == {}


def test_sessions_and_documents_are_both_covered(queries):
    counts = Counter(q["source"] for q in queries)
    assert counts["session"] >= MIN_QUERIES // 2
    assert counts["document"] >= MIN_DOCUMENT
    assert counts["both"] >= MIN_CROSS_SOURCE


def test_cross_source_queries_really_span_both_sources(queries):
    for q in queries:
        if q["kind"] != "cross_source":
            continue
        kinds = {"document" if r.startswith("doc:") else "session" for r in q["expected"]}
        assert kinds == {"session", "document"}, f"{q['id']} expects only {kinds}"


def test_the_set_is_not_mostly_verbatim_string_matching(queries):
    """If nearly every query repeats the corpus wording, KAN-71's numbers say nothing."""
    counts = Counter(q["difficulty"] for q in queries)
    assert counts["verbatim"] / len(queries) <= MAX_VERBATIM_SHARE
    assert counts["semantic"] >= len(queries) // 4


def test_enough_queries_expect_several_ids(queries):
    """recall@k is only informative when some queries can be partially right."""
    assert sum(len(q["expected"]) > 1 for q in queries) >= MIN_MULTI_EXPECTED


def test_paraphrase_families_are_declared(queries):
    """Near-duplicates must be reportable, so every query names the story it belongs to."""
    assert all(q["family"] for q in queries)
    families = Counter(q["family"] for q in queries)
    assert len(families) >= 20, families
    assert max(families.values()) <= len(queries) // 6, families.most_common(3)


def test_difficulty_labels_track_lexical_overlap_on_sessions(queries, events):
    """The labels are not decoration: verbatim queries share wording with the evidence,
    semantic ones mostly do not. Measured over the session side, which needs no chunker."""
    by_difficulty = {"verbatim": [], "paraphrase": [], "semantic": []}
    for q in queries:
        ids = [r for r in q["expected"] + q.get("also_relevant", []) if is_event_ref(r)]
        if ids:
            by_difficulty[q["difficulty"]].append((q["id"], overlap(q["query"], [events[i] for i in ids])))
    means = {d: sum(v for _, v in rows) / len(rows) for d, rows in by_difficulty.items() if rows}
    assert means["verbatim"] > means["paraphrase"] > means["semantic"], means
    assert means["semantic"] < 0.4, means
    too_easy = [(qid, round(v, 2)) for qid, v in by_difficulty["semantic"] if v > 0.6]
    assert too_easy == [], f"labelled semantic but lexically easy: {too_easy}"
    hard = [qid for qid, v in by_difficulty["semantic"] if v <= 0.25]
    assert len(hard) >= 10, f"only {len(hard)} session queries are genuinely low-overlap"


# -- every expected id resolves ----------------------------------------------------

def test_every_session_id_exists(queries):
    known, _ = mock_events()
    dangling = [(q["id"], r) for q in queries
                for r in q["expected"] + q.get("also_relevant", []) if is_event_ref(r) and r not in known]
    assert dangling == []


def test_no_secret_tagged_id_is_ever_referenced(queries):
    """evt_pg_03 carries a password. The index drops it, so expecting it would be a
    guaranteed miss as well as a policy breach (data/samples/docs/secrets-handling.md)."""
    _, secret = mock_events()
    assert secret, "the corpus is supposed to contain at least one secret-tagged event"
    referenced = {r for q in queries for r in q["expected"] + q.get("also_relevant", [])}
    assert secret & referenced == set()


def test_every_document_path_is_in_the_corpus_and_on_disk(queries, corpus):
    listed = {d["path"] for d in corpus["documents"]}
    problems = []
    for q in queries:
        for reference in q["expected"] + q.get("also_relevant", []):
            ref = parse_doc_ref(reference)
            if ref is None:
                continue
            if ref.path not in listed:
                problems.append((q["id"], ref.path, "not in corpus.json"))
            elif not (REPO_ROOT / ref.path).is_file():
                problems.append((q["id"], ref.path, "missing on disk"))
    assert problems == []


def test_document_references_resolve_to_index_ids(queries):
    """resolve_reference must produce exactly the id knowledge/idr/indexer.py would emit."""
    for q in queries:
        concrete, file_level = resolve_expected(q)
        assert concrete or file_level, q["id"]
        for record_id in concrete:
            assert is_event_ref(record_id) or re.fullmatch(r"doc_[0-9a-f]{12}_\d+", record_id), record_id


def test_document_id_matches_the_indexer_formula():
    """Pinned against knowledge/idr/indexer.py: doc_<sha1(absolute posix path)[:12]>_<chunk>.
    If Nathan changes the scheme this test fails and only this file needs updating,
    because the queries store paths, not ids."""
    import hashlib
    import os

    rel = "data/samples/docs/pg_hba.conf.md"
    absolute = (REPO_ROOT / rel).resolve().as_posix()
    if os.sep != "/":                   # indexer.doc_key(): Windows paths are hashed lower-cased
        absolute = absolute.lower()
    expected = "doc_" + hashlib.sha1(absolute.encode()).hexdigest()[:12] + "_"
    assert document_id_prefix(rel) == expected
    assert resolve_reference(f"doc:{rel}#3") == expected + "3"
    assert resolve_reference(f"doc:{rel}") is None          # whole-file reference
    assert matches(f"doc:{rel}", expected + "7")            # any chunk satisfies it
    assert not matches(f"doc:{rel}#3", expected + "4")
    assert resolve_reference("evt_pg_08") == "evt_pg_08"


def test_document_chunk_indices_exist(queries):
    """Needs knowledge/idr/chunk.py, which is on origin/KAN-86-idr-index (PR #6) and not
    yet on main; skipped rather than failed until that merges."""
    chunk = pytest.importorskip(
        "idr.chunk", reason="knowledge/idr/chunk.py arrives with KAN-86 (PR #6); chunk indices unverified"
    ).chunk
    extract = pytest.importorskip("idr.extract").extract

    counts, overlaps = {}, {"verbatim": [], "paraphrase": [], "semantic": []}
    problems = []
    for q in queries:
        texts = []
        for reference in q["expected"] + q.get("also_relevant", []):
            ref = parse_doc_ref(reference)
            if ref is None:
                continue
            path = REPO_ROOT / ref.path
            if ref.path not in counts:
                counts[ref.path] = chunk(extract(path))
            chunks = counts[ref.path]
            if ref.chunk is None:
                texts += [f"{c.text} {c.heading or ''} {path.name}" for c in chunks]
            elif ref.chunk >= len(chunks):
                problems.append((q["id"], reference, f"file has {len(chunks)} chunks"))
            else:
                c = chunks[ref.chunk]
                texts.append(f"{c.text} {c.heading or ''} {path.name}")
        if texts:
            overlaps[q["difficulty"]].append((q["id"], overlap(q["query"], texts)))
    assert problems == [], problems
    too_easy = [(qid, round(v, 2)) for qid, v in overlaps["semantic"] if v > 0.6]
    assert too_easy == [], f"labelled semantic but lexically easy: {too_easy}"


# -- the frozen corpus -------------------------------------------------------------

def test_corpus_manifest_matches_the_files_on_disk(corpus):
    assert schema.verify_corpus(corpus) == []
    fresh = build()
    assert {e["path"] for e in fresh["documents"]} == {e["path"] for e in corpus["documents"]}
    assert {e["path"] for e in fresh["sessions"]} == {e["path"] for e in corpus["sessions"]}


def test_corpus_version_is_cited_by_every_query(queries, corpus):
    assert {q["corpus"] for q in queries} == {corpus["version"]}


def test_corpus_holds_only_committed_fake_data(corpus):
    """No download, no real recording: the eval must be reproducible offline and in CI."""
    for entry in schema.corpus_entries(corpus):
        assert entry["path"].startswith("data/samples/"), entry["path"]


def test_a_tampered_corpus_file_is_detected(corpus):
    broken = json.loads(json.dumps(corpus))
    broken["documents"][0]["sha256"] = "0" * 64
    errors = schema.verify_corpus(broken)
    assert any("sha256 changed" in e for e in errors)


# -- labelling ---------------------------------------------------------------------

def test_a_second_labelling_pass_covers_at_least_thirty_queries(queries):
    """Handoff §10: a two-labeler check on >= 30 queries. See
    docs/KAN-13-retrieval-eval.md for what 'jack-pass2' is and is not."""
    assert sum(len(q["labelers"]) > 1 for q in queries) >= MIN_TWO_LABELER


def test_answer_key_seeds_are_traceable(queries):
    """Every case in Group 6's answer key should be reachable from this set, so the two
    never drift apart. The answer key itself is read only (Nathan owns KAN-89)."""
    from sessions.mock import load_answer_key

    key = load_answer_key()
    cited = {q.get("notes", "") for q in queries}
    for n in range(1, len(key["search_events"]) + 1):
        assert any(f"answer_key search_events #{n}" in note for note in cited), n
    for n in range(1, len(key["how_did_i_fix"]) + 1):
        assert any(f"answer_key how_did_i_fix #{n}" in note for note in cited), n
    referenced = {r for q in queries for r in q["expected"] + q.get("also_relevant", [])}
    for case in key["how_did_i_fix"]:
        assert case["success"] in referenced, case["error"]
    for case in key["search_events"]:
        assert case["top3_includes"] in referenced, case["query"]
    for case in key["generate_runbook"]:
        assert set(case["sources"]) <= referenced, case["goal"]


# -- the CLI ----------------------------------------------------------------------

def _cli(*args, cwd):
    return subprocess.run([sys.executable, "-m", "retrieval.schema", *args],
                          cwd=cwd, capture_output=True, text=True)


def test_cli_accepts_the_committed_set():
    result = _cli("--counts", cwd=Path(schema.HERE).parent)
    assert result.returncode == 0, result.stderr
    assert f"ok: {len(load_queries())} queries" in result.stdout


def test_cli_rejects_a_dangling_id(tmp_path):
    rows = load_queries()
    rows[0]["expected"] = ["evt_does_not_exist"]
    broken = tmp_path / "queries.jsonl"
    broken.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    result = _cli("--queries", str(broken), cwd=Path(schema.HERE).parent)
    assert result.returncode == 1
    assert "evt_does_not_exist is not an event in the corpus" in result.stderr


def test_cli_rejects_a_secret_expected_id(tmp_path):
    _, secret = mock_events()
    rows = load_queries()
    rows[0]["expected"] = sorted(secret)[:1]
    broken = tmp_path / "queries.jsonl"
    broken.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    result = _cli("--queries", str(broken), cwd=Path(schema.HERE).parent)
    assert result.returncode == 1
    assert "may never be expected" in result.stderr


def test_cli_lists_every_problem_not_just_the_first(tmp_path):
    rows = load_queries()
    for row in rows[:3]:
        row["expected"] = ["evt_nope"]
    broken = tmp_path / "queries.jsonl"
    broken.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    result = _cli("--queries", str(broken), cwd=Path(schema.HERE).parent)
    assert result.returncode == 1
    assert result.stderr.count("evt_nope is not an event") == 3
