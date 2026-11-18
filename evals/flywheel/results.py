"""The results file one flywheel run writes to ``evals/results/flywheel/<run_id>.json`` (acceptance F7).

Numbers, hashes, model names and statuses only: never records, prompts or completions (evals/flywheel/README.md).
The key sets below are closed so recording text cannot reach a committed file by accident, the same way
``evals/bench/compare.py`` closes the candidate file.

A run that fails still writes a file, with ``status: "failed"`` and the reason. A run that cannot start because a
person has not decided something yet (``DECISIONS.md``) has a file too, with a ``blocked-*`` status and the reason,
so the experiment matrix shows every row (KAN-67). ``python -m evals.flywheel.results blocked`` writes one.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

RESULT_SCHEMA = "autodocs-flywheel-run/1"
# blocked-no-gpu: DECISIONS.md D-GPU is pending. blocked-no-teacher: D-TEACHER is pending (DECISIONS.md default).
BLOCKED = ("blocked-no-gpu", "blocked-no-teacher")
STATUSES = ("completed", "failed", *BLOCKED)
KINDS = ("sft", "sft-rationale", "distill", "dpo")
# Files in evals/results/flywheel/ that are not run results: the KAN-68 selection record.
NON_RUN_FILES = ("candidate.json",)
TOP_KEYS = {
    "schema", "run_id", "kind", "run_type", "counts_as_result", "status", "reason", "base_model", "revision",
    "config_sha256", "dataset", "split", "score", "training", "adapter", "environment", "git", "date", "notes",
    "pairs", "teacher",
}
REQUIRED = ("schema", "run_id", "kind", "run_type", "counts_as_result", "status", "base_model", "config_sha256",
            "dataset", "split", "score", "git", "date")
DATASET_KEYS = {"manifest_sha256", "train_sha256", "dev_sha256", "n_train", "n_dev", "n_train_used",
                "n_dropped_too_long", "redaction_versions", "dpo_train_sha256"}
TRAINING_KEYS = {"steps", "epochs", "device", "dtype", "wall_seconds", "loss_first", "loss_last", "loss_min",
                 "loss_curve", "trainable_params", "total_params", "beta", "reward_accuracy_last",
                 "reward_margin_last"}
ADAPTER_KEYS = {"location", "sha256", "hub_repo", "init_adapter_sha256"}
# DPO runs: where the pairs came from, as counts (never the pairs).
PAIRS_KEYS = {"source", "n_human_corrected", "n_gold_vs_rules", "n_rules_agree", "n_rules_no_answer", "n_used",
              "n_dropped_too_long"}
# Rationale and distillation runs: which teacher, as reported by the router, and counts.
TEACHER_KEYS = {"model", "target", "mode", "stand_in", "n_requested", "n_with_rationale", "n_with_labels",
                "n_no_json", "n_used"}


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
    if doc["kind"] not in KINDS:
        errs.append(f"kind {doc['kind']!r}")
    if doc["status"] == "failed" and not doc.get("reason"):
        errs.append("a failed run needs a reason")
    if doc["status"] in BLOCKED:
        if not doc.get("reason"):
            errs.append("a blocked run needs a reason")
        if doc["counts_as_result"] is not False or doc["score"] is not None:
            errs.append("a blocked run has no score and never counts as a result")
    if doc["split"] != "dev":
        errs.append(f"split {doc['split']!r}: runs are scored on dev only; test is for the final audit")
    if doc["run_type"] == "cpu-smoke" and doc["counts_as_result"] is not False:
        errs.append("a cpu-smoke run never counts as a result")
    for name, keys in (("dataset", DATASET_KEYS), ("training", TRAINING_KEYS), ("adapter", ADAPTER_KEYS),
                       ("pairs", PAIRS_KEYS), ("teacher", TEACHER_KEYS)):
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


def blocked(cfg: dict, status: str, reason: str, notes: str | None = None) -> dict:
    """The results file of a matrix row that cannot run yet: its config hash and the decision it waits on."""
    import datetime as dt

    from . import config as C
    from .train_sft import _git

    if status not in BLOCKED:
        raise ValueError(f"status must be one of {BLOCKED}")
    doc = {
        "schema": RESULT_SCHEMA, "run_id": cfg["run_id"], "kind": cfg["kind"], "run_type": cfg["run_type"],
        "counts_as_result": False, "status": status, "reason": reason, "base_model": cfg["base_model"],
        "revision": cfg["revision"], "config_sha256": C.sha256(cfg), "dataset": None, "split": "dev",
        "score": None, "git": _git(), "date": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if notes:
        doc["notes"] = notes
    return doc


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    from . import config as C
    from .train_sft import RESULTS_DIR

    p = argparse.ArgumentParser(prog="python -m evals.flywheel.results")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("blocked", help="record a matrix row that waits on a DECISIONS.md row")
    b.add_argument("--config", type=Path, required=True)
    b.add_argument("--status", choices=BLOCKED, required=True)
    b.add_argument("--reason", required=True, help="which decision it waits on; no recording content")
    b.add_argument("--notes")
    b.add_argument("--results", type=Path, help="default evals/results/flywheel/<run_id>.json")
    a = p.parse_args(argv)
    cfg = C.load(a.config)
    out = a.results or RESULTS_DIR / f"{cfg['run_id']}.json"
    if out.is_file() and json.loads(out.read_text(encoding="utf-8")).get("status") == "completed":
        print(f"refused: {out} holds a completed run", file=sys.stderr)
        return 2
    write(out, blocked(cfg, a.status, a.reason, a.notes))
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
