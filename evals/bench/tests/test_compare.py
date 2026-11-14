"""Tests for the candidate comparison (KAN-64).

The candidates are the hand-written fixtures in ``fixtures/`` - see that folder's
README. Nothing here is model output.
"""

from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path

import pytest

from evals.bench import compare as C
from evals.bench import rules as R

from .test_rules import (  # fixture margins and helpers, clearly labelled there
    FIXTURE_MARGINS,
    RULES_PATH,
    REPO_ROOT,
    fill_parameters,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
NOW = "2026-01-01T00:00:00+00:00"

FLOORS = ["fixture_floor_tags.json", "fixture_floor_model0.json"]


def cand(name: str) -> dict:
    return C.load_candidate(FIXTURES / name)


def candidates(*names: str) -> list[dict]:
    return [cand(n) for n in (*FLOORS, *names)]


@pytest.fixture
def draft_rules() -> R.RuleSet:
    """The committed rules file: a mechanism with every threshold still unset."""
    return R.load_rules(RULES_PATH, require_complete=False)


@pytest.fixture
def frozen_rules(tmp_path) -> R.RuleSet:
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True
    )
    if head.returncode != 0:
        pytest.skip("not a git checkout, so a freeze commit cannot be referenced")
    raw = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    doc = R.freeze(
        fill_parameters(raw, FIXTURE_MARGINS),
        at_commit=head.stdout.strip(),
        on="2026-01-01",
        signed_off_by=["FIXTURE"],
    )
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return R.load_rules(path)


# --------------------------------------------------------------------------- #
# report mode: before the rules are frozen, no pass marks and no winner
# --------------------------------------------------------------------------- #


def test_report_mode_shows_deltas_but_refuses_to_name_a_winner(draft_rules):
    report = C.compare(
        candidates("fixture_candidate_better.json", "fixture_candidate_worse.json"),
        draft_rules,
        now=NOW,
    )
    assert report["mode"] == "report"
    assert report["recommended_candidate"] is None
    assert "tuned to" in report["recommendation_reason"]
    better = next(r for r in report["candidates"] if r["candidate_id"] == "fixture.better")
    assert better["floor_delta"]["tags.mean_macro_f1"] == pytest.approx(0.2)
    assert better["verdict"] == "ungated"
    assert better["checks"] == []
    assert report["freeze_readiness"], "report mode must say what is still open"


def test_report_mode_markdown_says_it_is_not_a_gate(draft_rules):
    md = C.render_markdown(
        C.compare(candidates("fixture_candidate_better.json"), draft_rules, now=NOW)
    )
    table = md.split("## Warnings")[0]
    assert "Not a gate" in md
    assert " ok" not in table and "FAIL" not in table  # no pass marks before the freeze
    assert "rules-v1-draft" in md


def test_gate_mode_is_refused_while_a_threshold_is_unset(draft_rules):
    with pytest.raises(R.UnsetThresholdError, match="cannot gate"):
        C.compare(candidates("fixture_candidate_better.json"), draft_rules, mode="gate", now=NOW)


# --------------------------------------------------------------------------- #
# gate mode on fixture-frozen rules
# --------------------------------------------------------------------------- #


def test_gate_mode_marks_pass_fail_and_recommends_the_passing_candidate(frozen_rules):
    report = C.compare(
        candidates("fixture_candidate_better.json", "fixture_candidate_worse.json"),
        frozen_rules,
        mode="gate",
        now=NOW,
    )
    verdicts = {r["candidate_id"]: r["verdict"] for r in report["candidates"]}
    assert verdicts["fixture.better"] == R.PASS
    assert verdicts["fixture.worse"] == R.FAIL
    assert report["recommended_candidate"] == "fixture.better"


def test_the_floor_rows_are_baselines_not_contenders(frozen_rules):
    report = C.compare(candidates(), frozen_rules, mode="gate", now=NOW)
    assert {r["verdict"] for r in report["candidates"]} == {"baseline"}
    assert report["recommended_candidate"] is None
    assert "no candidate passed" in report["recommendation_reason"]


def test_a_candidate_missing_a_metric_family_shows_na_not_a_pass(frozen_rules):
    report = C.compare(
        candidates("fixture_candidate_partial.json"), frozen_rules, mode="gate", now=NOW
    )
    row = next(r for r in report["candidates"] if r["candidate_id"] == "fixture.tags-only")
    assert row["verdict"] == R.FAIL
    md = C.render_markdown(report)
    assert "n/a" in md


def test_markdown_table_has_one_row_per_candidate_and_marks_the_floor(frozen_rules):
    report = C.compare(
        candidates("fixture_candidate_better.json", "fixture_candidate_worse.json"),
        frozen_rules,
        mode="gate",
        now=NOW,
    )
    md = C.render_markdown(report)
    body = [line for line in md.splitlines() if line.startswith("| `")]
    assert len(body) == 4
    assert "(floor)" in md
    assert "FAIL" in md and " ok" in md
    assert "fixture.better" in md


def test_the_json_report_proves_which_rules_it_used(frozen_rules):
    report = C.compare(candidates("fixture_candidate_better.json"), frozen_rules, mode="gate", now=NOW)
    R.check_provenance(report["rules"], frozen_rules)
    assert report["rules"]["frozen"] is True
    assert report["rules"]["frozen_at"]


def test_a_rules_edit_after_the_report_is_detected(frozen_rules):
    report = C.compare(candidates("fixture_candidate_better.json"), frozen_rules, mode="gate", now=NOW)
    moved = copy.deepcopy(frozen_rules)
    moved.doc["parameters"]["tags.mean_macro_f1.margin"]["value"] = 0.001
    with pytest.raises(R.FreezeViolationError):
        R.check_provenance(report["rules"], moved)


# --------------------------------------------------------------------------- #
# guards and warnings
# --------------------------------------------------------------------------- #


def test_test_split_is_refused_without_the_final_audit_flag(frozen_rules):
    rows = [c | {"split": "test"} for c in candidates("fixture_candidate_better.json")]
    with pytest.raises(R.SplitGuardError):
        C.compare(rows, frozen_rules, split="test", mode="gate", now=NOW)


def test_duplicate_prediction_hashes_are_flagged(draft_rules):
    report = C.compare(
        candidates("fixture_candidate_better.json", "fixture_candidate_duplicate.json"),
        draft_rules,
        now=NOW,
    )
    assert report["duplicate_prediction_hashes"]
    assert any("same run" in w for w in report["warnings"])


def test_fixture_candidates_are_flagged_so_they_cannot_be_published(draft_rules):
    report = C.compare(candidates("fixture_candidate_better.json"), draft_rules, now=NOW)
    assert any("FIXTURE" in w for w in report["warnings"])


def test_a_missing_floor_run_is_called_out(draft_rules):
    report = C.compare([cand("fixture_candidate_better.json")], draft_rules, now=NOW)
    assert report["floor"]["missing"] == ["model1.rule_v1", "model0.lines_v1"]
    assert not report["floor"]["resolved"]
    assert "Not a gate" in C.render_markdown(report)
    assert "No floor run" in C.render_markdown(report)


def test_candidate_files_may_not_carry_recording_text():
    bad = {
        "candidate_id": "x",
        "split": "dev",
        "metrics": {"tags": {"mean_macro_f1": 0.5}},
        "events": [{"command": "ssh prod-db-01"}],
    }
    with pytest.raises(C.CandidateError, match="recording text"):
        C.validate_candidate(bad)


def test_a_candidate_scored_on_the_wrong_split_is_rejected(draft_rules):
    rows = candidates("fixture_candidate_better.json")
    rows[-1] = rows[-1] | {"split": "test"}
    with pytest.raises(C.CandidateError, match="not 'dev'"):
        C.compare(rows, draft_rules, now=NOW)


def test_duplicate_candidate_ids_are_rejected(draft_rules):
    rows = candidates("fixture_candidate_better.json", "fixture_candidate_better.json")
    with pytest.raises(C.CandidateError, match="duplicate candidate ids"):
        C.compare(rows, draft_rules, now=NOW)


def test_no_candidates_is_an_error(draft_rules):
    with pytest.raises(C.CandidateError, match="no candidates"):
        C.compare([], draft_rules, now=NOW)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def _args(rules: Path, names: list[str], tmp_path: Path, *extra: str) -> list[str]:
    args = ["--rules", str(rules)]
    for n in (*FLOORS, *names):
        args += ["--candidate", str(FIXTURES / n)]
    return [*args, "--out-md", str(tmp_path / "c.md"), "--out-json", str(tmp_path / "c.json"), *extra]


def test_cli_writes_both_files_in_report_mode(tmp_path):
    code = C.main(_args(RULES_PATH, ["fixture_candidate_better.json"], tmp_path))
    assert code == 0
    md = (tmp_path / "c.md").read_text(encoding="utf-8")
    report = json.loads((tmp_path / "c.json").read_text(encoding="utf-8"))
    assert "Not a gate" in md
    assert report["schema"] == C.REPORT_SCHEMA
    assert report["mode"] == "report"


def test_cli_refuses_the_test_split_with_exit_code_2(tmp_path, capsys):
    code = C.main(_args(RULES_PATH, ["fixture_candidate_better.json"], tmp_path, "--split", "test"))
    assert code == 2
    assert "refusing to score the held-out test split" in capsys.readouterr().err


def test_cli_refuses_gate_mode_on_unfrozen_rules_with_exit_code_2(tmp_path, capsys):
    code = C.main(_args(RULES_PATH, ["fixture_candidate_better.json"], tmp_path, "--mode", "gate"))
    assert code == 2
    assert "cannot gate" in capsys.readouterr().err


def test_cli_exits_1_when_gating_and_nothing_passes(frozen_rules, tmp_path):
    code = C.main(_args(frozen_rules.path, ["fixture_candidate_worse.json"], tmp_path, "--mode", "gate"))
    assert code == 1


def test_cli_exits_0_when_a_candidate_passes(frozen_rules, tmp_path):
    code = C.main(_args(frozen_rules.path, ["fixture_candidate_better.json"], tmp_path, "--mode", "gate"))
    assert code == 0
    report = json.loads((tmp_path / "c.json").read_text(encoding="utf-8"))
    assert report["recommended_candidate"] == "fixture.better"
