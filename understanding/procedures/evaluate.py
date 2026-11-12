"""Score same-task decisions against hand-labelled pairs (KAN-45). See docs/KAN-7-procedures.md.

python -m understanding.procedures.evaluate --labels understanding/procedures/data/same_task_v1.json \\
    --sessions data/private/procedures/sessions [--threshold 0.4] [--target 0.9] [--json]

A pair is ``same`` (same task), ``related`` (same project, different task) or
``different``. Only ``same`` counts as positive, so merging a ``related`` pair
is a false positive. Sessions are found as ``<name>.events.jsonl``.
"""

from __future__ import annotations

import argparse
import json
import sys
from itertools import combinations
from pathlib import Path

from contracts import loads_session

from .__main__ import SAME_TASK_THRESHOLD
from .core import Run, make_run, same_task_score

TARGET_PRECISION = 0.9  # proposed; needs sign-off (KAN-48)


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


def evaluate(labels: dict, sessions: Path, threshold: float = SAME_TASK_THRESHOLD,
             target: float = TARGET_PRECISION) -> dict:
    runs = load_runs(sorted(labels["sessions"]), sessions)
    rows = [{"a": x, "b": y, "label": lab, "score": same_task_score(runs[x], runs[y])}
            for x, y, lab in labelled_pairs(labels)]
    counts = {k: sum(r["label"] == k for r in rows) for k in ("same", "related", "different")}
    return {
        "sessions": len(runs),
        "pairs": counts,
        "at_threshold": metrics(rows, threshold),
        "best_for_target": {"target": target, **(best_threshold(rows, target) or {"threshold": None})},
        "rows": sorted(rows, key=lambda r: -r["score"]),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m understanding.procedures.evaluate")
    p.add_argument("--labels", type=Path, required=True)
    p.add_argument("--sessions", type=Path, required=True)
    p.add_argument("--threshold", type=float, default=SAME_TASK_THRESHOLD)
    p.add_argument("--target", type=float, default=TARGET_PRECISION)
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    res = evaluate(json.loads(a.labels.read_text(encoding="utf-8")), a.sessions, a.threshold, a.target)
    sys.stdout.reconfigure(encoding="utf-8")
    if a.json:
        print(json.dumps(res, indent=2))
        return 0
    print(f"{res['sessions']} sessions, pairs: {res['pairs']}")
    for key in ("at_threshold", "best_for_target"):
        print(f"{key}: {json.dumps(res[key])}")
    print("\nscore  label      a / b")
    for r in res["rows"]:
        if r["label"] != "different" or r["score"] >= a.threshold:
            print(f"{r['score']:.3f}  {r['label']:<9}  {r['a']} / {r['b']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
