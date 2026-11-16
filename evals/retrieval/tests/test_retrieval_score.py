"""The scorer (KAN-71) and the CI gate (KAN-72) for the retrieval eval set.

    python -m pytest evals/retrieval -q          # from the repo root

The math is checked on hand-made rankings first, so a wrong recall@k cannot hide behind a
plausible-looking number on the real set. The end-to-end tests then score Group 6's own
search over the frozen corpus: in memory, deterministic, no model and no network
(HashEmbedder or no embedder; the production embedders are never constructed here).
"""
import json
import re

import pytest

from retrieval import schema
from retrieval import score as scoring
from retrieval.score import aggregate, label, make_searcher, score, score_query

DOC = "data/samples/docs/pg_hba.conf.md"
PREFIX = schema.document_id_prefix(DOC)


def query(expected, also=(), **fields):
    q = {"id": "q999", "kind": "explain_error", "source": "session", "difficulty": "verbatim", "split": "dev",
         "family": "f", "query": "x", "expected": list(expected), "also_relevant": list(also)}
    q.update(fields)
    return q


# -- the math on hand-made cases ------------------------------------------------------------------

def test_one_expected_at_rank_two():
    row = score_query(query(["evt_a"]), ["evt_x", "evt_a", "evt_y"])
    assert [row[f"recall@{k}"] for k in (1, 3, 5, 10)] == [0.0, 1.0, 1.0, 1.0]
    assert row["rr"] == 0.5 and row["first_relevant_rank"] == 2
    assert row["expected_ranks"] == {"evt_a": 2}


def test_recall_is_the_share_of_expected_found():
    ranked = ["evt_a", "evt_x", "evt_x2", "evt_x3", "evt_b", "evt_x4"]
    row = score_query(query(["evt_a", "evt_b", "evt_c", "evt_d"]), ranked)
    assert row["recall@1"] == 0.25 and row["recall@3"] == 0.25
    assert row["recall@5"] == 0.5 and row["recall@10"] == 0.5
    assert row["rr"] == 1.0


def test_also_relevant_counts_for_mrr_only():
    row = score_query(query(["evt_a"], also=["evt_b"]), ["evt_b", "evt_x", "evt_a"])
    assert row["rr"] == 1.0                      # evt_b is acceptable, so the first hit is at rank 1
    assert row["recall@1"] == 0.0                # but recall only counts expected
    assert row["recall@3"] == 1.0
    only_also = score_query(query(["evt_a"], also=["evt_b"]), ["evt_b"])
    assert only_also["rr"] == 1.0 and only_also["recall@10"] == 0.0


def test_nothing_found_scores_zero():
    for ranked in ([], ["evt_x", "evt_y"]):
        row = score_query(query(["evt_a"], also=["evt_b"]), ranked)
        assert row["rr"] == 0.0 and row["first_relevant_rank"] is None
        assert all(row[f"recall@{k}"] == 0.0 for k in (1, 3, 5, 10))


def test_document_chunk_reference_needs_that_chunk():
    q = query([f"doc:{DOC}#2"], source="document", kind="document")
    assert score_query(q, [PREFIX + "1", PREFIX + "2"])["rr"] == 0.5
    assert score_query(q, [PREFIX + "1", PREFIX + "3"])["rr"] == 0.0


def test_file_level_reference_is_found_by_any_chunk_and_counts_once():
    q = query([f"doc:{DOC}", "evt_a"], source="both", kind="cross_source")
    row = score_query(q, [PREFIX + "4", PREFIX + "0", "evt_x", "evt_a"])
    assert row["expected_ranks"] == {"evt_a": 4, f"doc:{DOC}": 1}
    assert row["recall@1"] == 0.5 and row["recall@3"] == 0.5 and row["recall@5"] == 1.0


def test_a_repeated_id_is_not_counted_twice():
    row = score_query(query(["evt_a"]), ["evt_x", "evt_x", "evt_a"])
    assert row["first_relevant_rank"] == 2


def test_aggregate_is_a_macro_average():
    rows = [score_query(query(["evt_a"]), ["evt_a"]), score_query(query(["evt_a", "evt_b"]), ["evt_x", "evt_b"])]
    m = aggregate(rows)
    assert m["n"] == 2
    assert m["recall@1"] == pytest.approx((1.0 + 0.0) / 2)
    assert m["recall@3"] == pytest.approx((1.0 + 0.5) / 2)
    assert m["mrr"] == pytest.approx((1.0 + 0.5) / 2)
    assert aggregate([])["n"] == 0


def test_score_reports_every_slice_and_only_the_top_k():
    qs = [query(["evt_a"], id="q001", difficulty="verbatim"), query(["evt_b"], id="q002", difficulty="semantic")]
    ranked = {"x": [f"evt_n{i}" for i in range(20)] + ["evt_a", "evt_b"]}
    result = score(qs, lambda text, k: ranked["x"][: 2 * k])  # a searcher that ignores k must not gain from it
    assert result["overall"]["mrr"] == 0.0 and result["overall"]["recall@10"] == 0.0
    assert set(result["by"]) == {"difficulty", "kind", "source", "split", "family"}
    assert set(result["by"]["difficulty"]) == {"verbatim", "semantic"}
    assert all(len(row["returned"]) == 10 for row in result["queries"])


# -- committed results --------------------------------------------------------------------------

RESULT_FILES = sorted(scoring.RESULTS.glob("*.json"))
NAME = re.compile(r"^\d{4}-\d{2}-\d{2}-(?P<label>[a-z]+(?:-[a-z0-9-]+)?)\.json$")


def model_short_names() -> dict:
    """fastembed model id -> the short --embedder name (``BAAI/bge-small-en-v1.5`` -> ``bge-small``)."""
    scoring._knowledge_on_path()
    from search.embed import MODELS    # the dict only: no model is constructed or downloaded

    return {full: short for short, full in MODELS.items()}


def file_label(result: dict) -> str:
    """The label a result file is named by. A model run's own label holds the model id, slash included
    (``unified-BAAI/bge-small-en-v1.5``), so it is filed under the short --embedder name instead."""
    short = model_short_names().get(result["embedder"])
    return f"{result['searcher']}-{short}" if short else result["label"]


def test_there_is_a_committed_result_for_each_gated_searcher():
    labels = {json.loads(p.read_text(encoding="utf-8"))["label"] for p in RESULT_FILES}
    assert {"keyword", "unified-hash-64"} <= labels


@pytest.mark.parametrize("path", RESULT_FILES, ids=lambda p: p.name)
def test_committed_results_say_what_produced_them(path):
    result = json.loads(path.read_text(encoding="utf-8"))
    assert NAME.match(path.name) and NAME.match(path.name)["label"] == file_label(result)
    assert path.name.startswith(result["date"])
    assert result["format"] == scoring.REPORT_FORMAT
    assert result["corpus"] == schema.load_corpus()["version"]
    assert re.fullmatch(r"[0-9a-f]{40}", result["git_sha"]) and result["git_dirty"] is False
    assert result["searcher"] in scoring.SEARCHERS
    # hash-64 or none for the gated runs; a model run (bge-small) is committed but never gated or rerun here
    assert result["embedder"] in (None, "hash-64", *model_short_names())
    assert result["overall"]["n"] == len(schema.load_queries()) and len(result["queries"]) == result["overall"]["n"]
    for row in result["queries"]:   # machine independent: references, never checkout-specific doc_ ids
        assert all(schema.is_event_ref(r) or schema.parse_doc_ref(r) for r in row["returned"])


@pytest.mark.parametrize("path", RESULT_FILES, ids=lambda p: p.name)
def test_committed_results_carry_every_field_check_targets_reads(path):
    """A file in the current format must hold what --targets and the docs read from it, mrr@5 included."""
    result = json.loads(path.read_text(encoding="utf-8"))
    field, name = scoring.TARGET_SLICE
    m = result["by"][field][name]
    assert m["n"] > 0
    for metric in scoring.DOCUMENT_TARGETS:
        assert isinstance(m[metric], float), metric
        assert isinstance(result["overall"][metric], float), metric
    met, line = scoring.check_targets(result)
    assert line.startswith("KAN-88 targets on the")


# -- provenance -----------------------------------------------------------------------------------

def test_git_sha_gives_up_on_a_hung_git(monkeypatch):
    """A git that hangs (index lock, slow network filesystem) must not hang the scorer or CI."""
    calls = []

    def hang(cmd, **kwargs):
        calls.append(kwargs.get("timeout"))
        raise scoring.subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))

    monkeypatch.setattr(scoring.subprocess, "run", hang)
    assert scoring.git_sha() == (None, None)
    assert calls and all(t is not None and 0 < t <= 60 for t in calls)


def test_git_sha_is_unknown_without_git(monkeypatch):
    def missing(cmd, **kwargs):
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(scoring.subprocess, "run", missing)
    assert scoring.git_sha() == (None, None)


# -- end to end on the real set -------------------------------------------------------------------

@pytest.fixture(scope="module")
def keyword():
    return make_searcher("keyword")


@pytest.fixture(scope="module")
def unified():
    pytest.importorskip("sqlite_vec", reason="the hybrid path needs sqlite-vec: pip install -r knowledge/requirements.txt")
    return make_searcher("unified", "hash")


@pytest.fixture(scope="module")
def results(keyword, unified):
    return {"keyword": scoring.run(keyword), "unified-hash-64": scoring.run(unified)}


def test_the_index_holds_exactly_the_frozen_corpus(keyword):
    events, secret = schema.mock_events()
    counts = keyword.record_counts()
    assert counts["terminal_event"] + counts.get("file_edit", 0) == len(events) - len(secret)
    assert counts["document"] == 85     # 19 files; the KAN-86 chunker
    assert label(keyword) == "keyword"


def test_every_returned_document_id_is_the_id_schema_derives(unified):
    """The composite-id risk (docs/KAN-13, "Open risks"): the endpoint's ids must be the ids the labels resolve to."""
    for q in schema.load_queries():
        for record_id in unified.search(q["query"], 10):
            reference = unified.reference(record_id)
            assert reference == record_id or schema.resolve_reference(reference) == record_id


def test_a_changed_id_scheme_fails_loudly(monkeypatch):
    monkeypatch.setattr(schema, "resolve_reference", lambda reference, repo_root=None: "doc_elsewhere_0")
    with pytest.raises(scoring.IdSchemeMismatch):
        make_searcher("keyword")


def test_the_run_is_deterministic(keyword, unified, results):
    assert scoring.run(keyword)["queries"] == results["keyword"]["queries"]
    assert scoring.run(unified)["queries"] == results["unified-hash-64"]["queries"]


def test_the_endpoint_with_no_embedder_is_the_keyword_ranking(results):
    plain = scoring.run(make_searcher("unified", "none"))
    assert plain["label"] == "unified"
    assert [r["returned"] for r in plain["queries"]] == [r["returned"] for r in results["keyword"]["queries"]]


def test_the_set_still_separates_by_difficulty(results):
    """KAN-70's point: keyword search must find verbatim queries much more easily than semantic ones."""
    by = results["keyword"]["by"]["difficulty"]
    assert by["verbatim"]["mrr"] > by["paraphrase"]["mrr"] > by["semantic"]["mrr"]


def test_the_cli_writes_the_full_report(tmp_path, capsys):
    out = tmp_path / "r.json"
    assert scoring.main(["--searcher", "keyword", "--split", "test", "-o", str(out), "--by", "difficulty,kind"]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["split"] == "test" and report["overall"]["n"] == 22
    assert {"corpus", "git_sha", "searcher", "embedder", "by", "queries"} <= set(report)
    assert "| `semantic` |" in capsys.readouterr().out
