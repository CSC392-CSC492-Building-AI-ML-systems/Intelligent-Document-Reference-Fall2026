"""KAN-67 results envelope and table: every matrix config has a results file that matches it, blocked rows are
recorded rather than missing, and the table in docs/KAN-12-flywheel.md is generated from the files."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.flywheel import config as C
from evals.flywheel import results as R
from evals.flywheel import results_table as RT

REPO = Path(__file__).resolve().parents[3]
CONFIGS = REPO / "evals" / "flywheel" / "configs"
RESULTS = REPO / "evals" / "results" / "flywheel"
OK = {"schema": R.RESULT_SCHEMA, "run_id": "r", "kind": "sft", "run_type": "gpu", "counts_as_result": True,
      "status": "completed", "base_model": "m", "config_sha256": "0" * 64, "dataset": {}, "split": "dev",
      "score": {"mean_macro_f1": 0.5}, "git": {}, "date": "d"}


def test_every_config_has_a_results_file_with_its_hash():
    """The experiment matrix has no silent rows: each config was run, failed, or is recorded as blocked."""
    for path in sorted(CONFIGS.glob("*.yaml")):
        cfg = C.load(path)
        f = RESULTS / f"{cfg['run_id']}.json"
        assert f.is_file(), f"{path.name}: no {f.name} (run it, or record it with python -m evals.flywheel.results blocked)"
        doc = json.loads(f.read_text(encoding="utf-8"))
        assert R.validate(doc) == [], f.name
        assert doc["config_sha256"] == C.sha256(cfg), f"{f.name} was written by a different version of {path.name}"
        assert doc["kind"] == cfg["kind"] and doc["base_model"] == cfg["base_model"]


def test_the_design_doc_table_is_generated_from_the_files():
    assert RT.main(["--check"]) == 0, "run python -m evals.flywheel.results_table --write"


def test_blocked_and_failed_rows_render_with_their_reason(tmp_path):
    for doc in ({**OK, "run_id": "a", "status": "failed", "score": None, "reason": "OOM | on step 3"},
                {**OK, "run_id": "b", "status": "blocked-no-teacher", "score": None, "counts_as_result": False,
                 "reason": "D-TEACHER pending"},
                {**OK, "run_id": "c", "run_type": "cpu-smoke", "counts_as_result": False, "kind": "dpo",
                 "pairs": {"source": "gold-vs-rules", "n_human_corrected": 0, "n_gold_vs_rules": 5, "n_used": 5}}):
        R.write(tmp_path / f"{doc['run_id']}.json", doc)
    docs, errs = RT.load(tmp_path)
    table = RT.render(docs)
    assert errs == [] and len(table.splitlines()) == 5
    assert "OOM / on step 3" in table and "D-TEACHER pending" in table and "5 pairs (0 corrected, 5 gold-vs-rules)" in table
    assert "| `c` | dpo | smoke | completed | no |" in table


def test_an_invalid_file_fails_the_check(tmp_path, capsys):
    (tmp_path / "x.json").write_text(json.dumps({**OK, "run_id": "x", "prompt": "text"}), encoding="utf-8")
    (tmp_path / "y.json").write_text(json.dumps({**OK, "run_id": "not-y"}), encoding="utf-8")
    doc = tmp_path / "doc.md"
    doc.write_text(f"a\n{RT.BEGIN}\n{RT.END}\nb\n", encoding="utf-8")
    assert RT.main(["--write", "--results", str(tmp_path), "--doc", str(doc)]) == 1
    err = capsys.readouterr().err
    assert "x.json" in err and "y.json" in err
    assert doc.read_text(encoding="utf-8").startswith(f"a\n{RT.BEGIN}\n| run |")


def test_a_hand_edited_table_fails_the_check(tmp_path):
    R.write(tmp_path / "r.json", OK)
    doc = tmp_path / "doc.md"
    doc.write_text(f"{RT.BEGIN}\n{RT.render(RT.load(tmp_path)[0])}{RT.END}\n", encoding="utf-8")
    assert RT.main(["--check", "--results", str(tmp_path), "--doc", str(doc)]) == 0
    doc.write_text(doc.read_text(encoding="utf-8").replace("0.500", "0.900"), encoding="utf-8")
    assert RT.main(["--check", "--results", str(tmp_path), "--doc", str(doc)]) == 1


@pytest.mark.parametrize("over,msg", [
    ({"status": "blocked-no-gpu", "score": None, "counts_as_result": False}, "a blocked run needs a reason"),
    ({"status": "blocked-no-gpu", "reason": "x", "counts_as_result": True, "score": None}, "never counts"),
    ({"status": "blocked-no-gpu", "reason": "x", "counts_as_result": False}, "no score"),
    ({"kind": "rlhf"}, "kind 'rlhf'"),
    ({"status": "running"}, "status 'running'"),
    ({"teacher": {"prompt": "x"}}, "teacher: unknown key 'prompt'"),
    ({"pairs": {"chosen": "x"}}, "pairs: unknown key 'chosen'"),
])
def test_the_envelope_refuses(over, msg):
    assert any(msg in e for e in R.validate({**OK, **over})), R.validate({**OK, **over})


def test_blocked_cli_writes_a_valid_file_and_never_overwrites_a_completed_run(tmp_path, capsys):
    out = tmp_path / "rat_v0.json"
    argv = ["blocked", "--config", str(CONFIGS / "rat_v0.yaml"), "--status", "blocked-no-teacher",
            "--reason", "D-TEACHER pending", "--results", str(out)]
    assert R.main(argv) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert R.validate(doc) == [] and doc["kind"] == "sft-rationale" and doc["score"] is None
    R.write(out, {**OK, "run_id": "rat_v0"})
    assert R.main(argv) == 2 and "completed" in capsys.readouterr().err
