"""Run the benchmark over a gold directory and a prediction directory (KAN-62).

Gold and predictions are schema-v1 session files with the same session ids.

What is evaluated is chosen up front (``tasks``), never from what the
predictions happen to contain: a prediction set with no events scores 0, a
missing prediction file fails the run, and a run with no gold sessions or no
checks fails. Use ``tasks=("tagging", "descriptions")`` to score Model 1 alone
on gold events (predictions then keep the gold commands).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from contracts import loads_session

from .metrics import descriptions, segmentation, tagging

# Smoke thresholds for CI on the synthetic fixtures, not the pass rules. The pass rules are evals/rules.json
# (KAN-64): relative to the no-model floor on real data, applied by `python -m evals.bench compare` to the
# candidate file `run --candidate-out` writes. Absolute numbers on fixtures can't decide a model (rules.json, "floor").
DEFAULT_RULES = {
    "segmentation.f1": 0.80,
    "tagging.result_macro_f1": 0.60,
    "tagging.mistake.f1": 0.50,
    "tagging.coverage": 0.90,
    "tagging.tree_attachment": 0.60,
    "descriptions.overall": 0.70,
}


def load_dir(d: Path) -> dict[str, tuple[dict, list[dict]]]:
    out = {}
    for p in sorted(Path(d).glob("*.events.jsonl")):
        h, evs = loads_session(p.read_text(encoding="utf-8"), strict=False)
        out[h["id"]] = (h, evs)
    return out


def _mean(dicts: list[dict]) -> dict:
    """Average numeric leaves (micro-averaging counts would hide small sessions)."""
    if not dicts:
        return {}
    out: dict = {}
    for k, v in dicts[0].items():
        if isinstance(v, dict):
            out[k] = _mean([d[k] for d in dicts])
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = round(sum(d[k] for d in dicts) / len(dicts), 4)
    return out


def _get(report: dict, dotted: str):
    cur = report
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


TASKS = ("segmentation", "tagging", "descriptions")


def run(gold_dir: Path, pred_dir: Path, rules: dict | None = None, judge: Callable | None = None,
        tasks: tuple[str, ...] = TASKS) -> dict:
    unknown = set(tasks) - set(TASKS)
    if unknown or not tasks:
        raise ValueError(f"tasks must be a non-empty subset of {TASKS}, got {tasks}")
    gold, pred = load_dir(gold_dir), load_dir(pred_dir)
    missing = sorted(set(gold) - set(pred))
    results: dict[str, list[dict]] = {t: [] for t in tasks}
    per_session = {}
    for sid, (_, gevs) in gold.items():
        _, pevs = pred.get(sid, (None, []))  # a missing file is scored as an empty prediction
        row = {}
        if "segmentation" in tasks:
            row["segmentation"] = segmentation(gevs, pevs)
        if "tagging" in tasks:
            row["tagging"] = tagging(gevs, pevs)
        if "descriptions" in tasks:
            row["descriptions"] = descriptions(gevs, pevs, judge)
        for t in tasks:
            results[t].append(row[t])
        per_session[sid] = row
    report = {"sessions": len(per_session), "tasks": list(tasks), "missing_predictions": missing}
    for t in tasks:
        if results[t]:
            report[t] = _mean(results[t])
    checks, errors = [], []
    if not gold:
        errors.append("no gold sessions")
    for key, threshold in (rules if rules is not None else DEFAULT_RULES).items():
        if key.split(".", 1)[0] not in tasks:
            continue
        value = _get(report, key)
        if value is None:
            errors.append(f"rule {key!r} names a metric that was not computed")
            continue
        checks.append({"metric": key, "value": value, "threshold": threshold, "pass": value >= threshold})
    if not checks:
        errors.append("no pass rule applies to the evaluated tasks")
    report["checks"] = checks
    report["errors"] = errors
    report["pass"] = bool(checks) and all(c["pass"] for c in checks) and not missing and not errors
    report["per_session"] = per_session
    return report


def write_report(report: dict, path: Path) -> None:
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
