"""Score tag predictions against gold labels, and measure agreement between two labelers.

Usage:
    python -m tagging.score --gold tagging/data/labels_v1.jsonl --pred preds.jsonl [--split dev|test|all]
    python -m tagging.score --agreement labels_a.jsonl labels_b.jsonl

The split file defaults to data/split_v1.json; set AUTODOCS_TAG_SPLIT to use
another. Model 1's runner and its test-leak guard read the same setting.

Macro-F1 matches sklearn's f1_score(average="macro") with zero_division=0: the
label set is the union of gold and predicted values for that field.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path

SCORED_FIELDS = ("tool", "result", "mistake")
MISSING = "<missing>"
ROOT = Path(__file__).resolve().parent
DEFAULT_SPLIT = Path(os.environ.get("AUTODOCS_TAG_SPLIT", ROOT / "data" / "split_v1.json"))


def load_jsonl(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def key(record: dict) -> tuple[str, int]:
    return (record.get("recording_id", ""), record["idx"])


def macro_f1(gold: list[str], pred: list[str]) -> float:
    if len(gold) != len(pred):
        raise ValueError("gold and pred must have the same length")
    if not gold:
        return 0.0
    labels = sorted(set(gold) | set(pred))
    total = 0.0
    for label in labels:
        tp = sum(g == label and p == label for g, p in zip(gold, pred))
        fp = sum(g != label and p == label for g, p in zip(gold, pred))
        fn = sum(g == label and p != label for g, p in zip(gold, pred))
        denom = 2 * tp + fp + fn
        total += (2 * tp / denom) if denom else 0.0
    return total / len(labels)


def accuracy(gold: list[str], pred: list[str]) -> float:
    return sum(g == p for g, p in zip(gold, pred)) / len(gold) if gold else 0.0


def cohen_kappa(a: list[str], b: list[str]) -> float:
    if len(a) != len(b):
        raise ValueError("label lists must have the same length")
    n = len(a)
    if n == 0:
        return 0.0
    observed = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[label] * cb[label] for label in set(a) | set(b)) / (n * n)
    if expected == 1.0:
        return 1.0 if observed == 1.0 else 0.0
    return (observed - expected) / (1 - expected)


def filter_split(records: list[dict], split: str, split_path: Path = DEFAULT_SPLIT) -> list[dict]:
    if split == "all":
        return records
    with open(split_path, encoding="utf-8") as f:
        recordings = set(json.load(f)[split])
    return [r for r in records if r.get("recording_id") in recordings]


def _aligned(gold: list[dict], pred: list[dict], field: str) -> tuple[list[str], list[str]]:
    by_key = {key(p): p for p in pred}
    g = [r[field] for r in gold]
    p = [by_key.get(key(r), {}).get(field, MISSING) for r in gold]
    return g, p


def score(gold: list[dict], pred: list[dict]) -> dict:
    """Per-field macro-F1 and accuracy over the gold events. Missing predictions count as wrong."""
    report: dict = {"n_events": len(gold), "fields": {}}
    for field in SCORED_FIELDS:
        g, p = _aligned(gold, pred, field)
        report["fields"][field] = {
            "macro_f1": round(macro_f1(g, p), 4),
            "accuracy": round(accuracy(g, p), 4),
            "gold_counts": dict(sorted(Counter(g).items())),
        }
    f1s = [report["fields"][f]["macro_f1"] for f in SCORED_FIELDS]
    report["mean_macro_f1"] = round(sum(f1s) / len(f1s), 4)
    return report


def agreement(a: list[dict], b: list[dict]) -> dict:
    """Cohen's kappa per field over the events both labelers tagged."""
    b_by_key = {key(r): r for r in b}
    shared = [r for r in a if key(r) in b_by_key]
    report: dict = {"n_shared_events": len(shared), "fields": {}}
    for field in SCORED_FIELDS:
        x = [r[field] for r in shared]
        y = [b_by_key[key(r)][field] for r in shared]
        report["fields"][field] = {
            "kappa": round(cohen_kappa(x, y), 4),
            "raw_agreement": round(accuracy(x, y), 4),
        }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gold")
    parser.add_argument("--pred")
    parser.add_argument("--split", default="all", choices=["dev", "test", "all"])
    parser.add_argument("--agreement", nargs=2, metavar=("LABELS_A", "LABELS_B"))
    args = parser.parse_args()

    if args.agreement:
        result = agreement(load_jsonl(args.agreement[0]), load_jsonl(args.agreement[1]))
    elif args.gold and args.pred:
        gold = filter_split(load_jsonl(args.gold), args.split)
        result = score(gold, load_jsonl(args.pred))
    else:
        parser.error("give --gold and --pred, or --agreement A B")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
