"""The retrieval eval gate (KAN-72): floors from the first committed KAN-71 results.

    python -m evals.retrieval.score --searcher keyword --floor          # what CI runs
    python -m pytest evals/retrieval -q

The floors are the committed results' overall numbers minus a margin (docs/KAN-13-retrieval-eval.md,
"The CI gate"). These tests hold the rule to the file, and prove the gate both passes today's search
and fails broken ones: a searcher that returns nothing, and one that returns the wrong records first.
"""
import json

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
