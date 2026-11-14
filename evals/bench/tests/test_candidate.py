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


# --- review round 6 (R6-reconcile-1, 2 and 5) -------------------------------------------------------------

from contracts import dumps_session, loads_session, validate_session  # noqa: E402
from evals.bench.candidate import tag_scores  # noqa: E402

NGINX = GOLD / "mock-nginx-port.events.jsonl"


def _one_session(folder: Path, header: dict, events: list[dict]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / NGINX.name).write_text(dumps_session(header, events), encoding="utf-8")
    return folder


def test_identical_gold_and_predictions_score_1_when_a_command_and_its_edit_are_both_annotated(tmp_path):
    # R6-reconcile-1: the edit f5's annotation maps to its command's idx, so annotating the command c4 as
    # well gave two gold rows for one key, and the same folder scored 0.7749 against itself.
    h, evs = loads_session(NGINX.read_text(encoding="utf-8"))
    f5 = next(e for e in evs if e["id"] == "f5")
    on_edit = next(e for e in evs if e["type"] == "annotation" and e["target"] == "f5")
    on_cmd = {**on_edit, "id": "a_cmd_extra", "target": f5["command_id"], "tool": "sed", "result": "success",
              "mistake": "none"}
    on_cmd.pop("mistake_note", None)
    evs = evs + [on_cmd]
    assert validate_session(h, evs) == []
    d = _one_session(tmp_path / "s", h, evs)
    assert tag_scores(d, d)["mean_macro_f1"] == 1.0


def test_the_mistake_field_is_scored_as_the_category_not_as_yes_no(tmp_path):
    # R6-reconcile-5 (mutation M3): gold and replay are identical elsewhere, so a yes/no scorer also gave 1.0.
    h, evs = loads_session(NGINX.read_text(encoding="utf-8"))
    assert any(e["type"] == "annotation" and e.get("mistake") == "typo" for e in evs)
    wrong_kind = [dict(e, mistake="permission") if e["type"] == "annotation" and e.get("mistake") == "typo" else e
                  for e in evs]
    s = tag_scores(_one_session(tmp_path / "gold", h, evs), _one_session(tmp_path / "pred", h, wrong_kind))
    assert s["tool_macro_f1"] == 1.0 and s["result_macro_f1"] == 1.0
    assert s["mistake_macro_f1"] < 1.0  # a mistake of the wrong kind is a wrong answer


def test_boundary_f1_is_the_runners_segmentation_f1(runs):
    # R6-reconcile-5 (mutation M5): both baselines segment perfectly, so a hardcoded 1.0 went unnoticed.
    report = run(GOLD, runs / "replay")
    report["segmentation"] = {**report["segmentation"], "f1": 0.4321}
    cand = to_candidate(report, GOLD, runs / "replay", candidate_id="seg")
    assert cand["metrics"]["model0"]["boundary_f1"] == 0.4321


def test_the_candidate_records_its_gold_and_compare_refuses_a_different_gold(runs, frozen_rules, tmp_path):  # noqa: F811
    # R6-reconcile-2: the rule tagger scored on one easy session "beat" its own floor measured on all six.
    floor = to_candidate(run(GOLD, runs / "rules"), GOLD, runs / "rules", candidate_id="model1.rule_v1",
                         kind="rule-floor")
    easy_gold = _one_session(tmp_path / "gold", *loads_session(NGINX.read_text(encoding="utf-8")))
    easy_pred = tmp_path / "pred"
    easy_pred.mkdir()
    (easy_pred / NGINX.name).write_bytes((runs / "rules" / NGINX.name).read_bytes())
    easy = to_candidate(run(easy_gold, easy_pred), easy_gold, easy_pred, candidate_id="subset", kind="prompt")
    assert floor["gold_sha256"] and easy["gold_sha256"] and floor["gold_sha256"] != easy["gold_sha256"]
    C.validate_candidate(easy)
    seg_floor = C.load_candidate(FIXTURES / "fixture_floor_model0.json")
    with pytest.raises(C.CandidateError, match="different gold data"):
        C.compare([floor, seg_floor, easy], frozen_rules, mode="gate")

    # Without the hash (an older file), the session and event counts still have to agree.
    for c in (floor, easy):
        del c["gold_sha256"]
    with pytest.raises(C.CandidateError, match="different amounts of gold data"):
        C.compare([floor, seg_floor, easy], frozen_rules, mode="gate")

    # The same gold under every row still compares, and says when a row could only be checked by counts.
    same = to_candidate(run(GOLD, runs / "replay"), GOLD, runs / "replay", candidate_id="replay", kind="prompt")
    report = C.compare([floor, seg_floor, same], frozen_rules, mode="gate", now="2026-01-01T00:00:00+00:00")
    assert any("model1.rule_v1" in w and "no gold_sha256" in w for w in report["warnings"])
