"""KAN-40: does a tagger beat the week-1 rule baseline on held-out data?

Both taggers are scored on the same events. The interval for the gap comes from
resampling whole sessions, because events from one session go right or wrong
together. The verdict follows the pass rule in data/pass_rule_v1.json, which is
fixed before test scores are seen.

Usage, from understanding/:
    python -m tagging.compare --pred ../data/private/tagging/model1_preds_test_00d5038.jsonl --split test
    python -m tagging.compare --pred model.jsonl --baseline other.jsonl --split test --out tagging/results/x.json

For a split other than data/split_v1.json, set AUTODOCS_TAG_SPLIT (see score.py).

The default baseline is the rule tagger, run fresh on the event XML. The
written report holds scores and the three scored tags per event, never goal or
mistake_note text, so nothing typed in a recording is copied into it.

The Group 4 benchmark (KAN-62) can call compare() directly.
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from tagging.score import DEFAULT_SPLIT, MISSING, SCORED_FIELDS, filter_split, key, load_jsonl, macro_f1, score

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
LABELS = ROOT / "data" / "labels_v1.jsonl"
PASS_RULE = ROOT / "data" / "pass_rule_v1.json"


def _name(path: Path) -> str:
    path = path.resolve()
    return str(path.relative_to(REPO)).replace("\\", "/") if path.is_relative_to(REPO) else path.name


def load_rule(path: Path = PASS_RULE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _rows(gold: list[dict], pred: list[dict]) -> list[dict]:
    by_key = {key(p): p for p in pred}
    return [{f: by_key.get(key(g), {}).get(f, MISSING) for f in SCORED_FIELDS} for g in gold]


def _mean_f1(gold: list[dict], pred: list[dict]) -> float:
    return sum(macro_f1([g[f] for g in gold], [p[f] for p in pred]) for f in SCORED_FIELDS) / len(SCORED_FIELDS)


def session_bootstrap(gold: list[dict], model: list[dict], base: list[dict], n: int, seed: int) -> list[float]:
    """(model - baseline) mean macro-F1 on n resamples of whole sessions, both taggers on the same resample."""
    sessions: dict[str, list[int]] = {}
    for i, g in enumerate(gold):
        sessions.setdefault(g["recording_id"], []).append(i)
    ids = sorted(sessions)
    rng = random.Random(seed)
    gaps = []
    for _ in range(n):
        picked = [i for s in rng.choices(ids, k=len(ids)) for i in sessions[s]]
        g = [gold[i] for i in picked]
        gaps.append(_mean_f1(g, [model[i] for i in picked]) - _mean_f1(g, [base[i] for i in picked]))
    return sorted(gaps)


def verdict(gap_low: float, gap_high: float, n_sessions: int, rule: dict) -> str:
    if n_sessions < rule["min_test_sessions"]:
        return "provisional"
    if gap_low > rule["margin"]:
        return "pass"
    if gap_high <= rule["margin"]:
        return "fail"
    return "inconclusive"


def compare(gold: list[dict], model_preds: list[dict], baseline_preds: list[dict], rule: dict) -> dict:
    """Paired comparison of two taggers on the gold events, with the pass-rule verdict."""
    model = _rows(gold, model_preds)
    base = _rows(gold, baseline_preds)
    gaps = session_bootstrap(gold, model, base, rule["n_resamples"], rule["seed"])
    tail = (1 - rule["confidence"]) / 2
    low = gaps[int(tail * len(gaps))]
    high = gaps[min(len(gaps) - 1, int((1 - tail) * len(gaps)))]
    model_report = score(gold, model_preds)
    base_report = score(gold, baseline_preds)
    n_sessions = len({g["recording_id"] for g in gold})
    return {
        "n_events": len(gold),
        "n_sessions": n_sessions,
        "model": model_report,
        "baseline": base_report,
        "gap": {
            "mean_macro_f1": round(model_report["mean_macro_f1"] - base_report["mean_macro_f1"], 4),
            "interval": [round(low, 4), round(high, 4)],
            "per_field": {
                f: round(model_report["fields"][f]["macro_f1"] - base_report["fields"][f]["macro_f1"], 4)
                for f in SCORED_FIELDS
            },
        },
        "margin": rule["margin"],
        "rule_status": rule["status"],
        "verdict": verdict(low, high, n_sessions, rule),
        "per_event": [
            {
                "recording_id": g["recording_id"],
                "idx": g["idx"],
                **{f: {"gold": g[f], "model": m[f], "baseline": b[f]} for f in SCORED_FIELDS},
            }
            for g, m, b in zip(gold, model, base)
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pred", required=True, type=Path, help="tagger under test (JSONL)")
    parser.add_argument("--baseline", default="rule", help="'rule' or a JSONL of baseline predictions")
    parser.add_argument("--gold", type=Path, default=LABELS)
    parser.add_argument("--split", default="test", choices=["dev", "test", "all"])
    parser.add_argument("--rule", type=Path, default=PASS_RULE)
    parser.add_argument("--out", type=Path, help="write the report here as JSON")
    args = parser.parse_args()

    rule = load_rule(args.rule)
    gold = filter_split(load_jsonl(args.gold), args.split)
    if args.baseline == "rule":
        from tagging.baseline import rule_predictions

        baseline_preds = rule_predictions(sorted({g["recording_id"] for g in gold}))
    else:
        baseline_preds = load_jsonl(args.baseline)

    report = {
        "labels": _name(args.gold),
        "split": args.split,
        "split_file": _name(DEFAULT_SPLIT),
        "pass_rule": _name(args.rule),
        "model_preds": Path(args.pred).name,
        "baseline_name": args.baseline if args.baseline == "rule" else Path(args.baseline).name,
        **compare(gold, load_jsonl(args.pred), baseline_preds, rule),
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"{'':<9} " + " ".join(f"{f:>8}" for f in SCORED_FIELDS) + "     mean")
    for name in ("model", "baseline"):
        r = report[name]
        print(f"{name:<9} " + " ".join(f"{r['fields'][f]['macro_f1']:>8.3f}" for f in SCORED_FIELDS)
              + f" {r['mean_macro_f1']:>8.3f}")
    gap = report["gap"]
    print(f"gap {gap['mean_macro_f1']:+.3f}, {rule['confidence']:.0%} interval by session "
          f"[{gap['interval'][0]:+.3f}, {gap['interval'][1]:+.3f}], margin {rule['margin']:.2f} ({rule['status']})")
    print(f"{report['n_events']} events from {report['n_sessions']} sessions -> verdict: {report['verdict']}")
    if report["verdict"] == "provisional":
        print(f"fewer than {rule['min_test_sessions']} sessions; no comparison is claimed (System Card 3.5)")
    if args.out:
        print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
