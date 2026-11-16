"""Score same-task decisions against hand-labelled pairs (KAN-45). See docs/KAN-7-procedures.md.

python -m understanding.procedures.evaluate --labels understanding/procedures/data/same_task_v1.json \\
    --sessions data/private/procedures/sessions [--threshold 0.4] [--target 0.9] [--min-same 20] \\
    [--json] [--out results.json]

A pair is ``same`` (same task), ``related`` (same project, different task) or
``different``. Only ``same`` counts as positive, so merging a ``related`` pair
is a false positive. Sessions are found as ``<name>.events.jsonl``.

The target check (KAN-48) is made at the operating ``--threshold``, never at
``best_for_target``: that threshold is picked on the labelled set itself, so
judging the target there would be tuning to the test set. The target is only
met when there are at least ``--min-same`` *same* pairs, because a handful of
positives can give precision 1.0 by luck. ``--out`` writes the full result as
sorted, indented JSON with no timestamps or local paths, so a rerun on the same
data gives the same bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from itertools import combinations
from pathlib import Path

from contracts import loads_session

from .__main__ import SAME_TASK_THRESHOLD
from .core import Run, make_run, same_task_score

TARGET_PRECISION = 0.9  # proposed; needs sign-off (KAN-48)
MIN_SAME_PAIRS = 20  # proposed with the target in docs/KAN-7-procedures.md


def clean_events(header: dict, events: list[dict]) -> list[dict]:
    """Drop imported "commands" that are really screen text.

    The importer's bare ``# `` / ``$ `` prompt patterns also match comment lines
    shown by less, cat or an editor. Those matches carry no working directory,
    while every real prompt in the old recordings does (``user@host:dir$``).
    """
    if header.get("origin") != "import":
        return events
    return [e for e in events if not (e.get("type") == "command" and e.get("cwd") is None)]


def load_runs(names: list[str], sessions: Path) -> dict[str, Run]:
    runs = {}
    for name in names:
        header, events = loads_session((sessions / f"{name}.events.jsonl").read_text(encoding="utf-8"), strict=False)
        runs[name] = make_run(header, clean_events(header, events))
    return runs


def pair_label(a: dict, b: dict) -> str:
    if a["task"] == b["task"]:
        return "same"
    return "related" if a.get("project") and a.get("project") == b.get("project") else "different"


def labelled_pairs(labels: dict) -> list[tuple[str, str, str]]:
    s = labels["sessions"]
    return [(x, y, pair_label(s[x], s[y])) for x, y in combinations(sorted(s), 2)]


def metrics(rows: list[dict], threshold: float) -> dict:
    pred = [r for r in rows if r["score"] >= threshold]
    tp = sum(r["label"] == "same" for r in pred)
    pos = sum(r["label"] == "same" for r in rows)
    return {
        "threshold": threshold,
        "precision": round(tp / len(pred), 4) if pred else None,
        "recall": round(tp / pos, 4) if pos else None,
        "true_merges": tp,
        "false_merges": {k: sum(r["label"] == k for r in pred) for k in ("related", "different")},
        "missed": pos - tp,
    }


def best_threshold(rows: list[dict], target: float) -> dict | None:
    """The lowest threshold (most recall) whose precision reaches ``target``."""
    for t in sorted({r["score"] for r in rows if r["score"] > 0}):
        m = metrics(rows, t)
        if m["precision"] is not None and m["precision"] >= target:
            return m
    return None


def target_check(at_threshold: dict, same_pairs: int, target: float, min_same: int) -> dict:
    """Is the precision target met at the operating threshold, on enough *same* pairs?"""
    precision = at_threshold["precision"]
    enough = same_pairs >= min_same
    reached = precision is not None and precision >= target
    return {
        "precision_min": target,
        "min_same_pairs": min_same,
        "same_pairs": same_pairs,
        "threshold": at_threshold["threshold"],
        "precision": precision,
        "recall": at_threshold["recall"],
        "enough_same_pairs": enough,
        "precision_reached": reached,
        "met": enough and reached,
    }


def evaluate(labels: dict, sessions: Path, threshold: float = SAME_TASK_THRESHOLD,
             target: float = TARGET_PRECISION, min_same: int = MIN_SAME_PAIRS) -> dict:
    runs = load_runs(sorted(labels["sessions"]), sessions)
    rows = [{"a": x, "b": y, "label": lab, "score": same_task_score(runs[x], runs[y])}
            for x, y, lab in labelled_pairs(labels)]
    counts = {k: sum(r["label"] == k for r in rows) for k in ("same", "related", "different")}
    at = metrics(rows, threshold)
    return {
        "sessions": len(runs),
        "pairs": counts,
        "at_threshold": at,
        "target_check": target_check(at, counts["same"], target, min_same),
        "best_for_target": {"target": target, **(best_threshold(rows, target) or {"threshold": None})},
        "rows": sorted(rows, key=lambda r: (-r["score"], r["a"], r["b"])),
    }


def results_record(res: dict, labels_path: Path) -> dict:
    """``res`` plus which label file produced it (name and hash, never a local path)."""
    return {"labels": labels_path.name,
            "labels_sha256": hashlib.sha256(labels_path.read_bytes()).hexdigest(), **res}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m understanding.procedures.evaluate")
    p.add_argument("--labels", type=Path, required=True)
    p.add_argument("--sessions", type=Path, required=True)
    p.add_argument("--threshold", type=float, default=SAME_TASK_THRESHOLD)
    p.add_argument("--target", type=float, default=TARGET_PRECISION)
    p.add_argument("--min-same", type=int, default=MIN_SAME_PAIRS,
                   help="same pairs needed before the target can count as met")
    p.add_argument("--json", action="store_true")
    p.add_argument("--out", type=Path, help="also write the full result as deterministic JSON")
    a = p.parse_args(argv)
    res = evaluate(json.loads(a.labels.read_text(encoding="utf-8")), a.sessions, a.threshold, a.target,
                   a.min_same)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(results_record(res, a.labels), indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    if a.json:
        print(json.dumps(res, indent=2))
        return 0
    print(f"{res['sessions']} sessions, pairs: {res['pairs']}")
    for key in ("at_threshold", "best_for_target", "target_check"):
        print(f"{key}: {json.dumps(res[key])}")
    print("\nscore  label      a / b")
    for r in res["rows"]:
        if r["label"] != "different" or r["score"] >= a.threshold:
            print(f"{r['score']:.3f}  {r['label']:<9}  {r['a']} / {r['b']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
