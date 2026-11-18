"""The results file one flywheel run writes to ``evals/results/flywheel/<run_id>.json`` (acceptance F7).

Numbers, hashes, model names and statuses only: never records, prompts or completions (evals/flywheel/README.md).
The key sets below are closed so recording text cannot reach a committed file by accident, the same way
``evals/bench/compare.py`` closes the candidate file.

A run that fails still writes a file, with ``status: "failed"`` and the reason.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

RESULT_SCHEMA = "autodocs-flywheel-run/1"
STATUSES = ("completed", "failed")
TOP_KEYS = {
    "schema", "run_id", "kind", "run_type", "counts_as_result", "status", "reason", "base_model", "revision",
    "config_sha256", "dataset", "split", "score", "training", "adapter", "environment", "git", "date", "notes",
}
REQUIRED = ("schema", "run_id", "kind", "run_type", "counts_as_result", "status", "base_model", "config_sha256",
            "dataset", "split", "score", "git", "date")
DATASET_KEYS = {"manifest_sha256", "train_sha256", "dev_sha256", "n_train", "n_dev", "n_train_used",
                "n_dropped_too_long", "redaction_versions"}
TRAINING_KEYS = {"steps", "epochs", "device", "dtype", "wall_seconds", "loss_first", "loss_last", "loss_min",
                 "loss_curve", "trainable_params", "total_params"}
ADAPTER_KEYS = {"location", "sha256", "hub_repo"}


def validate(doc: Any) -> list[str]:
    if not isinstance(doc, dict):
        return ["result: not an object"]
    errs = [f"unknown key {k!r}" for k in sorted(set(doc) - TOP_KEYS)]
    errs += [f"missing {k!r}" for k in REQUIRED if k not in doc]
    if errs:
        return errs
    if doc["schema"] != RESULT_SCHEMA:
        errs.append(f"schema {doc['schema']!r}")
    if doc["status"] not in STATUSES:
        errs.append(f"status {doc['status']!r}")
    if doc["status"] == "failed" and not doc.get("reason"):
        errs.append("a failed run needs a reason")
    if doc["split"] != "dev":
        errs.append(f"split {doc['split']!r}: runs are scored on dev only; test is for the final audit")
    if doc["run_type"] == "cpu-smoke" and doc["counts_as_result"] is not False:
        errs.append("a cpu-smoke run never counts as a result")
    for name, keys in (("dataset", DATASET_KEYS), ("training", TRAINING_KEYS), ("adapter", ADAPTER_KEYS)):
        sub = doc.get(name)
        if sub is None:
            continue
        if not isinstance(sub, dict):
            errs.append(f"{name}: not an object")
            continue
        errs += [f"{name}: unknown key {k!r}" for k in sorted(set(sub) - keys)]
    if doc["status"] == "completed":
        score = doc["score"]
        if not isinstance(score, dict) or not isinstance(score.get("mean_macro_f1"), (int, float)):
            errs.append("a completed run needs score.mean_macro_f1")
    return errs


def write(path: Path, doc: dict) -> None:
    errs = validate(doc)
    if errs:
        raise ValueError(f"refusing to write an invalid results file: {errs}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
