"""What the handover cites from the retrieval eval (KAN-71, KAN-72; evidence for KAN-88 and KAN-96).

    python -m pytest evals/retrieval -q          # from the repo root

* MRR@5, the cut-off KAN-17's document target is stated at, on hand-made rankings.
* KAN-88: the document queries checked against KAN-17's targets, which must be the numbers
  knowledge/idr/eval.py carries.
* KAN-96: the scorer's ``unified`` adapter ranks exactly what the MCP ``search`` tool returns, through a
  real MCP client, on every query of the set, the mixed-source ones included. In memory, HashEmbedder,
  no model, no network.
* The newest committed result for each gated searcher is the one floors.json is derived from.
"""
import ast
import asyncio
import json

import pytest

from retrieval import schema
from retrieval import score as scoring
from retrieval.score import aggregate, check_targets, make_searcher, score_query

IDR_EVAL = schema.REPO_ROOT / "knowledge" / "idr" / "eval.py"


def query(expected, also=(), **fields):
    q = {"id": "q999", "kind": "document", "source": "document", "difficulty": "verbatim", "split": "dev",
         "family": "f", "query": "x", "expected": list(expected), "also_relevant": list(also)}
    q.update(fields)
    return q


# -- MRR@5 ----------------------------------------------------------------------------------------

def test_mrr_at_5_counts_only_a_first_hit_in_the_top_five():
    at_five = score_query(query(["evt_a"]), ["evt_x1", "evt_x2", "evt_x3", "evt_x4", "evt_a"])
    at_six = score_query(query(["evt_a"]), ["evt_x1", "evt_x2", "evt_x3", "evt_x4", "evt_x5", "evt_a"])
    assert at_five["rr"] == at_five["rr@5"] == pytest.approx(1 / 5)
    assert at_six["rr"] == pytest.approx(1 / 6) and at_six["rr@5"] == 0.0
    assert score_query(query(["evt_a"]), [])["rr@5"] == 0.0


def test_aggregate_reports_mrr_at_5():
    rows = [score_query(query(["evt_a"]), ["evt_a"]),
            score_query(query(["evt_a"]), [f"evt_x{i}" for i in range(6)] + ["evt_a"])]
    m = aggregate(rows)
    assert m["mrr"] == pytest.approx((1 + 1 / 7) / 2)
    assert m["mrr@5"] == pytest.approx(1 / 2)
    assert aggregate([])["mrr@5"] == 0.0


# -- KAN-88: the document targets ------------------------------------------------------------------

def _idr_targets() -> dict:
    """RECALL_AT_5, MRR_AT_5 from knowledge/idr/eval.py, read without importing it (it imports the embedders)."""
    for node in ast.parse(IDR_EVAL.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Tuple):
            names = [t.id for t in node.targets[0].elts]
            if names == ["RECALL_AT_5", "MRR_AT_5"]:
                recall, mrr = ast.literal_eval(node.value)
                return {"recall@5": recall, "mrr@5": mrr}
    raise AssertionError(f"RECALL_AT_5, MRR_AT_5 not found in {IDR_EVAL}")


def test_document_targets_are_the_ones_kan_17_proposed():
    assert scoring.DOCUMENT_TARGETS == _idr_targets()


def _result(document_metrics):
    return {"split": "all", "by": {"source": {"document": {"n": 30, **document_metrics}}}}


def test_check_targets():
    met, line = check_targets(_result({"recall@5": 0.80, "mrr@5": 0.65}))
    assert met and line.endswith(": met") and "recall@5 0.80 >= 0.80" in line
    met, line = check_targets(_result({"recall@5": 0.7999, "mrr@5": 0.65}))
    assert not met and "recall@5 0.80 < 0.80" in line and line.endswith("NOT met")
    met, line = check_targets({"split": "test", "by": {"source": {}}})
    assert not met and "no `document` queries" in line


# -- on the real set ------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def unified():
    pytest.importorskip("sqlite_vec", reason="the hybrid path needs sqlite-vec: pip install -r knowledge/requirements.txt")
    return make_searcher("unified", "hash")


def test_the_cli_prints_the_document_targets(capsys):
    assert scoring.main(["--searcher", "keyword", "--targets", "--by", "source"]) == 0
    out = capsys.readouterr().out
    assert "KAN-88 targets on the 30 `document` queries" in out and "| `both` |" in out


def test_the_kan_88_target_check_is_computed_and_reported_on_the_unified_search(unified):
    """KAN-88's evidence: the targets are reported, not gated (the CI floors are the gate), so this checks
    the report -- each target's value is there and the met flag agrees with the numbers -- not that the
    proposed targets are reached."""
    result = scoring.run(unified)
    met, line = check_targets(result)
    field, name = scoring.TARGET_SLICE
    m = result["by"][field][name]
    assert m["n"] > 0 and f"on the {m['n']} `{name}` queries" in line
    for metric, target in scoring.DOCUMENT_TARGETS.items():
        assert 0.0 <= m[metric] <= 1.0
        assert f"{metric} {m[metric]:.2f} {'>=' if m[metric] >= target else '<'} {target:.2f}" in line
    assert met == all(m[metric] >= t for metric, t in scoring.DOCUMENT_TARGETS.items())
    assert line.endswith(": met" if met else ": NOT met")


def test_the_adapter_ranks_what_the_mcp_search_tool_returns(unified):
    """KAN-96: the number the eval reports is the endpoint's, not a re-implementation of it."""
    pytest.importorskip("mcp")
    from mcp import Client
    from agent.server import build_server

    queries = schema.load_queries()
    assert {q["source"] for q in queries} == {"session", "document", "both"}

    async def ask_all():
        async with Client(build_server(unified.knowledge)) as client:
            return [await client.call_tool("search", {"query": q["query"], "k": scoring.DEPTH}) for q in queries]

    for q, result in zip(queries, asyncio.run(ask_all())):
        assert not result.is_error, q["id"]
        via_mcp = [hit["record_id"] for hit in result.structured_content["result"]]
        assert via_mcp == unified.search(q["query"], scoring.DEPTH), q["id"]


def test_floors_come_from_the_newest_committed_results():
    floors = json.loads(scoring.FLOORS.read_text(encoding="utf-8"))
    for name, entry in floors.items():
        if name.startswith("_"):
            continue
        newest = sorted(scoring.RESULTS.glob(f"*-{name}.json"))[-1]
        assert entry["from"] == newest.relative_to(schema.REPO_ROOT).as_posix(), name
