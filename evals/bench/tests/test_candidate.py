"""The harness feeds the pass rules (KAN-141): a `run` becomes a candidate file that `compare` gates."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from evals.bench import compare as C
from evals.bench import rules as R
from evals.bench.candidate import to_candidate
from evals.bench.runner import run

from .test_compare import FIXTURES, frozen_rules  # noqa: F401  (pytest fixture)

REPO = Path(__file__).resolve().parents[3]
GOLD = REPO / "data" / "samples" / "schema_v1_sessions"


def bench(*args, cwd=REPO):
    return subprocess.run([sys.executable, "-m", "evals.bench", *map(str, args)], capture_output=True, text=True,
                          cwd=cwd)


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    out = tmp_path_factory.mktemp("runs")
    for model in ("rules", "replay"):
        r = bench("baseline", "--gold", GOLD, "--out", out / model, "--model", model)
        assert r.returncode == 0, r.stderr
    return out


def test_a_run_is_a_valid_candidate_with_the_catalog_metric_ids(runs):
    cand = to_candidate(run(GOLD, runs / "replay"), GOLD, runs / "replay", candidate_id="replay")
    C.validate_candidate(cand)
    catalog = json.loads((REPO / "evals" / "rules.json").read_text(encoding="utf-8"))["metrics"]
    flat = R.flatten_metrics(cand["metrics"])
    assert set(flat) <= set(catalog)
    assert {"tags.mean_macro_f1", "tags.mistake_macro_f1", "model0.boundary_f1"} <= set(flat)
    assert flat["tags.mean_macro_f1"] == 1.0  # replaying the recorded replies reproduces the gold tags


def test_only_evaluated_tasks_are_reported(runs):
    cand = to_candidate(run(GOLD, runs / "replay", tasks=("segmentation",)), GOLD, runs / "replay",
                        candidate_id="seg")
    assert set(cand["metrics"]) == {"model0"}


def test_the_cli_writes_the_candidate_and_compare_reads_it(runs, tmp_path):
    out = tmp_path / "floor.json"
    r = bench("run", "--gold", GOLD, "--pred", runs / "rules", "--candidate-out", out,
              "--candidate-id", "model1.rule_v1", "--kind", "rule-floor")
    assert r.returncode == 0, r.stderr
    assert json.loads(out.read_text(encoding="utf-8"))["candidate_id"] == "model1.rule_v1"
    r = bench("compare", "--rules", REPO / "evals" / "rules.json", "--candidate", out)
    assert r.returncode == 0, r.stderr
    assert "mode **report**" in r.stdout  # rules.json is still a draft, so it reports and never gates
    assert bench("run", "--gold", GOLD, "--pred", runs / "rules", "--candidate-out", out).returncode == 2


def test_frozen_rules_gate_a_harness_run_against_the_harness_floor(runs, frozen_rules):  # noqa: F811
    floor = to_candidate(run(GOLD, runs / "rules"), GOLD, runs / "rules", candidate_id="model1.rule_v1",
                         kind="rule-floor")
    model = to_candidate(run(GOLD, runs / "replay"), GOLD, runs / "replay", candidate_id="replay", kind="prompt")
    seg_floor = C.load_candidate(FIXTURES / "fixture_floor_model0.json")
    report = C.compare([floor, seg_floor, model], frozen_rules, mode="gate", now="2026-01-01T00:00:00+00:00")
    row = next(r for r in report["candidates"] if r["candidate_id"] == "replay")
    status = {c["rule_id"]: c["status"] for c in row["checks"]}
    assert status["tags.mean_macro_f1.dev"] == R.PASS  # 1.0 against the rule tagger's floor plus the margin
    assert status["model0.windowdiff.dev"] == R.NA  # not computed yet (KAN-61): visible, and not a pass
    assert row["verdict"] == R.FAIL
