"""KAN-68 selection rule (docs/KAN-12-flywheel.md section 14) on synthetic results files.

Every results file, floor and margin below is made up for the test and written to tmp_path. None of it is a model
result. The margins are filled into a copy of the real evals/rules.json, which is then frozen in tmp_path only.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.bench import rules as BR
from evals.flywheel import config as C
from evals.flywheel import results as R
from evals.flywheel import select_candidate as S

REPO = Path(__file__).resolve().parents[3]
FLOOR = {"mean_macro_f1": 0.60, "tool_macro_f1": 0.60, "result_macro_f1": 0.60, "mistake_macro_f1": 0.60}
MARGIN = 0.10
DEV = "d" * 64


@pytest.fixture
def env(tmp_path):
    """A results folder, a configs folder and a frozen rules file, all in tmp_path."""
    results, configs = tmp_path / "results", tmp_path / "configs"
    results.mkdir()
    configs.mkdir()
    floor = tmp_path / "floor.json"
    floor.write_text(json.dumps({"candidate_id": "model1.rule_v1", "split": "dev", "metrics": {"tags": FLOOR}}),
                     encoding="utf-8")
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps(frozen_rules(floor)), encoding="utf-8")
    return {"results": results, "configs": configs, "rules": rules, "tmp": tmp_path}


def frozen_rules(floor: Path, margin: float = MARGIN) -> dict:
    doc = json.loads((REPO / "evals" / "rules.json").read_text(encoding="utf-8"))
    for name, slot in list(doc["parameters"].items()):
        # Every margin here is the test's own, including the ones recorded in the real file on 2026-11-25,
        # so these tests do not depend on (or move with) the team's numbers.
        if isinstance(slot, dict) and (slot.get(BR.UNSET_KEY) or "value" in slot):
            doc["parameters"][name] = {"name": name, "units": slot["units"], "value": margin,
                                       "agreed_on": "2026-01-01", "agreed_by": ["TEST - not a real agreement"]}
    for spec in doc["floor"]["candidates"]:
        spec["source"] = f"{floor}#{spec['candidate_id']}"
    doc["floor"]["measured_on"] = "TEST data, not real"
    for d in doc["decisions_required"]:
        d["status"] = "resolved"
    return BR.freeze(doc, at_commit="0" * 40, on="2026-01-01", signed_off_by=["TEST"])


def add_run(env, run_id: str, mean: float, *, fields: float | None = None, **over) -> dict:
    """Write a config and a results file for one run. ``over`` replaces top-level results keys."""
    kind = over.get("kind", "sft")
    cfg_raw = {"run_id": run_id, "run_type": over.get("run_type", "gpu"), "kind": kind, "base_model": "org/model-1b",
               "revision": "a" * 40}
    (env["configs"] / f"{run_id}.yaml").write_text(json.dumps(cfg_raw), encoding="utf-8")  # JSON is valid YAML
    cfg = C.check(cfg_raw)
    f = mean if fields is None else fields
    doc = {
        "schema": R.RESULT_SCHEMA, "run_id": run_id, "kind": kind, "run_type": "gpu", "counts_as_result": True,
        "status": "completed", "reason": None, "base_model": "org/model-1b", "revision": "a" * 40,
        "config_sha256": C.sha256(cfg), "split": "dev", "date": "2026-01-01T00:00:00Z",
        "dataset": {"manifest_sha256": "m" * 64, "train_sha256": "t" * 64, "dev_sha256": DEV, "n_dev": 9,
                    "redaction_versions": ["scrub-v1"]},
        "score": {"mean_macro_f1": mean, "tool_macro_f1": f, "result_macro_f1": f, "mistake_macro_f1": f,
                  "n_events": 9, "scorer": S.SCORER},
        "training": {"total_params": 1_500_000_000, "steps": 100},
        "adapter": {"location": "hub", "hub_repo": f"team/{run_id}", "sha256": "w" * 64},
        "git": {"sha": "c" * 40, "dirty": False},
    }
    doc.update(over)
    (env["results"] / f"{run_id}.json").write_text(json.dumps(doc), encoding="utf-8")
    return doc


def run(env, *flags: str) -> int:
    return S.main(["--results", str(env["results"]), "--configs", str(env["configs"]), "--rules", str(env["rules"]),
                   "--doc", str(env["tmp"] / "CANDIDATE.md"), "--final-audit", str(env["tmp"] / "final_audit.json"),
                   *flags])


def select(env) -> dict:
    return S.select(env["results"], env["rules"], env["configs"], env["tmp"] / "final_audit.json")


def row(sel: dict, run_id: str) -> dict:
    return next(r for r in sel["runs_compared"] if r["run_id"] == run_id)


def test_a_run_that_beats_the_floor_by_the_margin_is_chosen(env):
    add_run(env, "good", 0.80)
    add_run(env, "inside_margin", 0.65)
    sel = select(env)
    assert sel["outcome"] == "chosen" and sel["candidate"]["id"] == "good"
    assert sel["candidate"]["adapter_hf_id"] == "team/good" and sel["candidate"]["config_path"] == "good.yaml"
    assert row(sel, "inside_margin")["reasons"] == ["fails the dev gate: " + ", ".join(sel["gate"]["rules"])]
    assert sel["gate"]["floor_dev"]["tags.mean_macro_f1"] == pytest.approx(0.60)
    assert run(env) == 0


def test_a_collapsed_field_fails_even_with_a_good_mean(env):
    add_run(env, "lopsided", 0.90, fields=0.65)
    sel = select(env)
    assert sel["outcome"] == "no-eligible-candidate"
    assert "no eligible run passes the dev gate" in sel["reasons"][0]
    assert "tags.tool_macro_f1.dev" in row(sel, "lopsided")["reasons"][0]
    assert run(env) == 2


def test_nothing_passes_so_nothing_is_chosen_and_there_is_no_fallback(env):
    add_run(env, "weak", 0.62)
    sel = select(env)
    assert sel["outcome"] == "no-eligible-candidate" and sel["candidate"] is None


def test_smoke_runs_are_never_chosen_whatever_their_score(env):
    add_run(env, "smoke", 0.99, run_type="cpu-smoke", counts_as_result=False)
    sel = select(env)
    assert sel["outcome"] == "no-eligible-candidate"
    assert "cpu-smoke run: a plumbing check, never a candidate" in row(sel, "smoke")["reasons"]
    assert sel["reasons"][0].startswith("none of the 1 results files is eligible")


def test_a_run_scored_on_test_is_disqualified(env):
    add_run(env, "peeked", 0.95, split="test")
    add_run(env, "honest", 0.80)
    sel = select(env)
    assert sel["candidate"]["id"] == "honest"
    peeked = row(sel, "peeked")
    assert not peeked["eligible"] and any("split 'test'" in r for r in peeked["reasons"])


def test_a_tie_needs_a_human_decision(env):
    add_run(env, "a", 0.80)
    add_run(env, "b", 0.80)
    sel = select(env)
    assert sel["outcome"] == "tie" and sel["candidate"] is None and "DECISIONS.md" in sel["reasons"][0]
    assert run(env) == 1


def test_bootstrap_only_and_underpowered_dpo_is_not_eligible(env):
    add_run(env, "dpo_boot", 0.90, kind="dpo",
            pairs={"source": "corrections+gold-vs-rules", "n_human_corrected": 0, "n_gold_vs_rules": 12, "n_used": 12})
    sel = select(env)
    why = row(sel, "dpo_boot")["reasons"]
    assert "DPO pairs are gold-vs-rules bootstrap only (0 human corrections)" in why
    assert any(r.startswith("underpowered: 12 pairs") for r in why)
    assert sel["candidate"] is None


def test_stand_in_teacher_synthetic_data_and_missing_weights_are_not_eligible(env):
    add_run(env, "distil", 0.90, kind="distill", teacher={"model": "rules-v2", "stand_in": True},
            dataset={"dev_sha256": DEV, "redaction_versions": ["synthetic"]}, adapter={"location": "local"})
    why = row(select(env), "distil")["reasons"]
    assert "teacher is a stand-in, not an approved teacher" in why
    assert "scored on synthetic sessions, not on the real dev split" in why
    assert any(r.startswith("adapter.hub_repo not set") for r in why)


def test_settings_must_match_the_saved_config_and_the_size_limit(env):
    add_run(env, "drifted", 0.90, config_sha256="0" * 64, revision=None,
            training={"total_params": 20_000_000_000}, git={"sha": "c" * 40, "dirty": True})
    add_run(env, "orphan", 0.90)
    (env["configs"] / "orphan.yaml").unlink()
    sel = select(env)
    why = row(sel, "drifted")["reasons"]
    assert "config_sha256 does not match drifted.yaml as committed now" in why
    assert "base model revision is not pinned" in why
    assert "20000000000 parameters is above the 16B limit" in why
    assert any("git.dirty" in r for r in why)
    assert row(sel, "orphan")["reasons"] == ["no config with run_id 'orphan' in evals/flywheel/configs/"]


def test_blocked_rows_report_their_reason(env):
    add_run(env, "sft_v0", 0.0, status="blocked-no-gpu", counts_as_result=False, score=None, reason="D-GPU pending")
    assert row(select(env), "sft_v0")["reasons"] == ["status blocked-no-gpu: D-GPU pending"]


def test_runs_on_different_dev_sets_are_not_compared(env):
    add_run(env, "a", 0.80)
    add_run(env, "b", 0.70, dataset={"dev_sha256": "e" * 64, "redaction_versions": []})
    sel = select(env)
    assert sel["outcome"] == "no-eligible-candidate"
    assert sel["reasons"][0].startswith("eligible runs exist but the dev gate cannot run yet")
    assert any("2 different dev sets" in r for r in sel["reasons"])


def test_an_unfrozen_rules_file_names_no_candidate(env):
    add_run(env, "good", 0.95)
    env["rules"].write_text((REPO / "evals" / "rules.json").read_text(encoding="utf-8"), encoding="utf-8")
    sel = select(env)
    assert sel["outcome"] == "no-eligible-candidate" and row(sel, "good")["eligible"]
    assert any("is not frozen" in r for r in sel["reasons"])
    assert any("floor.measured_on is unset" in r for r in sel["reasons"])
    # the tag margins were signed on 2026-11-25, so they are no longer listed as missing
    assert not any("tags.mean_macro_f1.margin is unset" in r for r in sel["reasons"])


def test_a_margin_the_dev_split_cannot_resolve_is_flagged(env):
    env["rules"].write_text(json.dumps(frozen_rules(env["tmp"] / "floor.json", margin=0.02)), encoding="utf-8")
    add_run(env, "good", 0.80)
    sel = select(env)
    assert sel["outcome"] == "chosen" and any("cannot resolve" in w for w in sel["warnings"])


def test_test_split_scored_follows_the_final_audit_file(env):
    add_run(env, "good", 0.80)
    assert select(env)["audit"]["test_split_scored"] is False
    (env["tmp"] / "final_audit.json").write_text("{}", encoding="utf-8")
    assert select(env)["audit"]["test_split_scored"] is True


def test_write_then_check_round_trips_and_the_table_skips_candidate_json(env):
    from evals.flywheel import results_table as RT

    add_run(env, "good", 0.80)
    (env["tmp"] / "CANDIDATE.md").write_text(f"head\n{S.BEGIN}\n{S.END}\ntail\n", encoding="utf-8")
    assert run(env, "--write") == 0
    assert run(env, "--check") == 0
    assert "`good` is the candidate" in (env["tmp"] / "CANDIDATE.md").read_text(encoding="utf-8")
    docs, errs = RT.load(env["results"])
    assert errs == [] and [d["run_id"] for d in docs] == ["good"]
    add_run(env, "better", 0.90)
    assert run(env, "--check") == 1


def test_the_committed_record_is_up_to_date():
    """candidate.json and CANDIDATE.md match the committed results files. While the matrix has only smoke runs
    and blocked rows (18 Nov 2026) the record names no candidate and says why; smoke runs are never eligible."""
    assert S.main(["--check"]) == 0, "run python -m evals.flywheel.select_candidate --write"
    sel = json.loads(S.OUT_JSON.read_text(encoding="utf-8"))
    assert not any(r["eligible"] for r in sel["runs_compared"] if r["run_type"] == "cpu-smoke")
    if sel["candidate"] is None:
        assert sel["outcome"] != "chosen" and sel["reasons"]
    else:
        assert row(sel, sel["candidate"]["id"])["eligible"]


def test_the_selection_never_changes_the_runs_it_reads(env):
    add_run(env, "good", 0.80)
    before = {f.name: f.read_bytes() for f in env["results"].iterdir()}
    select(env)
    assert {f.name: f.read_bytes() for f in env["results"].iterdir()} == before
