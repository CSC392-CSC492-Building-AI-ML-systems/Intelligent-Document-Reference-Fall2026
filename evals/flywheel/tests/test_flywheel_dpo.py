"""KAN-67 DPO pieces that need no torch: pair building (corrections and the gold-vs-rules bootstrap, both inside
design rule R4), config checks, the failure paths and the CLI refusals. One real tiny run at the bottom is skipped
unless the training stack is installed and ``AUTODOCS_FLYWHEEL_MODEL`` names a local model folder."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

from artifacts.trainrec.core import TRAINED_FIELDS
from artifacts.trainrec.dataset import build
from evals.flywheel import config as C
from evals.flywheel import results as R
from evals.flywheel import train_dpo as D
from evals.flywheel import train_sft as T

REPO = Path(__file__).resolve().parents[3]
SAMPLES = REPO / "data" / "samples" / "schema_v1_sessions"
CONFIGS = REPO / "evals" / "flywheel" / "configs"


@pytest.fixture(scope="module")
def dataset(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("ds")
    build(sorted(SAMPLES.glob("*.events.jsonl")), d)
    return d


def _cfg(**over) -> dict:
    return C.check({"run_id": "d", "run_type": "cpu-smoke", "kind": "dpo", "base_model": "none/none",
                    "dpo": {"pairs": "corrections+gold-vs-rules"}, **over})


def _diff(pair: dict) -> set[str]:
    c, r = (json.loads(pair[k][0]["content"]) for k in ("chosen", "rejected"))
    assert set(c) == set(r)
    return {f for f in c if c[f] != r[f]}


# -- config ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("bad", [
    {"kind": "rl"},
    {"dpo": {"pairs": "made-up"}},
    {"dpo": {"beta": 0}},
    {"dpo": {"beta": True}},
    {"dpo": {"init_adapter": ""}},
])
def test_bad_dpo_configs_are_refused(bad):
    with pytest.raises(C.ConfigError):
        _cfg(**bad)


def test_sft_config_hash_did_not_move_when_dpo_keys_were_added():
    """KAN-66's committed smoke result must still match its config after KAN-67 added ``kind`` and ``dpo``."""
    committed = json.loads((REPO / "evals/results/flywheel/sft_smoke_cpu.json").read_text(encoding="utf-8"))
    assert C.sha256(C.load(CONFIGS / "sft_smoke_cpu.yaml")) == committed["config_sha256"]
    dpo = C.load(CONFIGS / "dpo_smoke_cpu.yaml")
    assert C.sha256(dpo) != C.sha256({**dpo, "dpo": {**dpo["dpo"], "beta": 0.2}})


def test_dpo_configs_start_from_their_sft_adapter():
    for name, sft in (("dpo_v0.yaml", "sft_v0"), ("dpo_smoke_cpu.yaml", "sft_smoke_cpu")):
        cfg = C.load(CONFIGS / name)
        assert cfg["kind"] == "dpo" and cfg["dpo"]["init_adapter"] == f"data/private/flywheel/runs/{sft}/adapter"


# -- pairs ----------------------------------------------------------------------------------------------------


def test_bootstrap_pairs_keep_the_prompt_and_gold_and_differ_in_trained_fields_only(dataset):
    sft = [json.loads(x) for x in (dataset / "sft.train.jsonl").read_text(encoding="utf-8").splitlines()]
    pairs, counts = D.gold_vs_rules(sft)
    assert pairs and len(pairs) + counts["n_rules_agree"] + counts["n_rules_no_answer"] == len(sft)
    by_id = {r["meta"]["id"]: r for r in sft}
    for p in pairs:
        row = by_id[p["meta"]["id"]]
        assert p["prompt"] == row["messages"][:-1] and p["chosen"] == [row["messages"][-1]]
        assert p["meta"]["label_source"] == "gold-vs-rules"
        assert _diff(p) and _diff(p) <= set(TRAINED_FIELDS)


def test_rows_where_the_rules_agree_with_gold_make_no_pair(dataset):
    sft = [json.loads(x) for x in (dataset / "sft.train.jsonl").read_text(encoding="utf-8").splitlines()]
    from understanding.modelio.rules import RuleAnnotator
    from understanding.streaming.annotator import parse_labels

    row = sft[0]
    said = parse_labels(RuleAnnotator().complete("annotate", [], row["messages"][-2]["content"]))
    gold = json.loads(row["messages"][-1]["content"])
    agreeing = {**row, "messages": row["messages"][:-1] + [
        {"role": "assistant", "content": json.dumps({**gold, **{f: said[f] for f in TRAINED_FIELDS}})}]}
    pairs, counts = D.gold_vs_rules([agreeing])
    assert pairs == [] and counts["n_rules_agree"] == 1


def test_corrections_only_with_no_train_corrections_is_a_clear_error(dataset):
    assert (dataset / "dpo.train.jsonl").read_text(encoding="utf-8") == ""  # the samples' one pair is in dev
    with pytest.raises(T.RunError, match="gold-vs-rules"):
        D.load_pairs(dataset, "corrections")


def test_human_pairs_come_first_and_suppress_the_bootstrap_for_their_row(dataset, tmp_path):
    d = tmp_path / "ds"
    d.mkdir()
    for f in dataset.iterdir():
        (d / f.name).write_bytes(f.read_bytes())
    sft = [json.loads(x) for x in (d / "sft.train.jsonl").read_text(encoding="utf-8").splitlines()]
    row = sft[0]
    gold = json.loads(row["messages"][-1]["content"])
    human = {"prompt": row["messages"][:-1], "chosen": [row["messages"][-1]],
             "rejected": [{"role": "assistant", "content": json.dumps({**gold, "result": "partial"})}],
             "meta": {**row["meta"], "label_source": "human-corrected"}}
    (d / "dpo.train.jsonl").write_text(json.dumps(human) + "\n", encoding="utf-8")
    p = D.load_pairs(d, "corrections+gold-vs-rules")
    assert p["pairs"][0] == human
    assert p["info"]["n_human_corrected"] == 1 and p["info"]["n_gold_vs_rules"] == len(sft) - 1
    assert [x["meta"]["id"] for x in p["pairs"]].count(row["meta"]["id"]) == 1


def test_pairs_never_read_the_test_split(dataset, tmp_path):
    d = tmp_path / "ds"
    d.mkdir()
    for f in dataset.iterdir():
        (d / f.name).write_bytes(f.read_bytes())
    for name in ("sft.test.jsonl", "dpo.test.jsonl", "dpo.dev.jsonl"):
        (d / name).write_text("not json\n", encoding="utf-8")
    assert D.load_pairs(d, "corrections+gold-vs-rules")["pairs"]


# -- run failure paths and CLI ----------------------------------------------------------------------------------


def test_no_stack_writes_a_failed_dpo_record(tmp_path, dataset, monkeypatch):
    def no_stack():
        raise T.RunError("training dependencies are not installed (torch)")

    monkeypatch.setattr(D, "_stack", no_stack)
    monkeypatch.setattr(T, "_stack", no_stack)
    out = tmp_path / "d.json"
    doc = D.run(_cfg(), dataset, tmp_path / "run", out)
    assert doc["status"] == "failed" and "not installed" in doc["reason"]
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert R.validate(saved) == [] and saved["kind"] == "dpo"
    assert saved["pairs"]["source"] == "corrections+gold-vs-rules" and saved["pairs"]["n_gold_vs_rules"] > 0
    assert "not human preferences" in saved["notes"]


def test_an_sft_config_is_refused_by_the_dpo_trainer_and_the_other_way_round(tmp_path, dataset):
    sft_cfg = C.check({"run_id": "s", "run_type": "cpu-smoke", "base_model": "none/none"})
    doc = D.run(sft_cfg, dataset, tmp_path / "run", tmp_path / "s.json")
    assert doc["status"] == "failed" and "kind: dpo" in doc["reason"]
    doc = T.run(_cfg(), dataset, tmp_path / "run2", tmp_path / "d.json")
    assert doc["status"] == "failed" and "train_dpo" in doc["reason"]


def test_a_missing_init_adapter_is_a_recorded_failure(tmp_path, dataset, monkeypatch):
    monkeypatch.setattr(D, "resolve_device", lambda name: "cpu")
    monkeypatch.setattr(D, "seed_everything", lambda seed: None)
    doc = D.run(_cfg(dpo={"init_adapter": str(tmp_path / "nope"), "pairs": "gold-vs-rules"}), dataset,
                tmp_path / "run", tmp_path / "d.json")
    assert doc["status"] == "failed" and "adapter_config.json" in doc["reason"]


def test_dpo_cli_refuses_the_test_split(capsys, dataset):
    assert D.main(["--config", str(CONFIGS / "dpo_smoke_cpu.yaml"), "--dataset", str(dataset),
                   "--eval-split", "test"]) == 2
    assert "final audit" in capsys.readouterr().err


def test_dpo_loss_matches_the_formula():
    torch = pytest.importorskip("torch")
    loss, margin = D.dpo_loss(torch.tensor(-1.0), torch.tensor(-3.0), -2.0, -2.0, 0.5)
    assert margin.item() == pytest.approx(1.0)
    assert loss.item() == pytest.approx(-torch.nn.functional.logsigmoid(torch.tensor(1.0)).item())


# -- one real tiny run (opt-in) -------------------------------------------------------------------------------

_HAS_STACK = all(importlib.util.find_spec(m) for m in ("torch", "transformers", "peft"))
_MODEL = os.environ.get("AUTODOCS_FLYWHEEL_MODEL", "")


@pytest.mark.skipif(not (_HAS_STACK and _MODEL and Path(_MODEL).is_dir()),
                    reason="needs evals/flywheel/requirements-train.txt and AUTODOCS_FLYWHEEL_MODEL=<local model dir>")
def test_tiny_real_dpo_run_completes(tmp_path, dataset):
    cfg = _cfg(base_model=_MODEL, device="cpu", train={"max_steps": 1}, eval={"max_new_tokens": 16, "limit": 2})
    doc = D.run(cfg, dataset, tmp_path / "run", tmp_path / "d.json")
    assert doc["status"] == "completed", doc["reason"]
    assert doc["training"]["steps"] == 1 and doc["score"]["n_events"] == 2
    assert 0.0 <= doc["training"]["reward_accuracy_last"] <= 1.0
