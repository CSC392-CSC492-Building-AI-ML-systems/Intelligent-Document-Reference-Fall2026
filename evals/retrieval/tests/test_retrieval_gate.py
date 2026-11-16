"""The retrieval eval gate (KAN-72): floors from the first committed KAN-71 results.

    python -m evals.retrieval.score --searcher keyword --floor          # what CI runs
    python -m pytest evals/retrieval -q

The floors are the committed results' overall numbers, and those of the mixed-source (`source=both`)
queries, minus a margin (docs/KAN-13-retrieval-eval.md, "The CI gate"). These tests hold the rule to the
file, and prove the gate both passes today's search and fails broken ones: a searcher that returns
nothing, one that returns the wrong records first, and one that breaks only the mixed-source queries.
"""
import json

from pathlib import Path

import pytest

from retrieval import schema
from retrieval import score as scoring
from retrieval.score import EmptySearcher, check_floors, floor_of, floors_from_result, make_searcher


@pytest.fixture(scope="module")
def keyword():
    return make_searcher("keyword")


@pytest.fixture(scope="module")
def results(keyword):
    pytest.importorskip("sqlite_vec", reason="the hybrid path needs sqlite-vec: pip install -r knowledge/requirements.txt")
    return {"keyword": scoring.run(keyword), "unified-hash-64": scoring.run(make_searcher("unified", "hash"))}


# -- the floor arithmetic ------------------------------------------------------------------------

def test_floor_is_value_minus_margin_rounded_down():
    assert floor_of(0.7034) == 0.67
    assert floor_of(0.70) == 0.67
    assert floor_of(0.6999) == 0.66
    assert floor_of(0.01) == 0.0


def test_check_floors():
    result = {"label": "keyword", "split": "all", "overall": {"mrr": 0.70, "recall@5": 0.78, "recall@10": 0.87}}
    floors = {"keyword": {"from": "x.json", "mrr": 0.67, "recall@5": 0.75, "recall@10": 0.84}}
    assert check_floors(result, floors) == []
    low = {**result, "overall": {**result["overall"], "mrr": 0.60}}
    assert [line.split(" =")[0] for line in check_floors(low, floors)] == ["mrr"]
    assert check_floors({**result, "label": "other"}, floors)          # no floor: fail, never pass silently
    assert check_floors({**result, "split": "dev"}, floors)            # floors are for the full set only
    assert check_floors({**result, "label": "empty"}, floors, as_label="keyword") == []


def test_check_floors_holds_the_gated_slice():
    both = {"n": 12, "mrr": 0.62, "recall@5": 0.54, "recall@10": 0.70}
    result = {"label": "keyword", "split": "all", "overall": {"mrr": 0.70, "recall@5": 0.78, "recall@10": 0.87},
              "by": {"source": {"both": both}}}
    floors = {"keyword": {"from": "x.json", "mrr": 0.67, "recall@5": 0.75, "recall@10": 0.84,
                          "by": {"source": {"both": {"mrr": 0.59, "recall@5": 0.51, "recall@10": 0.67}}}}}
    assert check_floors(result, floors) == []
    low = {**result, "by": {"source": {"both": {**both, "recall@5": 0.40}}}}
    assert [line.split(" =")[0] for line in check_floors(low, floors)] == ["`source=both` recall@5"]
    assert check_floors({**result, "by": {"source": {}}}, floors)    # a floored slice that is missing fails


# -- the mixed-source slice ---------------------------------------------------------------------------

COMMITTED = {"keyword": "2026-11-16-keyword.json", "unified-hash-64": "2026-11-16-unified-hash-64.json"}


def _committed(name):
    return json.loads((scoring.RESULTS / COMMITTED[name]).read_text(encoding="utf-8"))


def _rescored(result, rows):
    """The result with its overall and slice numbers recomputed from (possibly edited) per-query rows,
    the way score() computes them."""
    by = {field: {value: scoring._rounded(scoring.aggregate([r for r in rows if r[field] == value]))
                  for value in sorted({r[field] for r in rows})} for field in scoring.SLICES}
    return {**result, "overall": scoring._rounded(scoring.aggregate(rows)), "by": by, "queries": rows}


def _missed(row):
    """The query's row had the searcher found none of its records."""
    return {**row, **{f"recall@{k}": 0.0 for k in scoring.KS}, "rr": 0.0, "rr@5": 0.0,
            "first_relevant_rank": None, "expected_ranks": {ref: None for ref in row["expected_ranks"]},
            "returned": []}


@pytest.mark.parametrize("name", list(COMMITTED))
def test_the_gate_fails_a_drop_on_the_mixed_source_queries_alone(name):
    """A searcher that loses the cross-source queries -- each one it breaks finds nothing -- but is
    unchanged everywhere else. Only as many as it takes to sink the slice below a floor are broken, so the
    overall numbers stay inside their margin and only the slice floor can catch it."""
    floors = json.loads(scoring.FLOORS.read_text(encoding="utf-8"))
    result = _committed(name)
    rows = result["queries"]
    assert _rescored(result, rows)["overall"] == pytest.approx(result["overall"], abs=1e-3)   # same arithmetic
    both = [i for i, r in enumerate(rows) if r["source"] == "both" and r["rr"] > 0]
    assert len([r for r in rows if r["source"] == "both"]) == 12
    for broken in range(1, len(both) + 1):
        degraded = _rescored(result, [_missed(r) if i in both[:broken] else r for i, r in enumerate(rows)])
        failures = check_floors(degraded, floors)
        if failures:
            break
    # the precondition: the overall numbers still pass, so the failure is the slice floor's alone
    assert all(degraded["overall"][m] >= floors[name][m] for m in scoring.GATED), degraded["overall"]
    assert degraded["by"]["source"]["both"]["n"] == 12
    assert failures and all(line.startswith("`source=both` ") for line in failures), failures
    assert broken < len(both)    # a partial drop, not the whole slice


@pytest.mark.parametrize("name", list(COMMITTED))
def test_the_committed_results_pass_their_floors(name):
    floors = json.loads(scoring.FLOORS.read_text(encoding="utf-8"))
    assert floors[name]["from"].endswith(COMMITTED[name])
    assert "both" in floors[name]["by"]["source"]
    assert check_floors(_committed(name), floors) == []


def test_write_floors_reproduces_the_committed_file(monkeypatch, tmp_path, capsys):
    out = tmp_path / "floors.json"
    monkeypatch.setattr(scoring, "FLOORS", out)
    paths = [str(scoring.RESULTS / COMMITTED[name]) for name in ("keyword", "unified-hash-64")]
    assert scoring.main(["--write-floors", *paths]) == 0
    assert out.read_bytes() == (Path(scoring.__file__).parent / "floors.json").read_bytes()


# -- the floors file --------------------------------------------------------------------------------

def test_floors_follow_the_documented_rule_from_the_committed_results():
    floors = json.loads(scoring.FLOORS.read_text(encoding="utf-8"))
    entries = {k: v for k, v in floors.items() if not k.startswith("_")}
    assert set(entries) == {"keyword", "unified-hash-64"}
    for name, entry in entries.items():
        result = json.loads((schema.REPO_ROOT / entry["from"]).read_text(encoding="utf-8"))
        assert result["label"] == name and result["split"] == "all"
        expected = floors_from_result(result)
        assert {m: entry[m] for m in scoring.GATED} == {m: expected[m] for m in scoring.GATED}
        assert entry["by"] == expected["by"]
        assert set(entry["by"]["source"]) == {"both"}
        assert entry["margin"] == scoring.FLOOR_MARGIN


# -- the gate on the real set ------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["keyword", "unified-hash-64"])
def test_todays_search_passes_the_gate(results, name):
    floors = json.loads(scoring.FLOORS.read_text(encoding="utf-8"))
    assert check_floors(results[name], floors) == []


def test_the_gate_fails_a_searcher_that_returns_nothing(capsys):
    result = scoring.run(EmptySearcher())
    assert result["overall"]["mrr"] == 0.0
    assert scoring.main(["--searcher", "empty", "--floor", "--floor-of", "keyword"]) == 1
    err = capsys.readouterr().err
    assert "FAIL: retrieval eval gate" in err
    assert "mrr = 0.0000 is below the floor 0.66" in err      # the floor bites, not a missing entry
    assert scoring.main(["--searcher", "empty", "--floor"]) == 1  # and a run with no floor never passes


def test_the_gate_fails_a_searcher_that_returns_the_wrong_records(keyword):
    class Reversed:
        name, embedder = "keyword", None

        def search(self, text, k):
            return list(reversed(keyword.search(text, 50)))[:k]   # the worst of the top 50 first

        reference, record_counts = keyword.reference, keyword.record_counts

    floors = json.loads(scoring.FLOORS.read_text(encoding="utf-8"))
    assert check_floors(scoring.run(Reversed()), floors)
