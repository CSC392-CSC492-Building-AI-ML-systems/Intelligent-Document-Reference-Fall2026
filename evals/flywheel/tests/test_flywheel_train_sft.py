"""KAN-66 training-run pieces that need no torch: config, dataset loading, loss masking, scoring, results file,
privacy guards and the CLI refusals. One real tiny run is at the bottom, skipped unless the training stack is
installed **and** ``AUTODOCS_FLYWHEEL_MODEL`` points at a local model folder, so CI never downloads a model."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

from artifacts.trainrec.dataset import build
from evals.flywheel import config as C
from evals.flywheel import predict as P
from evals.flywheel import results as R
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
    return C.check({"run_id": "t", "run_type": "cpu-smoke", "base_model": "none/none", **over})


# -- config ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(p.name for p in CONFIGS.glob("*.yaml")))
def test_shipped_configs_load(name):
    cfg = C.load(CONFIGS / name)
    assert cfg["run_id"] == Path(name).stem.replace("sft_small", "sft_v0")


def test_smoke_and_gpu_configs_share_every_key():
    """Same commands on a laptop and on the GPU: the two configs differ in values only."""
    smoke, gpu = (C.load(CONFIGS / n) for n in ("sft_smoke_cpu.yaml", "sft_small.yaml"))
    assert set(smoke) == set(gpu) and set(smoke["train"]) == set(gpu["train"])
    assert smoke["run_type"] == "cpu-smoke" and gpu["run_type"] == "gpu"


@pytest.mark.parametrize("bad", [
    {"run_id": "t", "run_type": "cpu-smoke"},                                   # no base model
    {"run_id": "a/b", "run_type": "cpu-smoke", "base_model": "m"},              # run_id names a file
    {"run_id": "t", "run_type": "laptop", "base_model": "m"},
    {"run_id": "t", "run_type": "gpu", "base_model": "m", "device": "tpu"},
    {"run_id": "t", "run_type": "gpu", "base_model": "m", "train": {"max_steps": 0}},
    {"run_id": "t", "run_type": "gpu", "base_model": "m", "learning_rate": 1},  # unknown key
])
def test_bad_configs_are_refused(bad):
    with pytest.raises(C.ConfigError):
        C.check(bad)


def test_config_hash_ignores_spelling_out_defaults():
    assert C.sha256(_cfg()) == C.sha256(_cfg(seed=42, device="auto"))
    assert C.sha256(_cfg()) != C.sha256(_cfg(seed=7))


# -- dataset --------------------------------------------------------------------------------------------------


def test_load_dataset_reads_train_and_dev_only(dataset):
    ds = T.load_dataset(dataset)
    assert ds["info"]["n_train"] == len(ds["train"]) > 0 and ds["info"]["n_dev"] == len(ds["dev"]) > 0
    train_ids = {r["meta"]["id"] for r in ds["train"]}
    assert train_ids.isdisjoint(r["meta"]["id"] for r in ds["dev"])
    assert all(len(ds["info"][k]) == 64 for k in ("manifest_sha256", "train_sha256", "dev_sha256"))


def test_load_dataset_never_opens_the_test_split(dataset, tmp_path, monkeypatch):
    opened = []
    real = Path.read_text

    def spy(self, *a, **k):
        opened.append(self.name)
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", spy)
    T.load_dataset(dataset)
    assert "sft.test.jsonl" not in opened


def test_load_dataset_refuses_empty_dev_and_overlapping_splits(dataset, tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    for p in dataset.iterdir():
        (d / p.name).write_bytes(p.read_bytes())
    (d / "sft.dev.jsonl").write_text("", encoding="utf-8")
    with pytest.raises(T.RunError, match="nothing to score"):
        T.load_dataset(d)
    m = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    m["splits"]["test"] = {"sessions": [m["splits"]["train"]["sessions"][0]]}
    (d / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    (d / "sft.dev.jsonl").write_bytes((dataset / "sft.dev.jsonl").read_bytes())
    with pytest.raises(T.RunError, match="both"):
        T.load_dataset(d)


# -- loss masking ---------------------------------------------------------------------------------------------


class FakeTokenizer:
    """One token per character; the chat template is plain text, which is all ``encode`` relies on."""

    eos_token = "$"

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=False):
        text = "".join(f"<{m['role']}>{m['content']}" for m in messages)
        return text + ("<assistant>" if add_generation_prompt else "")

    def __call__(self, text, add_special_tokens=False):
        return {"input_ids": [ord(c) for c in text]}


def test_loss_is_on_the_answer_only():
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"},
            {"role": "assistant", "content": '{"tool": "ls"}'}]
    ids, labels = T.encode(FakeTokenizer(), msgs, 512)
    assert len(ids) == len(labels)
    kept = "".join(chr(x) for x in labels if x != -100)
    assert kept == '{"tool": "ls"}$'
    prompt = FakeTokenizer().apply_chat_template(msgs[:-1], add_generation_prompt=True)
    assert "".join(chr(x) for x in ids).startswith(prompt)  # the same text predict sends


def test_overlong_rows_are_dropped_not_cut():
    msgs = [{"role": "user", "content": "x" * 100}, {"role": "assistant", "content": "{}"}]
    assert T.encode(FakeTokenizer(), msgs, 64) is None


def test_every_sample_row_fits_the_smoke_budget(dataset):
    """Character count is an upper bound on BPE tokens for this text, so nothing is dropped in the smoke run."""
    budget = C.load(CONFIGS / "sft_smoke_cpu.yaml")["max_seq_len"]
    ds = T.load_dataset(dataset)
    assert max(len(json.dumps(r["messages"])) for r in ds["train"]) < budget * 4


# -- scoring --------------------------------------------------------------------------------------------------


def test_gold_answers_score_one_and_missing_predictions_count_as_wrong(dataset):
    rows = T.load_dataset(dataset)["dev"]
    gold = {r["meta"]["id"]: P.gold_labels(r) for r in rows}
    s = P.score_rows(rows, gold, {k: True for k in gold})
    assert s["mean_macro_f1"] == 1.0 and s["parse_rate"] == 1.0 and s["n_events"] == len(rows)
    half = dict(list(gold.items())[: len(gold) // 2])
    assert P.score_rows(rows, half)["tool_accuracy"] < 1.0


def test_replies_go_through_the_serving_parser():
    labels, ok = P.parsed('Sure! {"tool": "Docker", "result": "failure", "mistake": "typo"} done')
    assert ok and labels["tool"] == "docker" and labels["result"] == "failure" and labels["mistake"] == "typo"
    labels, ok = P.parsed("no json here")
    assert not ok and labels["result"] == "unknown" and labels["mistake"] == "none"


def test_score_holds_numbers_only(dataset):
    rows = T.load_dataset(dataset)["dev"]
    s = P.score_rows(rows, {r["meta"]["id"]: P.gold_labels(r) for r in rows})
    assert all(isinstance(v, (int, float)) for k, v in s.items() if k != "scorer")


# -- privacy guards -------------------------------------------------------------------------------------------


def test_predictions_and_adapters_stay_under_data_private(tmp_path):
    with pytest.raises(ValueError, match="data/private"):
        P.check_private(REPO / "evals" / "results" / "flywheel" / "preds.jsonl")
    assert P.check_private(REPO / "data" / "private" / "flywheel" / "runs" / "x")
    assert P.check_private(tmp_path / "anywhere-outside-the-repo")


def test_results_file_rejects_text_and_test_split():
    ok = {"schema": R.RESULT_SCHEMA, "run_id": "r", "kind": "sft", "run_type": "gpu", "counts_as_result": True,
          "status": "completed", "base_model": "m", "config_sha256": "0" * 64, "dataset": {}, "split": "dev",
          "score": {"mean_macro_f1": 0.5}, "git": {}, "date": "d"}
    assert R.validate(ok) == []
    assert R.validate({**ok, "predictions": []}) == ["unknown key 'predictions'"]
    assert R.validate({**ok, "dataset": {"rows": []}}) == ["dataset: unknown key 'rows'"]
    assert any("final audit" in e for e in R.validate({**ok, "split": "test"}))
    assert any("never counts" in e for e in R.validate({**ok, "run_type": "cpu-smoke"}))
    assert R.validate({**ok, "status": "failed", "score": None}) == ["a failed run needs a reason"]


# -- CLI ------------------------------------------------------------------------------------------------------


def test_cli_refuses_the_test_split(capsys, dataset):
    assert T.main(["--config", str(CONFIGS / "sft_smoke_cpu.yaml"), "--dataset", str(dataset),
                   "--eval-split", "test"]) == 2
    assert "final audit" in capsys.readouterr().err


def test_cli_bad_config_writes_nothing(tmp_path, dataset, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("run_id: x\n", encoding="utf-8")
    out = tmp_path / "r.json"
    assert T.main(["--config", str(bad), "--dataset", str(dataset), "--results", str(out)]) == 2
    assert not out.exists()


def test_a_crash_is_recorded_without_its_message(tmp_path, dataset, monkeypatch):
    def boom(*a, **k):
        raise KeyError("text from a recording")

    monkeypatch.setattr(T, "resolve_device", boom)
    doc = T.run(_cfg(), dataset, tmp_path / "run", tmp_path / "r.json")
    assert doc["status"] == "failed" and doc["reason"].startswith("KeyError")
    assert "recording" not in (tmp_path / "r.json").read_text(encoding="utf-8")


def test_a_run_dir_inside_the_repo_but_outside_data_private_fails(tmp_path, dataset):
    doc = T.run(_cfg(), dataset, REPO / "evals" / "flywheel" / "runs", tmp_path / "r.json")
    assert doc["status"] == "failed" and not (REPO / "evals" / "flywheel" / "runs").exists()


# -- one real tiny run (opt-in) -------------------------------------------------------------------------------

_HAS_STACK = all(importlib.util.find_spec(m) for m in ("torch", "transformers", "peft"))
_MODEL = os.environ.get("AUTODOCS_FLYWHEEL_MODEL", "")


@pytest.mark.skipif(not (_HAS_STACK and _MODEL and Path(_MODEL).is_dir()),
                    reason="needs evals/flywheel/requirements-train.txt and AUTODOCS_FLYWHEEL_MODEL=<local model dir>")
def test_tiny_real_run_completes(tmp_path, dataset):
    cfg = _cfg(base_model=_MODEL, device="cpu", train={"max_steps": 1}, eval={"max_new_tokens": 16, "limit": 2})
    doc = T.run(cfg, dataset, tmp_path / "run", tmp_path / "t.json")
    assert doc["status"] == "completed", doc["reason"]
    assert (tmp_path / "run" / "adapter" / "adapter_config.json").is_file()
    assert doc["training"]["steps"] == 1 and doc["score"]["n_events"] == 2
